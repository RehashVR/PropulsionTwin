"""Persistence for optimization results and metadata."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any
from pathlib import Path
import json
import csv
import time

import numpy as np

from propulsiontwin.optimization.config import OptimizationConfig
from propulsiontwin.optimization.optimizer import (
    OptimizationResult,
    Candidate,
)
from propulsiontwin.optimization.verification import VerificationResult


class OptimizationPersistence:
    """Handles persistence of optimization results."""

    def __init__(self, output_dir: str):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def save_optimization_result(self, result, filename: str = None) -> Path:
        """Save complete optimization result to JSON.

        Parameters
        ----------
        result : OptimizationResult
            Optimization result to save.
        filename : str, optional
            Custom filename (default: optimization_result_<timestamp>.json).

        Returns
        -------
        Path
            Path to saved file.
        """
        if filename is None:
            timestamp = int(time.time())
            filename = f"optimization_result_{timestamp}.json"

        filepath = self.output_dir / filename

        # Convert to serializable dict
        data = result.to_dict()

        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2, default=str)

        return filepath

    def save_candidates_csv(self, candidates: list, filename: str = None) -> Path:
        """Save all candidates to CSV for analysis.

        Parameters
        ----------
        candidates : list[Candidate]
            List of candidates to save.
        filename : str, optional
            Custom filename.

        Returns
        -------
        Path
            Path to saved file.
        """
        if filename is None:
            timestamp = int(time.time())
            filename = f"candidates_{timestamp}.csv"

        filepath = self.output_dir / filename

        if not candidates:
            # Create empty CSV with headers
            with open(filepath, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    'trial_number', 'thrust', 'tsfc', 'thrust_unc', 'tsfc_unc',
                    'is_feasible', 'is_ood', 'constraints_violated',
                    'design_values', 'timestamp'
                ])
            return filepath

        with open(filepath, 'w', newline='') as f:
            writer = csv.writer(f)
            # Headers
            writer.writerow([
                'trial_number',
                'thrust',
                'tsfc',
                'thrust_uncertainty',
                'tsfc_uncertainty',
                'is_feasible',
                'is_ood',
                'constraints_violated',
                'physical_applicability',
                'domain_classification',
                'design_values_json',
                'timestamp',
            ])

            for c in candidates:
                writer.writerow([
                    c.trial_number,
                    c.objectives.thrust,
                    c.objectives.tsfc,
                    c.objectives.thrust_uncertainty,
                    c.objectives.tsfc_uncertainty,
                    c.is_feasible(),
                    c.ood.is_ood,
                    '; '.join(c.constraints.violations),
                    c.objectives.physical_applicability,
                    c.objectives.domain_classification,
                    json.dumps(c.design_values),
                    c.timestamp,
                ])

        return filepath

    def save_pareto_csv(self, pareto_candidates: list, filename: str = None) -> Path:
        """Save Pareto frontier candidates to CSV.

        Parameters
        ----------
        pareto_candidates : list[Candidate]
            Pareto-optimal candidates.
        filename : str, optional
            Custom filename.

        Returns
        -------
        Path
            Path to saved file.
        """
        if filename is None:
            timestamp = int(time.time())
            filename = f"pareto_frontier_{timestamp}.csv"

        filepath = self.output_dir / filename

        with open(filepath, 'w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow([
                'rank', 'thrust', 'tsfc', 'thrust_uncertainty', 'tsfc_uncertainty',
                'design_values_json',
            ])

            for i, c in enumerate(pareto_candidates):
                writer.writerow([
                    i,
                    c.objectives.thrust,
                    c.objectives.tsfc,
                    c.objectives.thrust_uncertainty,
                    c.objectives.tsfc_uncertainty,
                    json.dumps(c.design_values),
                ])

        return filepath

    def save_verification_results(
        self,
        results: list,
        filename: str = None,
    ) -> Path:
        """Save verification results to JSON.

        Parameters
        ----------
        results : list[VerificationResult]
            Verification results to save.
        filename : str, optional
            Custom filename.

        Returns
        -------
        Path
            Path to saved file.
        """
        if filename is None:
            timestamp = int(time.time())
            filename = f"verification_results_{timestamp}.json"

        filepath = self.output_dir / filename

        data = [r.to_dict() for r in results]

        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2, default=str)

        return filepath

    def save_verification_csv(
        self,
        results: list,
        filename: str = None,
    ) -> Path:
        """Save verification results to CSV for analysis.

        Parameters
        ----------
        results : list[VerificationResult]
            Verification results.
        filename : str, optional
            Custom filename.

        Returns
        -------
        Path
            Path to saved file.
        """
        if filename is None:
            timestamp = int(time.time())
            filename = f"verification_results_{timestamp}.csv"

        filepath = self.output_dir / filename

        with open(filepath, 'w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow([
                'candidate_trial',
                'pred_thrust', 'actual_thrust', 'thrust_error_abs', 'thrust_error_rel_pct',
                'pred_tsfc', 'actual_tsfc', 'tsfc_error_abs', 'tsfc_error_rel_pct',
                'is_valid', 'oracle_status', 'physical_applicability',
                'design_values_json',
            ])

            for r in results:
                c = r.candidate
                writer.writerow([
                    c.trial_number,
                    c.objectives.thrust,
                    r.actual_thrust,
                    r.thrust_error_abs,
                    r.thrust_error_rel,
                    c.objectives.tsfc,
                    r.actual_tsfc,
                    r.tsfc_error_abs,
                    r.tsfc_error_rel,
                    r.is_valid,
                    r.oracle_result.status.value,
                    r.oracle_result.physical_applicability,
                    json.dumps(c.design_values),
                ])

        return filepath

    def save_config(self, config: OptimizationConfig, filename: str = None) -> Path:
        """Save optimization configuration.

        Parameters
        ----------
        config : OptimizationConfig
            Optimization configuration.
        filename : str, optional
            Custom filename.

        Returns
        -------
        Path
            Path to saved file.
        """
        if filename is None:
            filename = "optimization_config.json"

        filepath = self.output_dir / filename

        with open(filepath, 'w') as f:
            json.dump(config.to_dict(), f, indent=2, default=str)

        return filepath


def save_optimization_results(
    result,
    config: OptimizationConfig,
    output_dir: str,
    verification_results: list = None,
) -> dict[str, Path]:
    """Convenience function to save all optimization outputs.

    Parameters
    ----------
    result : OptimizationResult
        Optimization result.
    config : OptimizationConfig
        Configuration used.
    output_dir : str
        Output directory.
    verification_results : list[VerificationResult], optional
        Verification results.

    Returns
    -------
    dict[str, Path]
        Paths to saved files.
    """
    persistence = OptimizationPersistence(output_dir)

    saved = {}

    # Save config
    saved['config'] = persistence.save_config(config)

    # Save full result
    saved['result'] = persistence.save_optimization_result(result)

    # Save candidates CSV
    saved['candidates_csv'] = persistence.save_candidates_csv(result.candidates)

    # Save Pareto CSV
    saved['pareto_csv'] = persistence.save_pareto_csv(result.pareto_candidates)

    # Save verification results if provided
    if verification_results:
        saved['verification_json'] = persistence.save_verification_results(verification_results)
        saved['verification_csv'] = persistence.save_verification_csv(verification_results)

    return saved