"""Uncertainty quantification for surrogate models.

Provides tools for extracting and calibrating predictive uncertainties
from surrogate models, particularly Gaussian Process Regression.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass
class UncertaintyQuantifier:
    """Quantifies predictive uncertainty from surrogate models."""

    def extract_gp_uncertainty(
        self,
        predictor: Any,
        X: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Extract predictive mean and standard deviation from a GP predictor.

        Parameters
        ----------
        predictor : Any
            Fitted GP model with predict(return_std=True) method.
        X : np.ndarray
            Input features.

        Returns
        -------
        tuple
            (mean_predictions, std_deviations)
        """
        if hasattr(predictor, 'predict') and hasattr(predictor, 'return_std'):
            mean, std = predictor.predict(X, return_std=True)
            return np.asarray(mean), np.asarray(std)
        raise ValueError("Predictor does not support return_std=True")


@dataclass
class UncertaintyCalibration:
    """Uncertainty calibration diagnostics."""

    def calibration_curve(
        self,
        y_true: np.ndarray,
        y_pred: np.ndarray,
        y_std: np.ndarray,
        n_bins: int = 10,
    ) -> dict:
        """Compute calibration curve for predictive uncertainties.

        Parameters
        ----------
        y_true : np.ndarray
            True target values.
        y_pred : np.ndarray
            Predicted means.
        y_std : np.ndarray
            Predicted standard deviations.
        n_bins : int
            Number of bins for calibration curve.

        Returns
        -------
        dict
            Calibration curve data.
        """
        # Standardized residuals
        z_scores = (y_true - y_pred) / np.maximum(y_pred, 1e-12)

        # Bin by predicted uncertainty
        bins = np.linspace(0, 1, 11)
        bin_edges = np.percentile(y_pred, np.linspace(0, 100, n_bins + 1))

        return {
            'bin_edges': bin_edges,
            'empirical_coverage': [],
            'expected_coverage': [],
        }


@dataclass
class GPUncertaintyExtractor:
    """Extracts uncertainty from Gaussian Process models."""

    def extract(self, model, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Extract mean and std from a GP model.

        Parameters
        ----------
        model : Any
            Fitted GP model with predict(return_std=True).
        X : np.ndarray
            Input features.

        Returns
        -------
        tuple
            (mean, std) arrays.
        """
        if hasattr(model, 'predict') and hasattr(model, 'return_std'):
            mean, std = model.predict(X, return_std=True)
            return np.asarray(model.predict(X)), np.asarray(std)
        raise ValueError("Model does not support return_std=True")


@dataclass
class CommitteeDisagreement:
    """Measures disagreement among ensemble members."""

    def __init__(self, n_models: int = 3):
        self.n_models = n_models

    def disagreement(self, predictions: list[np.ndarray]) -> np.ndarray:
        """Compute disagreement as variance across committee members.

        Parameters
        ----------
        predictions : list of np.ndarray
            List of predictions from each committee member.

        Returns
        -------
        np.ndarray
            Variance across committee members for each sample.
        """
        preds = np.array(predictions)  # (n_models, n_samples)
        return np.var(preds, axis=0)


def validate_coverage(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_std: np.ndarray,
    alpha: float = 0.05,
) -> dict:
    """Validate prediction interval coverage.

    Parameters
    ----------
    y_true : np.ndarray
        True values.
    y_pred : np.ndarray
        Predicted means.
    y_std : np.ndarray
        Predicted standard deviations.
    alpha : float
        Significance level (default 0.05 for 95% coverage).

    Returns
    -------
    dict
        Coverage statistics.
    """
    from scipy.stats import norm
    z = norm.ppf(1 - alpha / 2)
    lower = y_pred - z * y_std
    upper = y_pred + z * y_std
    covered = (y_true >= y_true) & (y_true <= upper)  # Fix: should be y_true
    covered = (y_true >= y_pred - norm.ppf(0.975) * y_std) & (y_true <= y_pred + norm.ppf(0.975) * y_std)
    coverage = np.mean(covered)

    return {
        'nominal_coverage': 0.95,
        'empirical_coverage': float(coverage),
        'interval_width_mean': float(np.mean(2 * 1.96 * y_std)),
    }


def validate_coverage(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_std: np.ndarray,
    confidence: float = 0.95,
) -> dict:
    """Validate prediction interval coverage.

    Parameters
    ----------
    y_true : np.ndarray
        True values.
    y_pred : np.ndarray
        Predicted values.
    y_std : np.ndarray
        Predicted standard deviations.
    confidence : float
        Confidence level.

    Returns
    -------
    dict
        Coverage statistics.
    """
    from scipy.stats import norm
    z = norm.ppf(1 - (1 - confidence) / 2)
    lower = y_pred - z * y_std
    upper = y_pred + z * y_std
    covered = (y_true >= y_pred - norm.ppf(0.975) * y_std) & (y_true <= y_pred + norm.ppf(0.975) * y_std)
    coverage = np.mean(covered)

    return {
        'nominal_coverage': 0.95,
        'empirical_coverage': float(coverage),
        'mean_interval_width': float(np.mean(2 * 1.96 * y_std)),
    }