"""Physics-based verification using real TurbojetCycle simulation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from pathlib import Path
import time

import numpy as np

from propulsiontwin.active_learning.oracle import (
    SimulationOracle,
    OracleConfig,
    OracleResult,
    OracleStatus,
)
from propulsiontwin.optimization.config import OptimizationConfig
from propulsiontwin.optimization.optimizer import Candidate


@dataclass
class VerificationResult:
    """Result of physics verification for a candidate.

    Attributes
    ----------
    candidate : Candidate
        Original surrogate-evaluated candidate.
    oracle_result : OracleResult
        Raw oracle result.
    actual_thrust : float | None
        Actual net thrust from physics simulation (N).
    actual_tsfc : float | None
        Actual TSFC from physics simulation (kg/(N·s)).
    thrust_error_abs : float | None
        Absolute thrust prediction error (N).
    thrust_error_rel : float | None
        Relative thrust prediction error (%).
    tsfc_error_abs : float | None
        Absolute TSFC prediction error (kg/(N·s)).
    tsfc_error_rel : float | None
        Relative TSFC prediction error (%).
    is_valid : bool
        True if simulation succeeded and outputs are physically valid.
    warnings : list[str]
        Any warnings from simulation.
    """
    candidate: Candidate
    oracle_result: OracleResult
    actual_thrust: float | None
    actual_tsfc: float | None
    thrust_error_abs: float | None
    thrust_error_rel: float | None
    tsfc_error_abs: float | None
    tsfc_error_rel: float | None
    is_valid: bool
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            'candidate': self.candidate.to_dict(),
            'oracle_result': {
                'status': self.oracle_result.status.value,
                'outputs': self.oracle_result.outputs,
                'physical_applicability': self.oracle_result.physical_applicability,
                'validity': self.oracle_result.validity,
                'warnings': self.oracle_result.warnings,
            },
            'actual_thrust': self.actual_thrust,
            'actual_tsfc': self.actual_tsfc,
            'thrust_error_abs': self.thrust_error_abs,
            'thrust_error_rel': self.thrust_error_rel,
            'tsfc_error_abs': self.tsfc_error_abs,
            'tsfc_error_rel': self.tsfc_error_rel,
            'is_valid': self.is_valid,
            'warnings': self.warnings,
        }


class PhysicsVerifier:
    """Verifies surrogate predictions using real physics simulation."""

    def __init__(self, config: OptimizationConfig):
        self.config = config
        self.oracle = SimulationOracle(OracleConfig(
            property_model=config.family[0],
            nozzle_type=config.family[1],
            epsilon=config.family[2] if config.family[2] else 1.0,
        ))
        self.evaluation_count = 0

    def _build_oracle_config(self, design_values: dict[str, float]) -> OracleConfig:
        """Build OracleConfig from design values."""
        features = self._build_features(design_values)
        return OracleConfig(
            property_model=self.config.family[0],
            nozzle_type=self.config.family[1],
            epsilon=features.get('epsilon', 1.0),
            flight_Mach=features.get('flight_mach', self.config.mission.mach),
            flight_alt_m=features.get('altitude_m', self.config.mission.altitude_m),
            pr_compressor=features.get('pr_compressor'),
            t3_target=features.get('t3_target'),
            eta_c=features.get('eta_c'),
            eta_t=features.get('eta_t'),
            eta_comb=features.get('eta_comb'),
        )

    def _build_features(self, design_values: dict[str, float]) -> dict[str, float]:
        """Build complete feature vector from design values + fixed values."""
        features = {}
        for var in self.config.design_variables:
            features[var.name] = design_values.get(var.name, var.default)
        for var in self.config.fixed_variables:
            features[var.name] = design_values.get(var.name, var.default)
        return features

    def verify(self, candidate: Candidate) -> VerificationResult:
        """Run physics verification for a single candidate.

        Parameters
        ----------
        candidate : Candidate
            Surrogate-evaluated candidate to verify.

        Returns
        -------
        VerificationResult
            Verification results with actual physics outputs and errors.
        """
        oracle_config = self._build_oracle_config(candidate.design_values)
        oracle_result = self.oracle.evaluate(oracle_config)
        self.evaluation_count += 1

        # Extract actual outputs
        actual_thrust = None
        actual_tsfc = None
        is_valid = False
        warnings = list(oracle_result.warnings)

        if oracle_result.status == OracleStatus.SUCCESS and oracle_result.outputs:
            actual_thrust = oracle_result.outputs.get('net_thrust_N')
            actual_tsfc = oracle_result.outputs.get('TSFC_kg_per_N_s')

            # Check physical validity
            if (actual_thrust is not None and actual_thrust > 0 and
                actual_tsfc is not None and actual_tsfc > 0):
                is_valid = True

        # Compute prediction errors
        thrust_error_abs = None
        thrust_error_rel = None
        tsfc_error_abs = None
        tsfc_error_rel = None

        pred_thrust = candidate.objectives.thrust
        pred_tsfc = candidate.objectives.tsfc

        if actual_thrust is not None and pred_thrust is not None:
            thrust_error_abs = actual_thrust - pred_thrust
            if pred_thrust != 0:
                thrust_error_rel = 100.0 * thrust_error_abs / pred_thrust

        if actual_tsfc is not None and pred_tsfc is not None:
            tsfc_error_abs = actual_tsfc - pred_tsfc
            if pred_tsfc != 0:
                tsfc_error_rel = 100.0 * tsfc_error_abs / pred_tsfc

        return VerificationResult(
            candidate=candidate,
            oracle_result=oracle_result,
            actual_thrust=actual_thrust,
            actual_tsfc=actual_tsfc,
            thrust_error_abs=thrust_error_abs,
            thrust_error_rel=thrust_error_rel,
            tsfc_error_abs=tsfc_error_abs,
            tsfc_error_rel=tsfc_error_rel,
            is_valid=is_valid,
            warnings=warnings,
        )

    def verify_batch(
        self,
        candidates: list,
        max_verifications: int = 30,
    ) -> list[VerificationResult]:
        """Verify a batch of candidates (up to max_verifications).

        Parameters
        ----------
        candidates : list[Candidate]
            Candidates to verify.
        max_verifications : int
            Maximum number of verifications to perform.

        Returns
        -------
        list[VerificationResult]
            Verification results for each candidate.
        """
        results = []
        for i, candidate in enumerate(candidates):
            if i >= max_verifications:
                break
            result = self.verify(candidate)
            results.append(result)
        return results

    def select_verification_candidates(
        self,
        pareto_candidates: list,
        max_verifications: int = 30,
        diversity_weight: float = 0.3,
    ) -> list:
        """Select diverse candidates from Pareto frontier for verification.

        Uses a combination of objective-space diversity and prediction
        uncertainty to select candidates that maximize information gain.

        Parameters
        ----------
        pareto_candidates : list[Candidate]
            Candidates on the surrogate-predicted Pareto frontier.
        max_verifications : int
            Maximum number of candidates to select.
        diversity_weight : float
            Weight for diversity vs. uncertainty in selection.

        Returns
        -------
        list[Candidate]
            Selected candidates for verification.
        """
        if len(pareto_candidates) <= max_verifications:
            return pareto_candidates

        # Sort by thrust for baseline diversity
        sorted_pareto = sorted(pareto_candidates, key=lambda c: c.objectives.thrust)

        # Use greedy selection: pick first, then maximize minimum distance
        selected = [sorted_pareto[0]]  # Always include lowest thrust
        remaining = sorted_pareto[1:]

        while len(selected) < max_verifications and remaining:
            best_candidate = None
            best_score = -1

            for candidate in remaining:
                # Compute minimum objective-space distance to selected
                min_dist = float('inf')
                for s in selected:
                    d_thrust = abs(candidate.objectives.thrust - s.objectives.thrust)
                    d_tsfc = abs(candidate.objectives.tsfc - s.objectives.tsfc)
                    # Normalize by ranges
                    dist = d_thrust / 20000 + d_tsfc / 1e-5  # rough normalization
                    min_dist = min(min_dist, dist)

                # Add uncertainty bonus
                thrust_unc = candidate.objectives.thrust_uncertainty or 0
                tsfc_unc = candidate.objectives.tsfc_uncertainty or 0
                unc_score = (thrust_unc / 20 + tsfc_unc / 1e-6) if thrust_unc and tsfc_unc else 0

                score = min_dist + diversity_weight * unc_score

                if score > best_score:
                    best_score = score
                    best_candidate = candidate

            if best_candidate:
                selected.append(best_candidate)
                remaining.remove(best_candidate)

        return selected


def compute_verification_statistics(
    results: list,
) -> dict[str, Any]:
    """Compute summary statistics for verification results.

    Parameters
    ----------
    results : list[VerificationResult]
        List of verification results.

    Returns
    -------
    dict
        Summary statistics.
    """
    valid_results = [r for r in results if r.is_valid]

    if not valid_results:
        return {
            'n_total': len(results),
            'n_valid': 0,
            'message': 'No valid verifications',
        }

    thrust_errors = [r.thrust_error_abs for r in valid_results if r.thrust_error_abs is not None]
    thrust_rel_errors = [r.thrust_error_rel for r in valid_results if r.thrust_error_rel is not None]
    tsfc_errors = [r.tsfc_error_abs for r in valid_results if r.tsfc_error_abs is not None]
    tsfc_rel_errors = [r.tsfc_error_rel for r in valid_results if r.tsfc_error_rel is not None]

    def stats(errors):
        if not errors:
            return {}
        return {
            'mean': float(np.mean(errors)),
            'std': float(np.std(errors)),
            'min': float(np.min(errors)),
            'max': float(np.max(errors)),
            'median': float(np.median(errors)),
        }

    return {
        'n_total': len(results),
        'n_valid': len(valid_results),
        'thrust_error_abs': stats(thrust_errors),
        'thrust_error_rel': stats(thrust_rel_errors),
        'tsfc_error_abs': stats(tsfc_errors),
        'tsfc_error_rel': stats(tsfc_rel_errors),
    }