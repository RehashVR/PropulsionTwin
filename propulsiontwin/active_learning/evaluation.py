"""Evaluation metrics and comparison for active learning.

Provides learning curves, strategy comparison, and evaluation metrics
for active learning campaigns.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from propulsiontwin.ml.training import _regression_metrics


@dataclass
class EvaluationConfig:
    """Configuration for active learning evaluation."""
    targets: list[str] = field(default_factory=lambda: [
        'net_thrust_N',
        'TSFC_kg_per_N_s',
        'specific_net_thrust_N_per_kgs',
        'eta_prop',
        'eta_o',
        'eta_th',
        'station_3_T',
        'station_4_T',
        'station_3_P',
        'station_4_P',
        'M_exit',
        'T_exit',
        'P_exit',
        'V_exit',
    ])
    primary_targets: list[str] = field(default_factory=lambda: [
        'net_thrust_N',
        'TSFC_kg_per_N_s',
        'specific_net_thrust_N_per_kgs',
        'eta_prop',
    ])
    confidence_levels: list[float] = field(default_factory=lambda: [0.50, 0.80, 0.90, 0.95])
    test_size: float = 0.2
    random_seed: int = 42


@dataclass
class LearningCurve:
    """Learning curve data for a strategy."""
    strategy_name: str
    iterations: list[int]
    oracle_calls: list[int]
    metrics: dict[str, list[float]]  # target -> list of metric values
    uncertainty_metrics: dict[str, list[float]] | None = None


@dataclass
class StrategyComparison:
    """Comparison results across strategies."""
    learning_curves: dict[str, LearningCurve]
    final_metrics: dict[str, dict[str, float]]  # strategy -> {target -> metric}
    calibration_results: dict[str, dict] | None = None


class ActiveLearningEvaluator:
    """Evaluates active learning campaigns and compares strategies."""

    def __init__(self, config: EvaluationConfig | None = None):
        self.config = config or EvaluationConfig()

    def compute_learning_curve(
        self,
        iteration_results: list,
        predictor: Any,
        X_test: np.ndarray,
        y_test: dict[str, np.ndarray],
    ) -> LearningCurve:
        """Compute learning curve from iteration results."""
        if not iteration_results:
            return LearningCurve(
                strategy_name='',
                iterations=[],
                oracle_calls=[],
                metrics={},
            )

        strategy_name = iteration_results[0].strategy_name
        iterations = [r.iteration for r in iteration_results]
        oracle_calls = []
        cumulative = 0
        for r in iteration_results:
            cumulative += len(r.oracle_results)
            oracle_calls.append(cumulative)

        metrics = {t: [] for t in self.config.primary_targets}
        for r in iteration_results:
            if r.evaluation_metrics:
                for t in self.config.primary_targets:
                    metrics[t].append(r.evaluation_metrics.get(t, float('nan')))
            else:
                for t in self.config.primary_targets:
                    metrics[t].append(float('nan'))

        return LearningCurve(
            strategy_name=strategy_name,
            iterations=iterations,
            oracle_calls=oracle_calls,
            metrics=metrics,
        )

    def compare_strategies(
        self,
        strategy_results: dict[str, list],
        predictors: dict[str, Any],
        X_test: np.ndarray,
        y_test: dict[str, np.ndarray],
    ) -> StrategyComparison:
        """Compare multiple strategies."""
        learning_curves = {}
        final_metrics = {}

        for name, results in strategy_results.items():
            curve = self.compute_learning_curve(results, predictors.get(name), X_test, y_test)
            learning_curves[name] = curve
            if curve.metrics:
                final_metrics[name] = {t: (curve.metrics[t][-1] if curve.metrics[t] else float('nan'))
                                       for t in self.config.primary_targets}
            else:
                final_metrics[name] = {}

        return StrategyComparison(
            learning_curves=learning_curves,
            final_metrics=final_metrics,
        )

    def evaluate_predictor(
        self,
        predictor: Any,
        X_test: np.ndarray,
        y_test: dict[str, np.ndarray],
    ) -> dict[str, dict[str, float]]:
        """Evaluate a predictor on test data."""
        results = {}
        for target in self.config.primary_targets:
            try:
                if hasattr(predictor, 'predict'):
                    y_pred = predictor.predict(X_test)
                    y_true = y_test[target]
                    results[target] = _regression_metrics(y_true, y_pred)
            except Exception as e:
                results[target] = {'mae': float('nan'), 'rmse': float('nan'),
                                  'r2': float('nan'), 'nrmse': float('nan'),
                                  'max_abs_error': float('nan'), 'n_valid': 0}
        return results