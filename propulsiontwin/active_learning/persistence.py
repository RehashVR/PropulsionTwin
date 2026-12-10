"""Persistence for active learning campaigns.

Handles versioned dataset storage, model artifacts, and metadata.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any
from pathlib import Path
import json
import hashlib
from datetime import datetime
import numpy as np


@dataclass
class ActiveLearningConfig:
    """Configuration for an active learning campaign."""
    family: tuple[str, str, float | None]
    strategy: str
    max_iterations: int
    batch_size: int
    n_candidates: int
    seed: int
    sampling_method: str
    oracle_config: dict
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class CandidateRecord:
    """Record of a candidate evaluation."""
    iteration: int
    candidate_id: str
    features: dict[str, float]
    acquisition_score: float
    oracle_status: str
    outputs: dict[str, float] | None = None
    physical_applicability: str | None = None
    warnings: list[str] = field(default_factory=list)
    training_eligible: bool = False


@dataclass
class IterationMetrics:
    """Metrics for a single iteration."""
    iteration: int
    strategy: str
    n_candidates_generated: int
    batch_size: int
    n_oracle_calls: int
    n_successful: int
    n_eligible: int
    validation_metrics: dict[str, dict[str, float]] = field(default_factory=dict)


class ActiveLearningPersistence:
    """Manages persistence for active learning campaigns."""

    def __init__(self, base_dir: Path):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def save_config(self, config: ActiveLearningConfig, campaign_id: str) -> Path:
        """Save campaign configuration."""
        path = self.base_dir / f"{campaign_id}_config.json"
        with open(path, 'w') as f:
            json.dump(asdict(config), f, indent=2, default=str)
        return path

    def save_candidates(self, candidates: np.ndarray, campaign_id: str) -> Path:
        """Save candidate pool."""
        path = self.base_dir / f"{campaign_id}_candidates.npy"
        np.save(path, candidates)
        return path

    def save_acquisition_history(
        self,
        records: list[CandidateRecord],
        campaign_id: str
    ) -> Path:
        """Save acquisition history."""
        path = self.base_dir / f"{campaign_id}_acquisition_history.json"
        with open(path, 'w') as f:
            json.dump([asdict(r) for r in records], f, indent=2, default=str)
        return path

    def save_iteration_metrics(
        self,
        metrics: list[IterationMetrics],
        campaign_id: str
    ) -> Path:
        """Save iteration metrics."""
        path = self.base_dir / f"{campaign_id}_iteration_metrics.json"
        with open(path, 'w') as f:
            json.dump([asdict(m) for m in metrics], f, indent=2, default=str)
        return path

    def save_learning_curves(
        self,
        curves: dict[str, Any],
        campaign_id: str
    ) -> Path:
        """Save learning curves."""
        path = self.base_dir / f"{campaign_id}_learning_curves.json"
        with open(path, 'w') as f:
            json.dump(curves, f, indent=2, default=str)
        return path

    def save_calibration(
        self,
        calibration: dict[str, Any],
        campaign_id: str
    ) -> Path:
        """Save uncertainty calibration results."""
        path = self.base_dir / f"{campaign_id}_calibration.json"
        with open(path, 'w') as f:
            json.dump(calibration, f, indent=2, default=str)
        return path

    def save_dataset(
        self,
        X: np.ndarray,
        y: dict[str, np.ndarray],
        metadata: dict[str, Any],
        campaign_id: str
    ) -> Path:
        """Save expanded active learning dataset."""
        # Save as both numpy and JSON for flexibility
        np_path = self.base_dir / f"{campaign_id}_dataset_X.npy"
        np.save(np_path, X)

        y_path = self.base_dir / f"{campaign_id}_dataset_y.json"
        with open(y_path, 'w') as f:
            json.dump({k: v.tolist() for k, v in y.items()}, f, indent=2)

        meta_path = self.base_dir / f"{campaign_id}_dataset_metadata.json"
        with open(meta_path, 'w') as f:
            json.dump(metadata, f, indent=2, default=str)

        return meta_path

    def save_summary(self, summary: dict[str, Any], campaign_id: str) -> Path:
        """Save campaign summary."""
        path = self.base_dir / f"{campaign_id}_summary.json"
        with open(path, 'w') as f:
            json.dump(summary, f, indent=2, default=str)
        return path

    def compute_hash(self, data: Any) -> str:
        """Compute SHA256 hash of data for provenance."""
        if isinstance(data, np.ndarray):
            data = data.tobytes()
        elif isinstance(data, dict):
            data = json.dumps(data, sort_keys=True, default=str).encode()
        elif isinstance(data, str):
            data = data.encode()
        return hashlib.sha256(data).hexdigest()[:16]


def create_campaign_id(config: ActiveLearningConfig) -> str:
    """Generate a unique campaign ID from configuration."""
    import hashlib
    config_str = json.dumps(asdict(config), sort_keys=True, default=str)
    return hashlib.sha256(config_str.encode()).hexdigest()[:12]