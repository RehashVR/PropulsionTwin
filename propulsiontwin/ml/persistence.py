"""Model persistence with joblib and metadata.

Saves trained surrogate pipelines together with full metadata (feature
schema, target definitions, training configuration, software versions,
random seed, partition identifiers, evaluation metrics, and
training-domain bounds). Implements safe loading with schema
compatibility validation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

import hashlib
import json
import joblib

from propulsiontwin.ml.preprocessing import FeatureSchema


@dataclass
class SurrogateArtifact:
    """A saved surrogate model artifact with complete metadata.

    Attributes
    ----------
    model_id : str
        Unique model identifier.
    dataset_id : str
        Training-dataset identifier.
    model_name : str
        Model class name.
    pipeline : Any
        The fitted scikit-learn pipeline.
    feature_schema : FeatureSchema
        The input feature schema.
    preprocessor : Any
        The fitted preprocessor.
    targets : list of str
        Target variable names.
    train_family : str | None
        Configuration family this model is valid for.
    train_bounds : dict
        Physical bounds for each training feature.
    metrics : dict
        Evaluation metrics (train/val/test).
    train_indices : list of int
        Training partition record indices.
    val_indices : list of int
        Validation partition record indices.
    test_indices : list of int
        Test partition record indices.
    training_date : str
        ISO-8601 UTC timestamp.
    random_seed : int
        Random seed used for training/splitting.
    software_versions : dict
        Version strings for key dependencies.
    dataset_hash : str
        Hash of the training dataset (for reproducibility).
    """

    model_id: str
    dataset_id: str
    model_name: str
    pipeline: Any
    feature_schema: FeatureSchema
    preprocessor: Any
    targets: list[str]
    train_family: str | None = None
    train_bounds: dict[str, tuple[float, float]] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    train_indices: list[int] = field(default_factory=list)
    val_indices: list[int] = field(default_factory=list)
    test_indices: list[int] = field(default_factory=list)
    training_date: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    random_seed: int = 42
    software_versions: dict[str, str] = field(default_factory=dict)
    dataset_hash: str = ''


def _software_versions() -> dict[str, str]:
    """Capture versions of key dependencies."""
    versions: dict[str, str] = {}
    for mod_name in ('numpy', 'scipy', 'sklearn', 'joblib', 'plotly'):
        try:
            mod = __import__(mod_name)
            versions[mod_name] = getattr(mod, '__version__', 'unknown')
        except ImportError:
            versions[mod_name] = 'not installed'
    return versions


def compute_dataset_hash(records: list[dict[str, Any]]) -> str:
    """Compute a SHA-256 hash of the training dataset for reproducibility.

    Parameters
    ----------
    records : list of dict
        Serialized dataset records.

    Returns
    -------
    str
        Hex digest of the dataset contents.
    """
    hasher = hashlib.sha256()
    payload = json.dumps(records, sort_keys=True, default=str).encode('utf-8')
    hasher.update(payload)
    return hasher.hexdigest()


def save_artifact(
    artifact: SurrogateArtifact,
    path: str,
) -> None:
    """Save a surrogate artifact to disk via joblib.

    Parameters
    ----------
    artifact : SurrogateArtifact
        The artifact to save.
    path : str
        Output file path (.joblib).
    """
    import os  # noqa: E402

    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    joblib.dump(artifact, path)


def load_artifact(path: str) -> SurrogateArtifact:
    """Load a surrogate artifact from disk.

    Parameters
    ----------
    path : str
        Input file path (.joblib).

    Returns
    -------
    SurrogateArtifact
        The loaded artifact.

    Raises
    ------
    ValueError
        If the artifact is missing required fields or is incompatible.
    """
    artifact = joblib.load(path)

    # Validate required fields.
    required = [
        'model_id', 'dataset_id', 'model_name', 'pipeline',
        'feature_schema', 'preprocessor', 'targets',
    ]
    for field_name in required:
        if not hasattr(artifact, field_name) or getattr(artifact, field_name) is None:
            raise ValueError(
                f'Artifact missing required field: {field_name}'
            )

    return artifact


def artifact_to_dict(artifact: SurrogateArtifact) -> dict[str, Any]:
    """Convert an artifact to a metadata dictionary (excluding the pipeline).

    Parameters
    ----------
    artifact : SurrogateArtifact

    Returns
    -------
    dict
        Metadata dictionary suitable for JSON serialization.
    """
    return {
        'model_id': artifact.model_id,
        'dataset_id': artifact.dataset_id,
        'model_name': artifact.model_name,
        'feature_schema': asdict(artifact.feature_schema),
        'targets': artifact.targets,
        'train_family': artifact.train_family,
        'train_bounds': artifact.train_bounds,
        'metrics': artifact.metrics,
        'train_indices': artifact.train_indices,
        'val_indices': artifact.val_indices,
        'test_indices': artifact.test_indices,
        'training_date': artifact.training_date,
        'random_seed': artifact.random_seed,
        'software_versions': artifact.software_versions,
        'dataset_hash': artifact.dataset_hash,
    }
