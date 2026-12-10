"""Uncertainty calibration diagnostics.

Provides tools for validating and calibrating predictive uncertainties
from surrogate models.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.stats import norm


@dataclass
class CalibrationResult:
    """Results of uncertainty calibration diagnostics."""
    nominal_coverage: float
    empirical_coverage: float
    mean_interval_width: float
    calibration_curve: dict | None = None


class UncertaintyCalibrator:
    """Calibrates predictive uncertainties from surrogate models.

    Provides methods for evaluating and calibrating uncertainty estimates
    using validation data.
    """

    def __init__(self):
        pass

    def validate_coverage(
        self,
        y_true: np.ndarray,
        y_pred: np.ndarray,
        y_std: np.ndarray,
        confidence: float = 0.95,
    ) -> CalibrationResult:
        """Validate prediction interval coverage.

        Parameters
        ----------
        y_true : np.ndarray
            True values.
        y_pred : np.ndarray
            Predicted means.
        y_std : np.ndarray
            Predicted standard deviations.
        confidence : float
            Confidence level (default 0.95 for 95% coverage).

        Returns
        -------
        CalibrationResult
            Calibration diagnostics.
        """
        z = norm.ppf(1 - (1 - confidence) / 2)
        lower = y_pred - z * y_std
        upper = y_pred + z * y_std

        covered = (y_true >= lower) & (y_true <= upper)
        coverage = float(np.mean(covered))
        interval_width = 2 * z * y_std

        return CalibrationResult(
            nominal_coverage=confidence,
            empirical_coverage=float(coverage),
            mean_interval_width=float(np.mean(upper - lower)),
        )

    def multi_coverage(
        self,
        y_true: np.ndarray,
        y_pred: np.ndarray,
        y_std: np.ndarray,
        confidence_levels: list[float] = [0.50, 0.80, 0.90, 0.95],
    ) -> dict[float, CalibrationResult]:
        """Validate coverage at multiple confidence levels.

        Parameters
        ----------
        y_true : np.ndarray
            True values.
        y_pred : np.ndarray
            Predicted means.
        y_std : np.ndarray
            Predicted standard deviations.
        confidence_levels : list of float
            List of confidence levels to validate.

        Returns
        -------
        dict
            Mapping from confidence level to CalibrationResult.
        """
        results = {}
        for conf in confidence_levels:
            results[conf] = self.validate_coverage(y_true, y_pred, y_std, conf)
        return results


def validate_coverage(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_std: np.ndarray,
    confidence: float = 0.95,
) -> CalibrationResult:
    """Validate prediction interval coverage.

    Parameters
    ----------
    y_true : np.ndarray
        True values.
    y_pred : np.ndarray
        Predicted means.
    y_std : np.ndarray
        Predicted standard deviations.
    confidence : float
        Confidence level (default 0.95 for 95% coverage).

    Returns
    -------
    CalibrationResult
        Calibration diagnostics.
    """
    z = norm.ppf(1 - (1 - confidence) / 2)
    lower = y_pred - z * y_std
    upper = y_pred + z * y_std

    covered = (y_true >= lower) & (y_true <= upper)
    coverage = float(np.mean(covered))
    interval_width = 2 * z * y_std

    return CalibrationResult(
        nominal_coverage=confidence,
        empirical_coverage=float(coverage),
        mean_interval_width=float(np.mean(upper - lower)),
    )