"""Constraint checking and out-of-distribution detection for optimization."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from pathlib import Path

import numpy as np
import joblib

from propulsiontwin.ml.preprocessing import (
    CONTINUOUS_FEATURES,
    FeatureSchema,
)
from propulsiontwin.ml.persistence import load_artifact
from propulsiontwin.optimization.config import OptimizationConfig


@dataclass
class ConstraintResult:
    """Result of constraint checking.

    Attributes
    ----------
    is_feasible : bool
        True if all constraints satisfied.
    violations : list[str]
        List of violated constraint descriptions.
    warnings : list[str]
        Non-fatal warnings.
    """
    is_feasible: bool
    violations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def add_violation(self, msg: str):
        self.violations.append(msg)
        self.is_feasible = False

    def add_warning(self, msg: str):
        self.warnings.append(msg)


class ConstraintChecker:
    """Checks physical and bounds constraints for candidate designs."""

    def __init__(self, config: OptimizationConfig):
        self.config = config

    def check_bounds(self, features: dict[str, float]) -> ConstraintResult:
        """Check that all features are within their configured bounds."""
        result = ConstraintResult(is_feasible=True)

        for var in self.config.all_variables():
            val = features.get(var.name)
            if val is None:
                result.add_violation(f"Missing feature: {var.name}")
                continue

            if val < var.lower_bound - 1e-9:
                result.add_violation(
                    f"{var.name}={val:.4f} below lower bound {var.lower_bound}"
                )
            elif val > var.upper_bound + 1e-9:
                result.add_violation(
                    f"{var.name}={val:.4f} above upper bound {var.upper_bound}"
                )

        return result

    def check_fixed_values(self, features: dict[str, float]) -> ConstraintResult:
        """Check that fixed variables have their required values."""
        result = ConstraintResult(is_feasible=True)

        for var in self.config.fixed_variables:
            val = features.get(var.name)
            if val is None:
                result.add_violation(f"Missing fixed feature: {var.name}")
            elif abs(val - var.default) > 1e-6:
                result.add_violation(
                    f"Fixed variable {var.name}={val:.6f} != required {var.default}"
                )

        # Specific check: epsilon must be 1.0 for convergent
        if features.get('epsilon', 1.0) != 1.0:
            result.add_violation("epsilon must be 1.0 for convergent nozzle")

        return result

    def check_physical(self, features: dict[str, float]) -> ConstraintResult:
        """Check physical consistency of design parameters."""
        result = ConstraintResult(is_feasible=True)

        # Component efficiencies must be in (0, 1]
        for name in ['eta_c', 'eta_t', 'eta_comb']:
            val = features.get(name)
            if val is not None and (val <= 0 or val > 1.0):
                result.add_violation(f"{name}={val} not in (0, 1]")

        # Pressure ratio > 1
        pr = features.get('pr_compressor')
        if pr is not None and pr <= 1.0:
            result.add_violation(f"pr_compressor={pr} must be > 1")

        # Turbine inlet temperature must be reasonable
        t3 = features.get('t3_target')
        if t3 is not None and (t3 < 800 or t3 > 2200):
            result.add_violation(f"t3_target={t3} K outside reasonable range")

        # Mach number must be non-negative
        mach = features.get('flight_mach')
        if mach is not None and mach < 0:
            result.add_violation(f"flight_mach={mach} must be >= 0")

        return result

    def check_all(self, features: dict[str, float]) -> ConstraintResult:
        """Run all constraint checks."""
        result = ConstraintResult(is_feasible=True)

        for check in [self.check_fixed_values, self.check_bounds, self.check_physical]:
            r = check(features)
            if not r.is_feasible:
                result.is_feasible = False
            result.violations.extend(r.violations)
            result.warnings.extend(r.warnings)

        return result


@dataclass
class OODResult:
    """Result of out-of-distribution check.

    Attributes
    ----------
    is_ood : bool
        True if candidate is out-of-distribution.
    distance : float
        Normalized distance metric (0 = in training set, larger = farther).
    threshold : float
        Threshold used for OOD decision.
    method : str
        Method used for OOD detection.
    """
    is_ood: bool
    distance: float
    threshold: float
    method: str


class FeatureSupportChecker:
    """Checks if a candidate is within the supported feature space.

    Uses training data distances to establish support region.
    """

    def __init__(
        self,
        config: OptimizationConfig,
        model_dir: str,
        ood_threshold_percentile: float = 95.0,
    ):
        self.config = config
        self.ood_threshold_percentile = ood_threshold_percentile
        self._load_training_data(model_dir)
        self._compute_thresholds()

    def _load_training_data(self, model_dir: str):
        """Load training feature data from Phase 8 artifacts."""
        # Load the thrust model artifact which contains training bounds and data
        artifact = load_artifact(
            str(Path(model_dir) / "surrogate_GaussianProcessRegressor_net_thrust_N.joblib")
        )

        # The artifact contains family-specific training bounds
        self.train_bounds = artifact.train_bounds
        self.train_family = artifact.train_family

        # Also load global dataset bounds from dataset config for bounds checking
        # The global bounds cover the full design space including mission conditions
        try:
            import json
            dataset_path = Path(model_dir) / "dataset.json"
            if dataset_path.exists():
                with open(dataset_path) as f:
                    data = json.load(f)
                global_bounds_raw = data.get('config', {}).get('feature_bounds', {})
                # Convert lists to tuples for consistency
                self.global_bounds = {k: tuple(v) for k, v in global_bounds_raw.items()}
            else:
                self.global_bounds = {}
        except Exception:
            self.global_bounds = {}

        # Try to load actual training feature matrix from dataset
        # This would be more accurate for OOD detection
        self._load_dataset_features(model_dir)

    def _load_dataset_features(self, model_dir: str):
        """Load the actual Phase 8 training feature matrix for distance calculations."""
        try:
            import json
            dataset_path = Path(model_dir) / "dataset.json"
            if dataset_path.exists():
                with open(dataset_path) as f:
                    data = json.load(f)

                # Extract features for supported records of the correct family
                features_list = []
                for rd in data['records']:
                    dp = rd['design_point']
                    fam = (dp['family']['property_model'],
                           dp['family']['nozzle_type'],
                           dp['family']['epsilon'])
                    if fam == self.train_family and rd['validity'] == 'supported':
                        feat = dp['features']
                        # Only continuous features in the right order
                        row = [feat[name] for name in CONTINUOUS_FEATURES]
                        features_list.append(row)

                if features_list:
                    self.training_features = np.array(features_list)
                    print(f"Loaded {len(self.training_features)} training features for OOD detection")
                else:
                    self.training_features = None
            else:
                self.training_features = None
        except Exception as e:
            print(f"Warning: Could not load dataset features for OOD: {e}")
            self.training_features = None

    def _compute_thresholds(self):
        """Compute OOD threshold from training feature distances."""
        if self.training_features is None or len(self.training_features) < 2:
            # Fallback: use a conservative threshold
            self.ood_threshold = 3.0  # Standard deviations
            self.distance_method = "fallback"
            return

        # Compute pairwise distances in standardized feature space
        # Standardize using training data statistics
        self.feature_means = np.mean(self.training_features, axis=0)
        self.feature_stds = np.std(self.training_features, axis=0)
        self.feature_stds[self.feature_stds == 0] = 1.0

        standardized = (self.training_features - self.feature_means) / self.feature_stds

        # Compute distances to nearest neighbor for each training point
        from scipy.spatial.distance import cdist
        distances = cdist(standardized, standardized)
        np.fill_diagonal(distances, np.inf)
        nn_distances = np.min(distances, axis=1)

        # Threshold at specified percentile
        self.ood_threshold = np.percentile(nn_distances, self.ood_threshold_percentile)
        self.distance_method = "knn_standardized"
        print(f"OOD threshold ({self.ood_threshold_percentile}th percentile): {self.ood_threshold:.3f}")

    def check_ood(self, features: dict[str, float]) -> OODResult:
        """Check if a candidate is out-of-distribution.

        Uses a hybrid approach:
        1. First check if within global dataset bounds (if not, OOD)
        2. If within global bounds, check KNN distance against threshold
        3. Only flag as OOD if outside global bounds OR (within bounds AND KNN distance > threshold)

        Parameters
        ----------
        features : dict
            Continuous feature values.

        Returns
        -------
        OODResult
            OOD classification with distance and threshold.
        """
        # First check global bounds - if outside global bounds, definitely OOD
        bounds_result = self._check_ood_bounds(features, use_global=True)
        if bounds_result.is_ood:
            return OODResult(
                is_ood=True,
                distance=bounds_result.distance,
                threshold=bounds_result.threshold,
                method=f"{bounds_result.method}+knn",
            )

        # Within global bounds - check KNN distance if training data available
        if self.training_features is None:
            # Within global bounds and no training data for KNN - not OOD
            return OODResult(
                is_ood=False,
                distance=0.0,
                threshold=1.0,
                method="bounds_only",
            )

        # Within global bounds - check KNN distance against family-specific training data
        x = np.array([features.get(name, 0.0) for name in CONTINUOUS_FEATURES])
        x_std = (x - self.feature_means) / self.feature_stds

        diff = self.training_features - x
        diff_std = diff / self.feature_stds
        distances = np.sqrt(np.sum(diff_std**2, axis=1))
        min_dist = np.min(distances)

        is_ood = min_dist > self.ood_threshold

        return OODResult(
            is_ood=is_ood,
            distance=min_dist,
            threshold=self.ood_threshold,
            method=self.distance_method,
        )

    def _check_ood_bounds(self, features: dict[str, float], use_global: bool = False) -> OODResult:
        """OOD check using bounds (global or family-specific).

        When using global bounds, skip epsilon since it's family-specific
        (fixed at 1.0 for convergent nozzles).
        """
        bounds_dict = self.global_bounds if use_global else self.train_bounds
        is_ood = False
        max_dist = 0.0

        for name in CONTINUOUS_FEATURES:
            # Skip epsilon for global bounds check - it's family-specific
            if use_global and name == 'epsilon':
                continue

            feature_bounds = bounds_dict.get(name)
            if feature_bounds is None:
                continue
            lo, hi = feature_bounds
            val = features.get(name, 0)
            span = hi - lo
            if span <= 0:
                continue
            if val < lo:
                is_ood = True
                dist = (lo - val) / span
                max_dist = max(max_dist, dist)
            elif val > hi:
                is_ood = True
                dist = (val - hi) / span
                max_dist = max(max_dist, dist)

        method = "global_bounds" if use_global else "family_bounds"
        return OODResult(
            is_ood=is_ood,
            distance=max_dist,
            threshold=1.0,
            method=method,
        )


class OutOfDistributionChecker:
    """Combined OOD and constraint checker for optimization."""

    def __init__(self, config: OptimizationConfig, model_dir: str):
        self.config = config
        self.feature_checker = FeatureSupportChecker(
            config, model_dir, config.ood_threshold_percentile
        )
        self.constraint_checker = ConstraintChecker(config)

    def check_candidate(self, features: dict[str, float]) -> tuple[ConstraintResult, OODResult]:
        """Run all checks on a candidate.

        Returns
        -------
        tuple
            (constraint_result, ood_result)
        """
        constraints = self.constraint_checker.check_all(features)
        ood = self.feature_checker.check_ood(features)

        # If OOD, mark as infeasible
        if ood.is_ood:
            constraints.is_feasible = False
            constraints.violations.append(
                f"Out-of-distribution: distance={ood.distance:.3f} > "
                f"threshold={ood.threshold:.3f} ({ood.method})"
            )

        return constraints, ood