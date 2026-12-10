"""Model training, comparison, and selection.

Trains all candidate surrogate models on the training partition,
evaluates on the validation partition, and selects the best model per
target/configuration family based on validation performance (never test
set performance). Results are compared against a
``DummyRegressor`` baseline.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from propulsiontwin.ml.models import (
    MODEL_PARAMS,
    all_model_names,
    build_model,
    supports_uncertainty,
)
from propulsiontwin.ml.preprocessing import ALL_TARGETS, PreprocessedData


@dataclass
class ModelResult:
    """Results for a single trained model on a single target.

    Attributes
    ----------
    model_name : str
    target : str
    pipeline : sklearn.pipeline.Pipeline
        The fitted model pipeline.
    train_metrics : dict
        Metrics on the training partition.
    val_metrics : dict
        Metrics on the validation partition.
    supports_uncertainty : bool
    train_family : str | None
        Configuration family this model is valid for (or None for
        pooled models).
    """

    model_name: str
    target: str
    pipeline: Any
    train_metrics: dict[str, float] = field(default_factory=dict)
    val_metrics: dict[str, float] = field(default_factory=dict)
    supports_uncertainty: bool = False
    train_family: str | None = None


def _regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    """Compute standard regression metrics.

    Parameters
    ----------
    y_true : np.ndarray
        Ground-truth target values (may contain NaN).
    y_pred : np.ndarray
        Predicted target values.

    Returns
    -------
    dict
        MAE, RMSE, R-squared, NRMSE, max absolute error, and n_valid.
    """
    mask = np.isfinite(y_true) & np.isfinite(y_pred)
    if not np.any(mask):
        return {
            'mae': float('nan'),
            'rmse': float('nan'),
            'r2': float('nan'),
            'nrmse': float('nan'),
            'max_abs_error': float('nan'),
            'n_valid': 0,
        }

    yt = y_true[mask]
    yp = y_pred[mask]

    mae = float(mean_absolute_error(yt, yp))
    rmse = float(np.sqrt(mean_squared_error(yt, yp)))
    r2 = float(r2_score(yt, yp))

    # Normalized RMSE by the range of the target (guard against zero range).
    y_range = float(yt.max() - yt.min())
    nrmse = float(rmse / y_range) if y_range > 0 else float('nan')

    max_abs = float(np.max(np.abs(yt - yp))) if yt.size else float('nan')

    return {
        'mae': mae,
        'rmse': rmse,
        'r2': r2,
        'nrmse': nrmse,
        'max_abs_error': max_abs,
        'n_valid': int(np.count_nonzero(mask)),
    }


def train_model(
    name: str,
    target: str,
    data,
    train_family: str | None = None,
) -> ModelResult:
    """Train a single model on a single target.

    Parameters
    ----------
    name : str
        Model name.
    target : str
        Target variable name.
    data : PreprocessedData
        Preprocessed train/val/test partitions.
    train_family : str | None
        Configuration family this model is valid for.

    Returns
    -------
    ModelResult
        Fitted model and train/validation metrics.
    """
    pipeline = build_model(name)

    y_train = data.y_train[target]
    y_val = data.y_val[target]

    # Training mask: finite targets only.
    train_mask = np.isfinite(y_train)
    val_mask = np.isfinite(y_val)

    if not np.any(train_mask):
        # No valid training targets: return an unfitted pipeline with NaN metrics.
        return ModelResult(
            model_name=name,
            target=target,
            pipeline=pipeline,
            train_metrics=_regression_metrics(
                np.array([np.nan]), np.array([np.nan])
            ),
            val_metrics=_regression_metrics(
                np.array([np.nan]), np.array([np.nan])
            ),
            supports_uncertainty=supports_uncertainty(name),
            train_family=train_family,
        )

    pipeline.fit(data.X_train[train_mask], y_train[train_mask])

    train_pred = pipeline.predict(data.X_train[train_mask])
    train_metrics = _regression_metrics(y_train[train_mask], train_pred)

    if np.any(val_mask):
        val_pred = pipeline.predict(data.X_val[val_mask])
        val_metrics = _regression_metrics(y_val[val_mask], val_pred)
    else:
        val_metrics = _regression_metrics(
            np.array([np.nan]), np.array([np.nan])
        )

    return ModelResult(
        model_name=name,
        target=target,
        pipeline=pipeline,
        train_metrics=train_metrics,
        val_metrics=val_metrics,
        supports_uncertainty=supports_uncertainty(name),
        train_family=train_family,
    )


def train_all_models(
    data,
    targets: list[str] | None = None,
    models: list[str] | None = None,
    train_family: str | None = None,
) -> dict[str, dict[str, ModelResult]]:
    """Train all candidate models on all targets.

    Parameters
    ----------
    data : PreprocessedData
        Preprocessed partitions.
    targets : list of str | None
        Targets to train. Defaults to all targets.
    models : list of str | None
        Model names to train. Defaults to all models.
    train_family : str | None
        Configuration family for family-specific models.

    Returns
    -------
    dict
        ``results[model_name][target]`` -> :class:`ModelResult`.
    """
    targets = targets or ALL_TARGETS
    models = models or all_model_names()

    results: dict[str, dict[str, ModelResult]] = {}
    for name in models:
        results[name] = {}
        for target in targets:
            results[name][target] = train_model(
                name, target, data, train_family=train_family
            )
    return results


def select_best_model(
    results: dict[str, dict[str, ModelResult]],
    target: str,
) -> ModelResult:
    """Select the best model for a target based on validation RMSE.

    Comparison is against the ``DummyRegressor`` baseline; a model is only
    selected if it improves on the baseline (lower validation RMSE).
    Ties fall back to the baseline.

    Parameters
    ----------
    results : dict
        ``results[model_name][target]`` -> :class:`ModelResult`.
    target : str
        Target variable name.

    Returns
    -------
    ModelResult
        The best model for the target (may be the DummyRegressor baseline
        if no model beats it).
    """
    baseline = results.get('DummyRegressor', {}).get(target)
    if baseline is None:
        raise ValueError(f'No baseline result for target: {target}')

    baseline_rmse = baseline.val_metrics.get('rmse', float('inf'))
    best = baseline
    best_rmse = baseline_rmse

    for name, model_results in results.items():
        if name == 'DummyRegressor':
            continue
        result = model_results.get(target)
        if result is None:
            continue
        rmse = result.val_metrics.get('rmse', float('inf'))
        if np.isfinite(rmse) and rmse < best_rmse:
            best = result
            best_rmse = rmse

    return best


def select_best_models(
    results: dict[str, dict[str, ModelResult]],
) -> dict[str, ModelResult]:
    """Select the best model for every target.

    Parameters
    ----------
    results : dict
        ``results[model_name][target]`` -> :class:`ModelResult`.

    Returns
    -------
    dict
        ``target`` -> best :class:`ModelResult`.
    """
    targets = set()
    for model_results in results.values():
        targets.update(model_results.keys())

    return {
        target: select_best_model(results, target)
        for target in targets
    }


def model_summary_table(
    results: dict[str, dict[str, ModelResult]],
) -> list[dict[str, Any]]:
    """Build a summary table of train/validation metrics for all models.

    Returns
    -------
    list of dict
        One row per (model, target) with train and val metrics.
    """
    rows: list[dict[str, Any]] = []
    for name, model_results in results.items():
        for target, result in model_results.items():
            rows.append(
                {
                    'model': name,
                    'target': target,
                    'train_mae': result.train_metrics.get('mae'),
                    'train_rmse': result.train_metrics.get('rmse'),
                    'train_r2': result.train_metrics.get('r2'),
                    'val_mae': result.val_metrics.get('mae'),
                    'val_rmse': result.val_metrics.get('rmse'),
                    'val_r2': result.val_metrics.get('r2'),
                    'supports_uncertainty': result.supports_uncertainty,
                    'train_family': result.train_family,
                }
            )
    return rows
