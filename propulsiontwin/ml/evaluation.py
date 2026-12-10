"""Evaluation metrics and diagnostic plots.

Computes MAE, RMSE, R-squared, NRMSE, and max absolute error for every
target and model, and generates Plotly diagnostic charts (parity plots,
residual plots, model comparison charts) under
``results/surrogate_models/plots/``.
"""

from __future__ import annotations

import os
from typing import Any

import numpy as np

try:
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots

    _PLOTLY_AVAILABLE = True
except ImportError:  # pragma: no cover - plotly optional
    _PLOTLY_AVAILABLE = False

from propulsiontwin.ml.models import all_model_names, supports_uncertainty
from propulsiontwin.ml.preprocessing import ALL_TARGETS
from propulsiontwin.ml.training import ModelResult, _regression_metrics


def evaluate_on_test(
    results: dict[str, dict[str, ModelResult]],
    X_test: np.ndarray,
    y_test: dict[str, np.ndarray],
) -> dict[str, dict[str, dict[str, float]]]:
    """Evaluate every model on the held-out test partition.

    Parameters
    ----------
    results : dict
        ``results[model_name][target]`` -> :class:`ModelResult` (fitted
        pipelines).
    X_test : np.ndarray
        Test feature matrix.
    y_test : dict of str -> np.ndarray
        Test target vectors.

    Returns
    -------
    dict
        ``metrics[model_name][target]`` -> metric dict.
    """
    metrics: dict[str, dict[str, dict[str, float]]] = {}
    for name, model_results in results.items():
        metrics[name] = {}
        for target, result in model_results.items():
            pipeline = result.pipeline
            y_true = y_test[target]
            mask = np.isfinite(y_true)
            if not np.any(mask):
                metrics[name][target] = _regression_metrics(
                    np.array([np.nan]), np.array([np.nan])
                )
                continue
            y_pred = pipeline.predict(X_test[mask])
            metrics[name][target] = _regression_metrics(
                y_true[mask], y_pred
            )
    return metrics


def best_model_per_target(
    test_metrics: dict[str, dict[str, dict[str, float]]],
) -> dict[str, str]:
    """Return the best model name per target based on test RMSE.

    Parameters
    ----------
    test_metrics : dict
        ``metrics[model_name][target]`` -> metric dict.

    Returns
    -------
    dict
        ``target`` -> best model name.
    """
    best: dict[str, str] = {}
    for target in ALL_TARGETS:
        best_name = None
        best_rmse = float('inf')
        for name, model_metrics in test_metrics.items():
            m = model_metrics.get(target, {})
            rmse = m.get('rmse', float('inf'))
            if np.isfinite(rmse) and rmse < best_rmse:
                best_rmse = rmse
                best_name = name
        best[target] = best_name
    return best


# ---------------------------------------------------------------------------
# Diagnostic plots
# ---------------------------------------------------------------------------

def _ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def _fig_to_html(fig, path: str) -> str:
    """Write a Plotly figure to a standalone HTML file."""
    _ensure_dir(os.path.dirname(path))
    fig.write_html(path)
    return path


def parity_plot(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    target: str,
    model_name: str,
    output_dir: str,
) -> str | None:
    """Generate a parity plot (predicted vs actual).

    Parameters
    ----------
    y_true : np.ndarray
        Ground-truth values.
    y_pred : np.ndarray
        Predicted values.
    target : str
        Target name.
    model_name : str
        Model name.
    output_dir : str
        Output directory.

    Returns
    -------
    str or None
        Path to the written HTML file, or None if Plotly unavailable.
    """
    if not _PLOTLY_AVAILABLE:
        return None

    mask = np.isfinite(y_true) & np.isfinite(y_pred)
    yt = y_true[mask]
    yp = y_pred[mask]

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=yt,
            y=yp,
            mode='markers',
            name='Predictions',
            marker=dict(size=6, opacity=0.6),
        )
    )
    # Ideal y=x line.
    if yt.size:
        lo = float(min(yt.min(), yp.min()))
        hi = float(max(yt.max(), yp.max()))
        fig.add_trace(
            go.Scatter(
                x=[lo, hi],
                y=[lo, hi],
                mode='lines',
                name='Ideal (y=x)',
                line=dict(dash='dash', color='gray'),
            )
        )

    fig.update_layout(
        title=f'Parity Plot: {target} — {model_name}',
        xaxis_title=f'Actual {target}',
        yaxis_title=f'Predicted {target}',
    )

    path = os.path.join(
        output_dir, f'parity_{model_name}_{target}.html'
    )
    return _fig_to_html(fig, path)


def residual_plot(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    target: str,
    model_name: str,
    output_dir: str,
) -> str | None:
    """Generate a residual plot (residuals vs predicted).

    Parameters
    ----------
    y_true : np.ndarray
        Ground-truth values.
    y_pred : np.ndarray
        Predicted values.
    target : str
        Target name.
    model_name : str
        Model name.
    output_dir : str
        Output directory.

    Returns
    -------
    str or None
        Path to the written HTML file, or None if Plotly unavailable.
    """
    if not _PLOTLY_AVAILABLE:
        return None

    mask = np.isfinite(y_true) & np.isfinite(y_pred)
    yt = y_true[mask]
    yp = y_pred[mask]
    residuals = yt - yp

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=yp,
            y=residuals,
            mode='markers',
            name='Residuals',
            marker=dict(size=6, opacity=0.6),
        )
    )
    fig.add_hline(y=0, line_dash='dash', line_color='gray')

    fig.update_layout(
        title=f'Residual Plot: {target} — {model_name}',
        xaxis_title=f'Predicted {target}',
        yaxis_title='Residual (Actual − Predicted)',
    )

    path = os.path.join(
        output_dir, f'residual_{model_name}_{target}.html'
    )
    return _fig_to_html(fig, path)


def model_comparison_chart(
    test_metrics: dict[str, dict[str, dict[str, float]]],
    target: str,
    output_dir: str,
) -> str | None:
    """Generate a bar chart comparing models on test RMSE for a target.

    Parameters
    ----------
    test_metrics : dict
        ``metrics[model_name][target]`` -> metric dict.
    target : str
        Target name.
    output_dir : str
        Output directory.

    Returns
    -------
    str or None
        Path to the written HTML file, or None if Plotly unavailable.
    """
    if not _PLOTLY_AVAILABLE:
        return None

    names = []
    rmses = []
    for name, model_metrics in test_metrics.items():
        m = model_metrics.get(target, {})
        rmse = m.get('rmse', np.nan)
        if np.isfinite(rmse):
            names.append(name)
            rmses.append(rmse)

    if not names:
        return None

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=names,
            y=rmses,
            name='Test RMSE',
            marker_color='steelblue',
        )
    )

    fig.update_layout(
        title=f'Model Comparison: Test RMSE — {target}',
        xaxis_title='Model',
        yaxis_title='Test RMSE',
    )

    path = os.path.join(
        output_dir, f'comparison_{target}.html'
    )
    return _fig_to_html(fig, path)


def generate_all_diagnostic_plots(
    test_metrics: dict[str, dict[str, dict[str, float]]],
    test_predictions: dict[str, dict[str, tuple[np.ndarray, np.ndarray]]],
    output_dir: str,
) -> list[str]:
    """Generate all diagnostic plots.

    Parameters
    ----------
    test_metrics : dict
        ``metrics[model_name][target]`` -> metric dict.
    test_predictions : dict
        ``predictions[model_name][target]`` -> (y_true, y_pred) arrays.
    output_dir : str
        Output directory.

    Returns
    -------
    list of str
        Paths to generated HTML files.
    """
    _ensure_dir(output_dir)
    paths: list[str] = []

    for target in ALL_TARGETS:
        # Model comparison chart per target.
        p = model_comparison_chart(test_metrics, target, output_dir)
        if p:
            paths.append(p)

        # Parity + residual for each model that has predictions.
        for name, target_preds in test_predictions.items():
            if target not in target_preds:
                continue
            y_true, y_pred = target_preds[target]
            p = parity_plot(y_true, y_pred, target, name, output_dir)
            if p:
                paths.append(p)
            p = residual_plot(y_true, y_pred, target, name, output_dir)
            if p:
                paths.append(p)

    return paths
