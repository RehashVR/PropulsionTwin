"""Surrogate model definitions.

Defines the candidate surrogate models compared against a
``DummyRegressor`` baseline:

* DummyRegressor - mean baseline
* Ridge - linear reference
* RandomForestRegressor - nonlinear ensemble
* ExtraTreesRegressor - randomized tree ensemble
* HistGradientBoostingRegressor - gradient boosting
* GaussianProcessRegressor - Matérn kernel with predictive uncertainty

All models are wrapped in scikit-learn pipelines that include the
preprocessing (scaling + one-hot encoding) to prevent data leakage.
"""

from __future__ import annotations

from typing import Any

from sklearn.dummy import DummyRegressor
from sklearn.ensemble import (
    ExtraTreesRegressor,
    HistGradientBoostingRegressor,
    RandomForestRegressor,
)
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import Matern
from sklearn.linear_model import Ridge

from propulsiontwin.ml.preprocessing import (
    ALL_TARGETS,
    build_preprocessor,
    MODEL_FEATURES,
    FeatureSchema,
)


# Default hyperparameters for each candidate model. These are fixed
# (not tuned) to keep the comparison fair and reproducible.
MODEL_PARAMS: dict[str, dict[str, Any]] = {
    'DummyRegressor': {
        'strategy': 'mean',
    },
    'Ridge': {
        'alpha': 1.0,
        'random_state': 42,
    },
    'RandomForestRegressor': {
        'n_estimators': 200,
        'max_depth': None,
        'min_samples_leaf': 2,
        'random_state': 42,
        'n_jobs': 1,
    },
    'ExtraTreesRegressor': {
        'n_estimators': 200,
        'max_depth': None,
        'min_samples_leaf': 2,
        'random_state': 42,
        'n_jobs': 1,
    },
    'HistGradientBoostingRegressor': {
        'max_iter': 200,
        'max_depth': None,
        'min_samples_leaf': 2,
        'learning_rate': 0.1,
        'random_state': 42,
    },
    'GaussianProcessRegressor': {
        # Matérn kernel with nu=1.5 is a sensible default for smooth
        # but non-differentiable physical response surfaces.
        'kernel': Matern(length_scale=1.0, nu=1.5),
        'alpha': 1e-6,
        'normalize_y': True,
        'n_restarts_optimizer': 2,
        'random_state': 42,
    },
}

# Models that support predictive uncertainty via predict(return_std=True).
UNCERTAINTY_MODELS = {'GaussianProcessRegressor'}


def build_model(
    name: str,
    preprocessor=None,
) -> Any:
    """Build a (unfitted) model for the given name.

    Preprocessing is applied separately (the preprocessor is fitted in
    :func:`propulsiontwin.ml.preprocessing.preprocess` and applied to
    the arrays before training). The returned model is fit directly on
    preprocessed arrays.

    Parameters
    ----------
    name : str
        Model name (one of ``MODEL_PARAMS`` keys).
    preprocessor : object, optional
        Accepted for API compatibility but not used; preprocessing is
        applied upstream.

    Returns
    -------
    Any
        The unfitted scikit-learn model.
    """
    if name not in MODEL_PARAMS:
        raise ValueError(f'Unknown model name: {name}')

    params = dict(MODEL_PARAMS[name])

    # GaussianProcessRegressor does not accept n_jobs; strip if present.
    if name == 'GaussianProcessRegressor':
        params.pop('n_jobs', None)

    model_cls = _model_class(name)
    return model_cls(**params)


def _model_class(name: str):
    """Return the scikit-learn model class for a name."""
    classes = {
        'DummyRegressor': DummyRegressor,
        'Ridge': Ridge,
        'RandomForestRegressor': RandomForestRegressor,
        'ExtraTreesRegressor': ExtraTreesRegressor,
        'HistGradientBoostingRegressor': HistGradientBoostingRegressor,
        'GaussianProcessRegressor': GaussianProcessRegressor,
    }
    if name not in classes:
        raise ValueError(f'Unknown model name: {name}')
    return classes[name]


def supports_uncertainty(name: str) -> bool:
    """Return True if the model supports ``predict(return_std=True)``."""
    return name in UNCERTAINTY_MODELS


def all_model_names() -> list[str]:
    """Return the ordered list of candidate model names."""
    return list(MODEL_PARAMS.keys())


def default_schema() -> FeatureSchema:
    """Return the default feature schema."""
    return FeatureSchema()
