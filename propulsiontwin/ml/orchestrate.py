"""End-to-end orchestration for the surrogate-modelling pipeline.

Ties together dataset generation, preprocessing, training, evaluation,
persistence, and diagnostic plotting into reproducible commands.
"""

from __future__ import annotations

import os
from typing import Any

import numpy as np

from propulsiontwin.ml.dataset import (
    N_DESIGN_POINTS,
    RANDOM_SEED,
    SurrogateDataset,
    ValidityCategory,
    build_dataset,
    save_dataset,
)
from propulsiontwin.ml.evaluation import (
    best_model_per_target,
    evaluate_on_test,
    generate_all_diagnostic_plots,
)
from propulsiontwin.ml.models import all_model_names, default_schema
from propulsiontwin.ml.persistence import (
    SurrogateArtifact,
    artifact_to_dict,
    compute_dataset_hash,
    load_artifact,
    save_artifact,
)
from propulsiontwin.ml.preprocessing import (
    ALL_TARGETS,
    CONTINUOUS_FEATURES,
    PreprocessedData,
    preprocess,
)
from propulsiontwin.ml.training import (
    ModelResult,
    model_summary_table,
    select_best_models,
    train_all_models,
)


def run_dataset_generation(
    n_points: int = N_DESIGN_POINTS,
    seed: int = RANDOM_SEED,
    output_path: str | None = None,
) -> SurrogateDataset:
    """Generate and optionally save the DOE dataset.

    Parameters
    ----------
    n_points : int
        Design points per configuration family.
    seed : int
        Random seed.
    output_path : str | None
        If set, save the dataset JSON to this path.

    Returns
    -------
    SurrogateDataset
        The generated dataset.
    """
    dataset = build_dataset(n_points=n_points, seed=seed)
    if output_path:
        save_dataset(dataset, output_path)
    return dataset


def run_preprocessing(
    dataset: SurrogateDataset,
    seed: int = RANDOM_SEED,
) -> PreprocessedData:
    """Preprocess the dataset into train/validation/test partitions.

    Parameters
    ----------
    dataset : SurrogateDataset
        The full dataset.
    seed : int
        Random seed.

    Returns
    -------
    PreprocessedData
        Preprocessed partitions.
    """
    return preprocess(dataset, seed=seed)


def run_training(
    data: PreprocessedData,
    models: list[str] | None = None,
    targets: list[str] | None = None,
    train_family: str | None = None,
) -> dict[str, dict[str, ModelResult]]:
    """Train all candidate models on all targets.

    Parameters
    ----------
    data : PreprocessedData
        Preprocessed partitions.
    models : list of str | None
        Model names. Defaults to all.
    targets : list of str | None
        Targets. Defaults to all.
    train_family : str | None
        Configuration family for family-specific models.

    Returns
    -------
    dict
        ``results[model_name][target]`` -> :class:`ModelResult`.
    """
    return train_all_models(
        data,
        models=models,
        targets=targets,
        train_family=train_family,
    )


def run_evaluation(
    results: dict[str, dict[str, ModelResult]],
    data: PreprocessedData,
) -> dict[str, dict[str, dict[str, float]]]:
    """Evaluate all models on the held-out test partition.

    Parameters
    ----------
    results : dict
        Trained model results.
    data : PreprocessedData
        Preprocessed partitions (contains X_test, y_test).

    Returns
    -------
    dict
        ``metrics[model_name][target]`` -> metric dict.
    """
    return evaluate_on_test(results, data.X_test, data.y_test)


def select_and_save_models(
    results: dict[str, dict[str, ModelResult]],
    test_metrics: dict[str, dict[str, dict[str, float]]],
    data: PreprocessedData,
    dataset: SurrogateDataset,
    output_dir: str,
    seed: int = RANDOM_SEED,
) -> dict[str, str]:
    """Select the best model per target and save artifacts.

    Parameters
    ----------
    results : dict
        Train/val results.
    test_metrics : dict
        Test-set metrics.
    data : PreprocessedData
        Preprocessed partitions.
    dataset : SurrogateDataset
        The full dataset (for hashing).
    output_dir : str
        Output directory for artifacts.
    seed : int
        Random seed.

    Returns
    -------
    dict
        ``target`` -> saved artifact path.
    """
    os.makedirs(output_dir, exist_ok=True)
    best = best_model_per_target(test_metrics)

    serialized_records = [
        r.to_dict() for r in dataset.records
    ]
    dataset_hash = compute_dataset_hash(serialized_records)

    saved_paths: dict[str, str] = {}
    for target, best_model_name in best.items():
        best_result = results[best_model_name][target]
        model_name = best_result.model_name

        # Compute per-model-family training bounds from the actual
        # supported training records, so domain checks use realistic
        # limits (e.g. epsilon=1.0 for convergent nozzles).
        train_family = best_result.train_family
        family_bounds: dict[str, tuple[float, float]] = {}
        if train_family:
            # partition['train'] holds original dataset indices of the
            # supported training records.
            train_original_indices = data.partition_ids['train']
            family_records = [
                dataset.records[i]
                for i in train_original_indices
                if dataset.records[i].family == train_family
            ]
            for name in CONTINUOUS_FEATURES:
                vals = [
                    r.design_point.features[name]
                    for r in family_records
                    if name in r.design_point.features
                ]
                if vals:
                    family_bounds[name] = (float(min(vals)), float(max(vals)))
        else:
            family_bounds = dict(data.feature_schema.feature_bounds)

        artifact = SurrogateArtifact(
            model_id=f'{model_name}_{target}',
            dataset_id=f'ds_{seed}',
            model_name=model_name,
            pipeline=best_result.pipeline,
            feature_schema=data.feature_schema,
            preprocessor=data.preprocessor,
            targets=[target],
            train_family=train_family,
            train_bounds=family_bounds,
            metrics={
                'train': best_result.train_metrics,
                'val': best_result.val_metrics,
                'test': test_metrics.get(model_name, {}).get(target, {}),
            },
            train_indices=data.partition_ids['train'],
            val_indices=data.partition_ids['val'],
            test_indices=data.partition_ids['test'],
            random_seed=seed,
            software_versions={},
            dataset_hash=dataset_hash,
        )

        path = os.path.join(output_dir, f'surrogate_{model_name}_{target}.joblib')
        save_artifact(artifact, path)
        saved_paths[target] = path

    return saved_paths


def generate_diagnostic_plots(
    test_metrics: dict[str, dict[str, dict[str, float]]],
    results: dict[str, dict[str, ModelResult]],
    data: PreprocessedData,
    output_dir: str,
) -> list[str]:
    """Generate diagnostic plots comparing predictions to test data.

    Parameters
    ----------
    test_metrics : dict
        Test metrics per model/target.
    results : dict
        Trained model results.
    data : PreprocessedData
        Preprocessed partitions (contains X_test, y_test).
    output_dir : str
        Output directory for plots.

    Returns
    -------
    list of str
        Paths to generated HTML files.
    """
    os.makedirs(output_dir, exist_ok=True)

    # Build test_predictions: model -> target -> (y_true, y_pred)
    test_predictions: dict[str, dict[str, tuple]] = {}
    for name, model_results in results.items():
        test_predictions[name] = {}
        for target, result in model_results.items():
            pipeline = result.pipeline
            y_true = data.y_test[target]
            mask = np.isfinite(y_true)
            if not np.any(mask):
                continue
            y_pred = pipeline.predict(data.X_test[mask])
            test_predictions[name][target] = (y_true[mask], y_pred)

    return generate_all_diagnostic_plots(
        test_metrics, test_predictions, output_dir
    )


def summary_report(
    results: dict[str, dict[str, ModelResult]],
    test_metrics: dict[str, dict[str, dict[str, float]]],
    data: PreprocessedData,
    dataset: SurrogateDataset,
) -> dict[str, Any]:
    """Build a text/report summary of the training run.

    Parameters
    ----------
    results : dict
        Train/val results.
    test_metrics : dict
        Test metrics.
    data : PreprocessedData
        Preprocessed partitions.
    dataset : SurrogateDataset
        The full dataset.

    Returns
    -------
    dict
        Summary dictionary.
    """
    validity = dataset.records_by_validity()
    family_counts = dataset.records_by_family()

    return {
        'dataset': {
            'total_records': len(dataset.records),
            'n_families': len(dataset.config['config_families']),
            'validity_counts': {
                k: len(v) for k, v in validity.items()
            },
            'family_counts': {
                str(k): len(v) for k, v in family_counts.items()
            },
        },
        'partitions': {
            'train': len(data.partition_ids['train']),
            'val': len(data.partition_ids['val']),
            'test': len(data.partition_ids['test']),
        },
        'train_family_counts': data.train_family_counts,
        'model_summary': model_summary_table(results),
        'test_metrics': test_metrics,
        'best_models': best_model_per_target(test_metrics),
    }
