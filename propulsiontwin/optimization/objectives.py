"""Surrogate-based objective evaluation for optimization."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from pathlib import Path

import numpy as np

from propulsiontwin.ml.preprocessing import (
    CONTINUOUS_FEATURES,
    PRIMARY_TARGETS,
    FeatureSchema,
)
from propulsiontwin.ml.persistence import load_artifact, SurrogateArtifact
from propulsiontwin.ml.prediction import SurrogatePredictor, PredictionResult
from propulsiontwin.optimization.config import (
    OptimizationConfig,
    DesignVariable,
    MissionCondition,
    DEFAULT_MISSION,
    DEFAULT_DESIGN_VARIABLES,
)


# Target names for the two objectives
THRUST_TARGET = 'net_thrust_N'
TSFC_TARGET = 'TSFC_kg_per_N_s'


@dataclass
class ObjectiveValues:
    """Objective values for a candidate design.

    Attributes
    ----------
    thrust : float | None
        Net thrust in N (to be maximized).
    tsfc : float | None
        TSFC in kg/(N·s) (to be minimized).
    thrust_uncertainty : float | None
        Predictive standard deviation for thrust.
    tsfc_uncertainty : float | None
        Predictive standard deviation for TSFC.
    all_predictions : dict[str, float | None]
        All target predictions.
    all_uncertainties : dict[str, float | None]
        All target uncertainties.
    warnings : list[str]
        Any warnings from prediction.
    physical_applicability : str
        'supported', 'idealized', or 'unsupported'.
    domain_classification : str
        'within', 'near_boundary', or 'outside'.
    """
    thrust: float | None
    tsfc: float | None
    thrust_uncertainty: float | None
    tsfc_uncertainty: float | None
    all_predictions: dict[str, float | None]
    all_uncertainties: dict[str, float | None]
    warnings: list[str]
    physical_applicability: str
    domain_classification: str

    def is_feasible(self) -> bool:
        """Check if objectives are valid (not None, positive)."""
        return (
            self.thrust is not None
            and self.tsfc is not None
            and self.thrust > 0
            and self.tsfc > 0
            and self.physical_applicability == 'supported'
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            'thrust': self.thrust,
            'tsfc': self.tsfc,
            'thrust_uncertainty': self.thrust_uncertainty,
            'tsfc_uncertainty': self.tsfc_uncertainty,
            'all_predictions': self.all_predictions,
            'all_uncertainties': self.all_uncertainties,
            'warnings': self.warnings,
            'physical_applicability': self.physical_applicability,
            'domain_classification': self.domain_classification,
        }


def load_surrogate_predictors(
    model_dir: str,
    config: OptimizationConfig,
) -> tuple:
    """Load the two surrogate predictors needed for objectives.

    Parameters
    ----------
    model_dir : str
        Directory containing Phase 8 model artifacts.
    config : OptimizationConfig
        Optimization configuration.

    Returns
    -------
    tuple
        (thrust_predictor, tsfc_predictor)
    """
    from pathlib import Path
    import json

    thrust_path = Path(model_dir) / "surrogate_GaussianProcessRegressor_net_thrust_N.joblib"
    tsfc_path = Path(model_dir) / "surrogate_GaussianProcessRegressor_TSFC_kg_per_N_s.joblib"

    if not thrust_path.exists():
        raise FileNotFoundError(f"Thrust model not found: {thrust_path}")
    if not tsfc_path.exists():
        raise FileNotFoundError(f"TSFC model not found: {tsfc_path}")

    # Load global bounds for domain checking
    dataset_path = Path(model_dir) / "dataset.json"
    global_bounds = {}
    if dataset_path.exists():
        with open(dataset_path) as f:
            data = json.load(f)
        global_bounds_raw = data.get('config', {}).get('feature_bounds', {})
        global_bounds = {k: tuple(v) for k, v in global_bounds_raw.items()}

    thrust_predictor = SurrogatePredictor(str(thrust_path), domain_bounds=global_bounds)
    tsfc_predictor = SurrogatePredictor(str(tsfc_path), domain_bounds=global_bounds)

    # Verify train family matches
    expected_family = config.family
    if thrust_predictor.train_family != expected_family:
        raise ValueError(
            f"Thrust model train_family {thrust_predictor.train_family} "
            f"does not match config {expected_family}"
        )
    if tsfc_predictor.train_family != expected_family:
        raise ValueError(
            f"TSFC model train_family {tsfc_predictor.train_family} "
            f"does not match config {expected_family}"
        )

    return thrust_predictor, tsfc_predictor


@dataclass
class SurrogateObjectiveEvaluator:
    """Evaluates optimization objectives using surrogate models.

    Parameters
    ----------
    config : OptimizationConfig
        Optimization configuration.
    thrust_predictor : SurrogatePredictor
        Loaded thrust predictor.
    tsfc_predictor : SurrogatePredictor
        Loaded TSFC predictor.
    """

    config: OptimizationConfig
    thrust_predictor: SurrogatePredictor
    tsfc_predictor: SurrogatePredictor

    def _build_features(
        self,
        design_values: dict[str, float],
    ) -> dict[str, float]:
        """Build complete feature dictionary from design values + fixed values."""
        features = {}

        # Add design variables
        for var in self.config.design_variables:
            features[var.name] = design_values.get(var.name, var.default)

        # Add fixed variables (mission + geometric)
        for var in self.config.fixed_variables:
            features[var.name] = design_values.get(var.name, var.default)

        return features

    def evaluate(
        self,
        design_values: dict[str, float],
        return_uncertainty: bool = True,
    ) -> ObjectiveValues:
        """Evaluate objectives for a candidate design.

        Parameters
        ----------
        design_values : dict
            Dictionary of design variable values (keys: design variable names).
        return_uncertainty : bool
            Whether to request predictive uncertainty.

        Returns
        -------
        ObjectiveValues
            Structured objective values with uncertainties and metadata.
        """
        features = self._build_features(design_values)
        family = self.config.family

        # Predict thrust
        thrust_result: PredictionResult = self.thrust_predictor.predict(
            features, family, return_uncertainty=True
        )

        # Predict TSFC
        tsfc_result: PredictionResult = self.tsfc_predictor.predict(
            features, family, return_uncertainty=True
        )

        # Combine warnings
        all_warnings = thrust_result.warnings + tsfc_result.warnings

        # Extract key predictions
        thrust = thrust_result.predictions.get('net_thrust_N')
        tsfc = tsfc_result.predictions.get('TSFC_kg_per_N_s')
        thrust_unc = thrust_result.uncertainties.get('net_thrust_N')
        tsfc_unc = tsfc_result.uncertainties.get('TSFC_kg_per_N_s')

        # Determine overall applicability (conservative: worst case)
        applicability = thrust_result.physical_applicability
        if tsfc_result.physical_applicability == 'unsupported':
            applicability = 'unsupported'
        elif applicability != 'unsupported' and tsfc_result.physical_applicability == 'idealized':
            applicability = 'idealized'

        # Domain classification (conservative: worst case)
        domain_class = thrust_result.domain.classification
        if tsfc_result.domain.classification == 'outside':
            domain_class = 'outside'
        elif domain_class != 'outside' and tsfc_result.domain.classification == 'near_boundary':
            domain_class = 'near_boundary'

        # Merge all predictions and uncertainties
        all_predictions = {**thrust_result.predictions, **tsfc_result.predictions}
        all_uncertainties = {**thrust_result.uncertainties, **tsfc_result.uncertainties}

        return ObjectiveValues(
            thrust=thrust,
            tsfc=tsfc,
            thrust_uncertainty=thrust_unc,
            tsfc_uncertainty=tsfc_unc,
            all_predictions=all_predictions,
            all_uncertainties=all_uncertainties,
            warnings=thrust_result.warnings + tsfc_result.warnings,
            physical_applicability=applicability,
            domain_classification=domain_class,
        )


def create_objective_evaluator(
    config: OptimizationConfig,
    model_dir: str,
) -> 'SurrogateObjectiveEvaluator':
    """Factory function to create the objective evaluator.

    Parameters
    ----------
    config : OptimizationConfig
        Optimization configuration.
    model_dir : str
        Directory containing Phase 8 model artifacts.

    Returns
    -------
    SurrogateObjectiveEvaluator
        Ready-to-use evaluator.
    """
    thrust_pred, tsfc_pred = load_surrogate_predictors(model_dir, config)
    return SurrogateObjectiveEvaluator(config, thrust_pred, tsfc_pred)