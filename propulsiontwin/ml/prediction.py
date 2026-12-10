"""Reusable prediction interface with domain and applicability checks.

Provides :class:`SurrogatePredictor`, which loads a trained surrogate
pipeline and exposes a ``predict()`` method returning structured results
including predicted outputs, model identifier, training dataset
identifier, prediction uncertainty (where available), domain
classification, and physical-applicability classification.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import joblib
import numpy as np

from propulsiontwin.ml.models import supports_uncertainty
from propulsiontwin.ml.preprocessing import (
    ALL_TARGETS,
    CONTINUOUS_FEATURES,
    CATEGORICAL_FEATURES,
    MODEL_FEATURES,
    feature_matrix_for_prediction,
)
from propulsiontwin.ml.persistence import (
    SurrogateArtifact,
    load_artifact,
)


# Domain-classification thresholds (normalized feature-space distance).
DOMAIN_NEAR_BOUNDARY = 0.90  # within 90% of max training distance


@dataclass
class DomainCheck:
    """Result of an input-domain check.

    Attributes
    ----------
    classification : str
        One of ``'within'``, ``'near_boundary'``, ``'outside'``.
    distance : float
        Normalized distance to the nearest training point in feature
        space (0 = at a training point, larger = farther).
    max_training_distance : float
        Maximum pairwise distance within the training set (reference).
    message : str
        Human-readable explanation.
    """

    classification: str
    distance: float
    max_training_distance: float
    message: str


@dataclass
class PredictionResult:
    """Structured prediction result.

    Attributes
    ----------
    predictions : dict of str -> float | None
        Predicted values keyed by target name (SI units in keys).
    uncertainties : dict of str -> float | None
        Predictive standard deviations (where available).
    model_id : str
        Trained-model identifier.
    dataset_id : str
        Training-dataset identifier.
    domain : DomainCheck
        Input-domain classification.
    physical_applicability : str
        One of ``'supported'``, ``'idealized'``, ``'unsupported'``.
    warnings : list of str
        Non-fatal warning messages.
    """

    predictions: dict[str, float | None]
    uncertainties: dict[str, float | None]
    model_id: str
    dataset_id: str
    domain: DomainCheck
    physical_applicability: str
    warnings: list[str] = field(default_factory=list)


class SurrogatePredictor:
    """Reusable surrogate prediction interface.

    Parameters
    ----------
    artifact_path : str
        Path to a saved model artifact (joblib).
    training_features : np.ndarray
        Training feature matrix (raw, pre-preprocessing) used for domain
        distance calculations.
    training_feature_names : list of str
        Names of the training features in order.
    domain_bounds : dict[str, tuple[float, float]], optional
        Bounds to use for domain checking. If not provided, uses the
        artifact's train_bounds. This allows using global dataset bounds
        for domain checking while using a family-specific model.
    """

    def __init__(
        self,
        artifact_path: str,
        training_features: np.ndarray | None = None,
        training_feature_names: list[str] | None = None,
        domain_bounds: dict[str, tuple[float, float]] | None = None,
    ):
        self.artifact: SurrogateArtifact = load_artifact(artifact_path)
        self.model_id = self.artifact.model_id
        self.dataset_id = self.artifact.dataset_id
        self.pipeline = self.artifact.pipeline
        self.schema = self.artifact.feature_schema
        self.preprocessor = self.artifact.preprocessor
        self.targets = list(self.artifact.targets)
        self.train_family = self.artifact.train_family
        self.train_bounds = self.artifact.train_bounds
        # Use provided domain_bounds or fall back to artifact's train_bounds
        self.domain_bounds = domain_bounds if domain_bounds is not None else self.train_bounds

    def _domain_check(
        self, features: dict[str, float], family: tuple
    ) -> DomainCheck:
        """Classify the input relative to the training domain.

        Uses stored per-feature domain bounds. A feature inside its
        domain range is "within"; outside is "outside"; inside but
        close to an edge is "near_boundary".
        """
        warnings: list[str] = []
        classification = 'within'
        nearest_dist = 0.0  # normalized distance to nearest bound

        # Extract family-specific epsilon for convergent nozzle handling
        _, nozzle_type, family_epsilon = family

        for name in CONTINUOUS_FEATURES:
            # For epsilon in convergent nozzles, use family-specific value (1.0)
            # instead of global bounds, since epsilon is fixed by nozzle type
            if name == 'epsilon':
                bounds = (1.0, 1.0) if nozzle_type == 'convergent' else self.domain_bounds.get(name)
                if bounds is None:
                    continue
            else:
                bounds = self.domain_bounds.get(name)
                if bounds is None:
                    continue

            lo, hi = float(bounds[0]), float(bounds[1])
            val = float(features[name])
            span = hi - lo
            if span <= 0:
                continue
            if val < lo:
                classification = 'outside'
                dist = (lo - val) / span
                nearest_dist = max(nearest_dist, dist)
                warnings.append(
                    f'{name}={val} outside domain range [{lo}, {hi}]'
                )
            elif val > hi:
                classification = 'outside'
                dist = (val - hi) / span
                nearest_dist = max(nearest_dist, dist)
                warnings.append(
                    f'{name}={val} outside domain range [{lo}, {hi}]'
                )
            else:
                dist_to_edge = min(val - lo, hi - val) / span
                nearest_dist = max(nearest_dist, dist_to_edge)

        if classification != 'outside':
            if nearest_dist < 0.05:
                classification = 'near_boundary'
                warnings.append(
                    f'Input near domain boundary '
                    f'(normalized distance to nearest edge {nearest_dist:.2f})'
                )

        message = (
            f'Domain classification: {classification}; '
            f'normalized distance to nearest bound {nearest_dist:.3f}.'
        )

        return DomainCheck(
            classification=classification,
            distance=nearest_dist,
            max_training_distance=1.0,
            message=message,
        )

    def _physical_applicability(
        self, features: dict[str, float], family: tuple, domain: DomainCheck
    ) -> str:
        """Determine physical applicability of a prediction request."""
        property_model, nozzle_type, epsilon = family

        # CD nozzle at off-design with extreme expansion ratio may be
        # overexpanded (idealized only).
        if nozzle_type == 'convergent_divergent' and epsilon > 4.0:
            return 'idealized'

        # Outside training domain -> unsupported.
        if domain.classification == 'outside':
            return 'unsupported'

        return 'supported'

    def predict(
        self,
        features: dict[str, float],
        family: tuple,
        return_uncertainty: bool = True,
    ) -> PredictionResult:
        """Predict performance outputs for a design point.

        Parameters
        ----------
        features : dict
            Design-point feature values (continuous features keyed by
            name).
        family : tuple
            Configuration family ``(property_model, nozzle_type,
            epsilon)``.
        return_uncertainty : bool
            Whether to request predictive uncertainty (only supported by
            GaussianProcessRegressor).

        Returns
        -------
        PredictionResult
            Structured prediction with outputs, uncertainties, model id,
            dataset id, domain check, and physical applicability.
        """
        # Domain check.
        domain = self._domain_check(features, family)

        # Physical applicability.
        applicability = self._physical_applicability(
            features, family, domain
        )

        # Build preprocessed feature row.
        from propulsiontwin.ml.preprocessing import feature_matrix_for_prediction

        X_row = feature_matrix_for_prediction(
            features, family, self.schema, self.preprocessor
        )

        predictions: dict[str, float | None] = {}
        uncertainties: dict[str, float | None] = {}
        warnings: list[str] = list(domain.message and [domain.message] or [])

        if applicability == 'unsupported':
            # Do not invent predictions for unsupported inputs.
            for t in self.targets:
                predictions[t] = None
                uncertainties[t] = None
            warnings.append(
                'Input outside supported training domain; no prediction '
                'returned.'
            )
            return PredictionResult(
                predictions=predictions,
                uncertainties=uncertainties,
                model_id=self.model_id,
                dataset_id=self.dataset_id,
                domain=domain,
                physical_applicability=applicability,
                warnings=warnings,
            )

        # Predict each target.
        for target in self.targets:
            model = self.pipeline
            try:
                if supports_uncertainty(self.artifact.model_name) and return_uncertainty:
                    pred, std = model.predict(X_row, return_std=True)
                    predictions[target] = float(pred[0])
                    uncertainties[target] = float(std[0])
                else:
                    pred = model.predict(X_row)
                    predictions[target] = float(pred[0])
                    uncertainties[target] = None
            except Exception as exc:  # noqa: BLE001
                predictions[target] = None
                uncertainties[target] = None
                warnings.append(
                    f'Prediction failed for {target}: {exc}'
                )

        # Physical consistency: do not return negative thrust/pressure.
        for key in ('net_thrust_N', 'TSFC_kg_per_N_s'):
            if predictions.get(key) is not None and predictions[key] < 0:
                predictions[key] = 0.0
                warnings.append(
                    f'{key} clamped to 0 (negative prediction is '
                    f'unphysical).'
                )

        return PredictionResult(
            predictions=predictions,
            uncertainties=uncertainties,
            model_id=self.model_id,
            dataset_id=self.dataset_id,
            domain=domain,
            physical_applicability=applicability,
            warnings=warnings,
        )