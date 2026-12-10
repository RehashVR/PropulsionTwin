"""Acquisition strategies for active learning.

Implements various acquisition functions for selecting candidate points
to evaluate with the simulation oracle.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass
class AcquisitionConfig:
    """Configuration for acquisition strategies."""
    n_candidates: int = 2000
    batch_size: int = 5
    random_seed: int = 42


class AcquisitionStrategy(ABC):
    """Base class for acquisition strategies."""

    @abstractmethod
    def acquire(
        self,
        candidates: np.ndarray,
        predictor: Any,
        batch_size: int,
    ) -> np.ndarray:
        """Select a batch of candidates for evaluation."""
        pass


class MaxPredictiveUncertainty:
    """Maximum predictive uncertainty acquisition (GP variance)."""

    def __init__(self, config: AcquisitionConfig | None = None):
        self.config = config or AcquisitionConfig()

    def acquire(
        self,
        candidates: np.ndarray,
        predictor: Any,
        batch_size: int,
    ) -> np.ndarray:
        """Select candidates with maximum predictive uncertainty."""
        batch_size = batch_size or self.config.batch_size
        if hasattr(predictor, 'predict') and hasattr(predictor, 'return_std'):
            try:
                _, stds = predictor.predict(candidates, return_std=True)
                stds = np.array(stds).ravel()
                k = min(batch_size, len(stds))
                indices = np.argsort(stds)[-k:]
                return candidates[indices]
            except Exception:
                pass

        n = candidates.shape[0]
        indices = np.random.choice(n, size=min(batch_size, n), replace=False)
        return candidates[indices]


class QueryByCommittee:
    """Query-by-committee acquisition strategy."""

    def __init__(self, config: AcquisitionConfig | None = None):
        self.config = config or AcquisitionConfig()

    def acquire(
        self,
        candidates: np.ndarray,
        committee: list,
        batch_size: int,
    ) -> np.ndarray:
        """Select candidates where committee disagrees most."""
        batch_size = batch_size or self.config.batch_size
        if not committee:
            n = candidates.shape[0]
            idx = np.random.choice(n, size=min(batch_size, n), replace=False)
            return candidates[idx]

        preds = []
        for model in committee:
            try:
                pred = model.predict(candidates)
                preds.append(np.asarray(pred).ravel())
            except Exception:
                preds.append(np.zeros(candidates.shape[0]))

        preds = np.array(preds)
        disagreement = np.var(preds, axis=0)
        k = min(batch_size, len(disagreement))
        indices = np.argsort(disagreement)[-k:]
        return candidates[indices]


class DiversityAwareUncertainty:
    """Diversity-aware uncertainty acquisition."""

    def __init__(self, config: AcquisitionConfig | None = None):
        self.config = config or AcquisitionConfig()

    def acquire(
        self,
        candidates: np.ndarray,
        predictor: Any,
        batch_size: int,
    ) -> np.ndarray:
        """Select diverse, uncertain candidates using greedy batch selection."""
        batch_size = batch_size or self.config.batch_size

        try:
            _, stds = predictor.predict(candidates, return_std=True)
            uncertainties = np.array(stds).ravel()
        except Exception:
            n = len(candidates)
            idx = np.random.choice(len(candidates), size=min(batch_size, len(candidates)), replace=False)
            return candidates[idx]

        selected = []
        remaining = list(range(len(candidates)))

        for _ in range(min(batch_size, len(candidates))):
            if not remaining:
                break

            scores = []
            for idx in remaining:
                if selected:
                    dists = np.linalg.norm(
                        np.array([candidates[i] for i in selected]) - candidates[idx], axis=1
                    )
                    diversity = float(np.min(dists))
                else:
                    diversity = 1.0

                unc = float(uncertainties[idx])
                scores.append(unc * (1.0 + diversity))

            best_idx = remaining[int(np.argmax(scores))]
            selected.append(best_idx)
            remaining.remove(best_idx)

        return np.array([candidates[i] for i in selected])


class RandomBaseline:
    """Random baseline acquisition strategy."""

    def __init__(self, config: AcquisitionConfig | None = None):
        self.config = config or AcquisitionConfig()

    def acquire(
        self,
        candidates: np.ndarray,
        predictor: Any = None,
        batch_size: int = None,
    ) -> np.ndarray:
        """Randomly select candidates.

        A fresh RNG is created from the configured seed on every call so
        that repeated calls with the same configuration are reproducible.
        """
        batch_size = batch_size or getattr(self.config, 'batch_size', 5)
        rng = np.random.default_rng(self.config.random_seed)
        n = candidates.shape[0]
        idx = rng.choice(n, size=min(batch_size, n), replace=False)
        return candidates[idx]
