"""Preprocessing: feature scaling, train/validation/test partitioning.

All preprocessing is leakage-safe: scalers are fit only on the training
partition and applied to validation and test partitions. Categorical
features are one-hot encoded; continuous features are standard-scaled.
Pipelines are used to prevent preprocessing data leakage.

Pandas DataFrames are used throughout so that the scikit-learn
``ColumnTransformer`` can address columns by name.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from propulsiontwin.ml.dataset import (
    SurrogateDataset,
    ValidityCategory,
    family_key,
)


# Categorical features: one-hot encoded (no ordering).
CATEGORICAL_FEATURES = [
    'property_model',
    'nozzle_type',
]

# Continuous features: standard scaled.
CONTINUOUS_FEATURES = [
    'altitude_m',
    'flight_mach',
    'pr_compressor',
    't3_target',
    'eta_c',
    'eta_t',
    'eta_comb',
    'epsilon',
]

# All model input features in a fixed order.
MODEL_FEATURES = CONTINUOUS_FEATURES + CATEGORICAL_FEATURES

# Primary regression targets.
PRIMARY_TARGETS = [
    'net_thrust_N',
    'TSFC_kg_per_N_s',
    'fuel_air_ratio',
    'specific_net_thrust_N_per_kgs',
]

# Secondary regression targets.
SECONDARY_TARGETS = [
    'nozzle_exit_velocity_ms',
    'compressor_work_W',
    'turbine_work_W',
    'nozzle_exit_pressure_Pa',
    'nozzle_exit_temperature_K',
    'thermal_efficiency',
    'propulsive_efficiency',
    'overall_efficiency',
]

ALL_TARGETS = PRIMARY_TARGETS + SECONDARY_TARGETS

# Default train/validation/test split.
TRAIN_FRAC = 0.70
VAL_FRAC = 0.15
TEST_FRAC = 0.15


@dataclass
class FeatureSchema:
    """Versioned input feature schema.

    Attributes
    ----------
    version : str
        Schema version identifier.
    continuous_features : list of str
        Continuous feature names.
    categorical_features : list of str
        Categorical feature names.
    all_features : list of str
        All model input features in fixed order.
    targets : list of str
        Target variable names.
    feature_bounds : dict
        Physical bounds for each continuous feature (for domain checks).
    """

    version: str = '1.0'
    continuous_features: list[str] = field(
        default_factory=lambda: list(CONTINUOUS_FEATURES)
    )
    categorical_features: list[str] = field(
        default_factory=lambda: list(CATEGORICAL_FEATURES)
    )
    all_features: list[str] = field(default_factory=lambda: list(MODEL_FEATURES))
    targets: list[str] = field(default_factory=lambda: list(ALL_TARGETS))
    feature_bounds: dict[str, tuple[float, float]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            'version': self.version,
            'continuous_features': self.continuous_features,
            'categorical_features': self.categorical_features,
            'all_features': self.all_features,
            'targets': self.targets,
            'feature_bounds': self.feature_bounds,
        }


@dataclass
class PreprocessedData:
    """Preprocessed training/validation/test data.

    Attributes
    ----------
    X_train, X_val, X_test : pd.DataFrame
        Preprocessed feature matrices (numpy arrays after transform).
    y_train, y_val, y_test : dict of str -> np.ndarray
        Target matrices keyed by target name.
    feature_schema : FeatureSchema
        The feature schema used.
    preprocessor : ColumnTransformer
        The fitted preprocessor.
    partition_ids : dict of str -> list of int
        Original dataset indices in each partition.
    train_family_counts : dict
        Count of records per configuration family in the training set.
    """

    X_train: np.ndarray
    X_val: np.ndarray
    X_test: np.ndarray
    y_train: dict[str, np.ndarray]
    y_val: dict[str, np.ndarray]
    y_test: dict[str, np.ndarray]
    feature_schema: FeatureSchema
    preprocessor: ColumnTransformer
    partition_ids: dict[str, list[int]]
    train_family_counts: dict[str, int]


def _feature_dataframe(records, feature_names: list[str]) -> pd.DataFrame:
    """Build a feature DataFrame from simulation records.

    Categorical features are taken from the configuration family;
    continuous features from the design-point features. The DataFrame
    uses the model feature names as columns so that the
    ``ColumnTransformer`` can address them by name.
    """
    rows: list[list[Any]] = []
    for r in records:
        fm = r.family  # (property_model, nozzle_type, epsilon)
        row = [
            r.design_point.features['altitude_m'],
            r.design_point.features['flight_mach'],
            r.design_point.features['pr_compressor'],
            r.design_point.features['t3_target'],
            r.design_point.features['eta_c'],
            r.design_point.features['eta_t'],
            r.design_point.features['eta_comb'],
            r.design_point.features['epsilon'],
            fm[0],  # property_model (categorical)
            fm[1],  # nozzle_type (categorical)
        ]
        rows.append(row)
    return pd.DataFrame(rows, columns=feature_names)


def _target_vector(records, target: str) -> np.ndarray:
    """Build a target vector from simulation records.

    Records where the target is missing or invalid are assigned NaN.
    """
    vals: list[float] = []
    for r in records:
        v = r.outputs.get(target)
        if v is None or not np.isfinite(v):
            vals.append(np.nan)
        else:
            vals.append(float(v))
    return np.array(vals, dtype=float)


def build_preprocessor(
    schema: FeatureSchema,
) -> ColumnTransformer:
    """Build a leakage-safe preprocessing pipeline.

    Continuous features are standard-scaled; categorical features are
    one-hot encoded (handle_unknown='ignore' so unseen categories at
    prediction time do not crash).

    Parameters
    ----------
    schema : FeatureSchema
        The feature schema.

    Returns
    -------
    ColumnTransformer
        The (unfitted) preprocessor.
    """
    preprocessor = ColumnTransformer(
        transformers=[
            (
                'num',
                StandardScaler(),
                schema.continuous_features,
            ),
            (
                'cat',
                OneHotEncoder(
                    handle_unknown='ignore',
                    sparse_output=False,
                ),
                schema.categorical_features,
            ),
        ],
        remainder='drop',
        verbose_feature_names_out=False,
    )
    return preprocessor


def split_dataset(
    dataset: SurrogateDataset,
    train_frac: float = TRAIN_FRAC,
    val_frac: float = VAL_FRAC,
    test_frac: float = TEST_FRAC,
    seed: int = 42,
) -> dict[str, list[int]]:
    """Partition records into train/validation/test sets.

    Partitioning is done at the level of unique design points (the
    sampled operating points) so that the same design point simulated
    under different configuration families stays in the same partition,
    preventing information leakage between partitions.

    Parameters
    ----------
    dataset : SurrogateDataset
        The full dataset.
    train_frac, val_frac, test_frac : float
        Fractions for each partition (must sum to 1.0).
    seed : int
        Random seed for the split.

    Returns
    -------
    dict of str -> list of int
        Partition name -> list of record indices.
    """
    total = train_frac + val_frac + test_frac
    if not abs(total - 1.0) < 1e-9:
        raise ValueError(
            f'Split fractions must sum to 1.0, got {total}'
        )

    rng = np.random.default_rng(seed)

    design_point_to_indices: dict[tuple, list[int]] = {}
    for idx, r in enumerate(dataset.records):
        dp_key = (
            r.design_point.features['altitude_m'],
            r.design_point.features['flight_mach'],
            r.design_point.features['pr_compressor'],
            r.design_point.features['t3_target'],
            r.design_point.features['eta_c'],
            r.design_point.features['eta_t'],
            r.design_point.features['eta_comb'],
            r.design_point.features['epsilon'],
        )
        design_point_to_indices.setdefault(dp_key, []).append(idx)

    design_point_keys = list(design_point_to_indices.keys())
    rng.shuffle(design_point_keys)

    n_dp = len(design_point_keys)
    n_train = int(round(train_frac * n_dp))
    n_val = int(round(val_frac * n_dp))
    n_test = n_dp - n_train - n_val

    train_dp = design_point_keys[:n_train]
    val_dp = design_point_keys[n_train : n_train + n_val]
    test_dp = design_point_keys[n_train + n_val :]

    partition: dict[str, list[int]] = {'train': [], 'val': [], 'test': []}
    for key in train_dp:
        partition['train'].extend(design_point_to_indices[key])
    for key in val_dp:
        partition['val'].extend(design_point_to_indices[key])
    for key in test_dp:
        partition['test'].extend(design_point_to_indices[key])

    return partition


def preprocess(
    dataset: SurrogateDataset,
    seed: int = 42,
) -> PreprocessedData:
    """Preprocess the dataset into train/validation/test partitions.

    Only records with ``validity == 'supported'`` are eligible for
    training. Invalid/idealized/failed records are excluded from all
    partitions but remain available in the original dataset.

    Parameters
    ----------
    dataset : SurrogateDataset
        The full dataset.
    seed : int
        Random seed for the split.

    Returns
    -------
    PreprocessedData
        Preprocessed partitions, fitted preprocessor, and schema.
    """
    schema = FeatureSchema()
    schema.feature_bounds = dict(dataset.config.get('feature_bounds', {}))

    # Production surrogate models train ONLY on physically-supported
    # records. Invalid/idealized/failed records remain available in the
    # original dataset but are excluded from every ML partition.
    supported_indices = [
        i
        for i, r in enumerate(dataset.records)
        if r.validity == ValidityCategory.SUPPORTED
    ]

    if not supported_indices:
        raise ValueError(
            'No supported training records available for preprocessing.'
        )

    # Partition supported records into train/validation/test, keeping
    # the same design point (operating point) in a single partition to
    # prevent information leakage across configuration families.
    rng = np.random.default_rng(seed)
    design_point_to_indices: dict[tuple, list[int]] = {}
    for idx in supported_indices:
        r = dataset.records[idx]
        dp_key = (
            r.design_point.features['altitude_m'],
            r.design_point.features['flight_mach'],
            r.design_point.features['pr_compressor'],
            r.design_point.features['t3_target'],
            r.design_point.features['eta_c'],
            r.design_point.features['eta_t'],
            r.design_point.features['eta_comb'],
            r.design_point.features['epsilon'],
        )
        design_point_to_indices.setdefault(dp_key, []).append(idx)

    design_point_keys = list(design_point_to_indices.keys())
    rng.shuffle(design_point_keys)

    n_dp = len(design_point_keys)
    n_train = int(round(TRAIN_FRAC * n_dp))
    n_val = int(round(VAL_FRAC * n_dp))
    n_test = n_dp - n_train - n_val

    train_dp = design_point_keys[:n_train]
    val_dp = design_point_keys[n_train : n_train + n_val]
    test_dp = design_point_keys[n_train + n_val :]

    partition: dict[str, list[int]] = {'train': [], 'val': [], 'test': []}
    for key in train_dp:
        partition['train'].extend(design_point_to_indices[key])
    for key in val_dp:
        partition['val'].extend(design_point_to_indices[key])
    for key in test_dp:
        partition['test'].extend(design_point_to_indices[key])

    # Build feature matrix and target vectors for SUPPORTED records only.
    supported_records = [dataset.records[i] for i in supported_indices]
    supported_pos = {orig_i: pos for pos, orig_i in enumerate(supported_indices)}
    X_all = _feature_dataframe(supported_records, MODEL_FEATURES)

    # Fit preprocessor on training-supported records only.
    train_positions = [supported_pos[i] for i in partition['train']]
    X_train_supported = X_all.iloc[train_positions]

    preprocessor = build_preprocessor(schema)
    preprocessor.fit(X_train_supported)

    # Transform all partitions.
    X_train = preprocessor.transform(X_all.iloc[train_positions])
    X_val = preprocessor.transform(
        X_all.iloc[[supported_pos[i] for i in partition['val']]]
    )
    X_test = preprocessor.transform(
        X_all.iloc[[supported_pos[i] for i in partition['test']]]
    )

    # Build target vectors per target, restricted to each partition.
    y_train: dict[str, np.ndarray] = {}
    y_val: dict[str, np.ndarray] = {}
    y_test: dict[str, np.ndarray] = {}

    for target in ALL_TARGETS:
        y_all = _target_vector(supported_records, target)
        y_train[target] = y_all[train_positions]
        y_val[target] = y_all[
            [supported_pos[i] for i in partition['val']]
        ]
        y_test[target] = y_all[
            [supported_pos[i] for i in partition['test']]
        ]

    # Count training records per configuration family (supported only).
    family_counts: dict[str, int] = {}
    for i in partition['train']:
        key = family_key(dataset.records[i].family)
        family_counts[str(key)] = family_counts.get(str(key), 0) + 1

    return PreprocessedData(
        X_train=X_train,
        X_val=X_val,
        X_test=X_test,
        y_train=y_train,
        y_val=y_val,
        y_test=y_test,
        feature_schema=schema,
        preprocessor=preprocessor,
        partition_ids=partition,
        train_family_counts=family_counts,
    )


def feature_matrix_for_prediction(
    features: dict[str, float],
    family: tuple,
    schema: FeatureSchema,
    preprocessor: ColumnTransformer,
) -> np.ndarray:
    """Build a single preprocessed feature row for prediction.

    Parameters
    ----------
    features : dict
        Design-point feature values.
    family : tuple
        Configuration family ``(property_model, nozzle_type, epsilon)``.
    schema : FeatureSchema
        The feature schema.
    preprocessor : ColumnTransformer
        The fitted preprocessor.

    Returns
    -------
    np.ndarray
        Preprocessed feature row of shape ``(1, n_features)``.
    """
    row = pd.DataFrame(
        [
            [
                features['altitude_m'],
                features['flight_mach'],
                features['pr_compressor'],
                features['t3_target'],
                features['eta_c'],
                features['eta_t'],
                features['eta_comb'],
                features['epsilon'],
                family[0],  # property_model
                family[1],  # nozzle_type
            ]
        ],
        columns=MODEL_FEATURES,
    )
    return preprocessor.transform(row)
