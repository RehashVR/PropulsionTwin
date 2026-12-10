"""Candidate pool generation for active learning.

Generates candidate pools using space-filling designs (Latin Hypercube,
Sobol sequences) constrained to family-specific training bounds.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from propulsiontwin.ml.dataset import (
    FEATURE_BOUNDS,
    CONVERGENT_EPSILON,
    CONFIG_FAMILIES,
)
from propulsiontwin.ml.preprocessing import FeatureSchema


@dataclass
class CandidateConfig:
    """Configuration for candidate pool generation.

    Attributes
    ----------
    n_candidates : int
        Number of candidate points to generate.
        For Sobol sampling, this is rounded UP to the next power of 2
        to preserve balance properties. The actual number of candidates
        returned may exceed this value.
    seed : int
        Random seed for reproducibility.
    sampling_method : str
        Sampling method: 'lhs' (Latin Hypercube) or 'sobol'.
    feature_bounds : dict[str, tuple[float, float]]
        Feature bounds for the selected model family.
    fixed_features : dict[str, float]
        Fixed feature values (e.g., epsilon=1.0 for convergent nozzles).
    """
    n_candidates: int = 2000
    seed: int = 42
    sampling_method: str = 'lhs'
    feature_bounds: dict[str, tuple[float, float]] = field(default_factory=dict)
    fixed_features: dict[str, float] = field(default_factory=dict)


class CandidatePoolGenerator:
    """Generates candidate pools for active learning.

    Generates candidate pools using space-filling designs (Latin Hypercube,
    Sobol sequences) constrained to family-specific training bounds.
    """

    def __init__(self, config: CandidateConfig):
        self.config = config

    def generate(self) -> np.ndarray:
        """Generate a candidate pool for active learning.

        Returns
        -------
        np.ndarray
            Array of shape (n_candidates, n_features) with candidate features.
        """
        from scipy.stats.qmc import LatinHypercube, Sobol

        feature_names = list(self.config.feature_bounds.keys())
        fixed = set(self.config.fixed_features.keys())
        var_names = [name for name in self.config.feature_bounds if name not in self.config.fixed_features]
        n_var = len(var_names)

        if n_var == 0:
            result = np.zeros((1, len(self.config.feature_bounds)))
            for i, name in enumerate(self.config.feature_bounds.keys()):
                if name in self.config.fixed_features:
                    result[0, list(self.config.feature_bounds.keys()).index(name)] = self.config.fixed_features[name]
                else:
                    lo, hi = self.config.feature_bounds[name]
                    result[0, list(self.config.feature_bounds.keys()).index(name)] = (lo + hi) / 2
            return result

        if self.config.sampling_method == 'sobol':
            from scipy.stats.qmc import Sobol
            import math
            # Sobol' balance properties require n to be a power of 2.
            # Round n_candidates UP to the next power of 2 so the full
            # balanced sequence is generated and returned. The actual
            # number of candidates may exceed the requested count.
            n_sobol = 2 ** math.ceil(math.log2(self.config.n_candidates))
            sampler = Sobol(d=n_var, seed=self.config.seed, scramble=True)
            unit = sampler.random_base2(int(math.log2(n_sobol)))
            n_actual = n_sobol
        else:
            from scipy.stats.qmc import LatinHypercube
            sampler = LatinHypercube(d=n_var, seed=self.config.seed, optimization=None)
            unit = sampler.random(self.config.n_candidates)
            n_actual = self.config.n_candidates

        feature_names = list(self.config.feature_bounds.keys())
        physical = np.zeros((n_actual, len(self.config.feature_bounds)))

        var_idx_map = {name: i for i, name in enumerate(var_names)}

        for i, name in enumerate(var_names):
            lo, hi = self.config.feature_bounds[name]
            col_idx = list(self.config.feature_bounds.keys()).index(name)
            physical[:, col_idx] = lo + unit[:, var_idx_map[name]] * (hi - lo)

        for name, val in self.config.fixed_features.items():
            col_idx = list(self.config.feature_bounds.keys()).index(name)
            physical[:, col_idx] = val

        return physical


def build_family_feature_bounds(
    feature_schema: FeatureSchema,
    family: tuple[str, str, float | None],
) -> dict[str, tuple[float, float]]:
    """Build feature bounds for a specific configuration family.

    Parameters
    ----------
    feature_schema : FeatureSchema
        Feature schema with bounds.
    family : tuple
        Configuration family (property_model, nozzle_type, epsilon).

    Returns
    -------
    dict
        Feature bounds for the family.
    """
    bounds = {}
    property_model, nozzle_type, epsilon = family

    # FEATURE_BOUNDS is a list of (name, (lo, hi)) tuples
    for name, (lo, hi) in FEATURE_BOUNDS:
        if name == 'epsilon' and nozzle_type == 'convergent':
            bounds[name] = (CONVERGENT_EPSILON, CONVERGENT_EPSILON)
        else:
            bounds[name] = (float(lo), float(hi))

    return bounds
