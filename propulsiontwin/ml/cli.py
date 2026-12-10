"""Command-line interface for the surrogate-modelling pipeline.

Commands
--------
dataset
    Generate the DOE training/evaluation dataset.
train
    Train surrogate models on the dataset.
evaluate
    Evaluate trained models on the held-out test set.
predict
    Predict performance for a single operating condition.
compare
    Compare surrogate predictions against the physics-based solver.

Examples
--------
uv run python -m propulsiontwin.ml.cli dataset --output results/surrogate_models/dataset.json
uv run python -m propulsiontwin.ml.cli train --dataset results/surrogate_models/dataset.json --output models/surrogates
uv run python -m propulsiontwin.ml.cli predict --artifact models/surrogates/surrogate_GaussianProcessRegressor_net_thrust_N.joblib --altitude-m 5000 --mach 0.6 --pr-compressor 13.5 --t3-target 1600 --eta-c 0.85 --eta-t 0.86 --eta-comb 1.0 --property-model variable --nozzle-type convergent --epsilon 1.0
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from propulsiontwin.ml.dataset import (
    N_DESIGN_POINTS,
    RANDOM_SEED,
    load_dataset,
)
from propulsiontwin.ml.orchestrate import (
    run_dataset_generation,
    run_evaluation,
    run_preprocessing,
    run_training,
    select_and_save_models,
    generate_diagnostic_plots,
    summary_report,
)
from propulsiontwin.ml.persistence import load_artifact
from propulsiontwin.ml.prediction import SurrogatePredictor


def _build_predict_feature_dict(args: argparse.Namespace) -> dict[str, float]:
    return {
        'altitude_m': args.altitude_m,
        'flight_mach': args.mach,
        'pr_compressor': args.pr_compressor,
        't3_target': args.t3_target,
        'eta_c': args.eta_c,
        'eta_t': args.eta_t,
        'eta_comb': args.eta_comb,
        'epsilon': args.epsilon,
    }


def cmd_dataset(args: argparse.Namespace) -> int:
    dataset = run_dataset_generation(
        n_points=args.points,
        seed=args.seed,
        output_path=args.output,
    )
    validity = dataset.records_by_validity()
    print(f'Dataset generated: {len(dataset.records)} records')
    print(f'  Families: {len(dataset.config["config_families"])}')
    print(f'  Points per family: {args.points}')
    print(f'  Validity counts: { {k: len(v) for k, v in validity.items()} }')
    print(f'  Saved to: {args.output}')
    return 0


def cmd_train(args: argparse.Namespace) -> int:
    # Load dataset
    from propulsiontwin.ml.dataset import load_dataset

    dataset = load_dataset(args.dataset)
    print(f'Loaded dataset: {len(dataset.records)} records')

    # Preprocess
    data = run_preprocessing(dataset, seed=args.seed)
    print(
        f'Partitions: train={len(data.partition_ids["train"])}, '
        f'val={len(data.partition_ids["val"])}, '
        f'test={len(data.partition_ids["test"])}'
    )
    print(f'Training-family counts: {data.train_family_counts}')

    # Train
    results = run_training(
        data,
        models=args.models,
        targets=args.targets,
        train_family=args.family,
    )

    # Evaluate
    test_metrics = run_evaluation(results, data)

    # Summary
    report = summary_report(results, test_metrics, data, dataset)
    print(json.dumps(report, indent=2, default=str))

    # Save models + plots
    saved = select_and_save_models(
        results, test_metrics, data, dataset, args.output, seed=args.seed
    )
    print('Saved model artifacts:')
    for target, path in saved.items():
        print(f'  {target}: {path}')

    plots = generate_diagnostic_plots(
        test_metrics, results, data, os.path.join(args.output, 'plots')
    )
    print(f'Generated {len(plots)} diagnostic plots in {args.output}/plots')

    return 0


def cmd_predict(args: argparse.Namespace) -> int:
    artifact = load_artifact(args.artifact)

    # Reconstruct training features from the artifact's schema for domain checks.
    # We need the training feature matrix; since we don't store it, we rebuild
    # a minimal representative set from the stored bounds. For domain
    # checking we use the stored train_bounds.
    from propulsiontwin.ml.preprocessing import (
        CONTINUOUS_FEATURES,
        CATEGORICAL_FEATURES,
        MODEL_FEATURES,
    )

    # Build a dummy training-feature matrix from bounds for domain context.
    import numpy as np

    bounds = artifact.train_bounds
    n_features = len(MODEL_FEATURES)
    train_features = np.zeros((1, n_features))
    for i, name in enumerate(MODEL_FEATURES):
        if name in bounds:
            lo, hi = bounds[name]
            train_features[0, i] = (lo + hi) / 2.0
        elif name == 'property_model':
            train_features[0, i] = 0.0
        elif name == 'nozzle_type':
            train_features[0, i] = 0.0

    family = (
        args.property_model,
        args.nozzle_type,
        args.epsilon,
    )

    predictor = SurrogatePredictor(artifact_path=args.artifact)

    features = {
        'altitude_m': args.altitude_m,
        'flight_mach': args.mach,
        'pr_compressor': args.pr_compressor,
        't3_target': args.t3_target,
        'eta_c': args.eta_c,
        'eta_t': args.eta_t,
        'eta_comb': args.eta_comb,
        'epsilon': args.epsilon,
    }

    result = predictor.predict(features, family, return_uncertainty=True)

    output = {
        'model_id': result.model_id,
        'dataset_id': result.dataset_id,
        'domain': {
            'classification': result.domain.classification,
            'distance': result.domain.distance,
            'message': result.domain.message,
        },
        'physical_applicability': result.physical_applicability,
        'predictions': result.predictions,
        'uncertainties': result.uncertainties,
        'warnings': result.warnings,
    }
    print(json.dumps(output, indent=2, default=str))
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    # Compare surrogate prediction against the physics-based solver for a
    # single operating condition.
    from propulsiontwin.cycle import TurbojetCycle

    artifact = load_artifact(args.artifact)

    family = (
        args.property_model,
        args.nozzle_type,
        args.epsilon,
    )
    features = {
        'altitude_m': args.altitude_m,
        'flight_mach': args.mach,
        'pr_compressor': args.pr_compressor,
        't3_target': args.t3_target,
        'eta_c': args.eta_c,
        'eta_t': args.eta_t,
        'eta_comb': args.eta_comb,
        'epsilon': args.epsilon,
    }

    # Physics-based solver result.
    cycle = TurbojetCycle()
    cycle.pr_compressor = features['pr_compressor']
    cycle.T3_target = features['t3_target']
    cycle.W_air_design = 20.0
    cycle.nozzle_type = (
        'convergent_divergent' if args.nozzle_type == 'convergent_divergent'
        else 'convergent'
    )
    cycle.property_model = args.property_model
    cycle.epsilon = args.epsilon
    physics = cycle.solve(
        flight_Mach=features['flight_mach'],
        flight_alt_m=features['altitude_m'],
        pr_compressor=features['pr_compressor'],
        T3_target=features['t3_target'],
        eta_c=features['eta_c'],
        eta_t=features['eta_t'],
        eta_comb=features['eta_comb'],
        nozzle_type=cycle.nozzle_type,
        property_model=args.property_model,
        epsilon=args.epsilon,
    )

    # Surrogate prediction.
    import numpy as np

    bounds = artifact.train_bounds
    from propulsiontwin.ml.preprocessing import MODEL_FEATURES
    train_features = np.zeros((1, len(MODEL_FEATURES)))
    for i, name in enumerate(MODEL_FEATURES):
        if name in bounds:
            lo, hi = bounds[name]
            train_features[0, i] = (lo + hi) / 2.0
        elif name == 'property_model':
            train_features[0, i] = 0.0
        elif name == 'nozzle_type':
            train_features[0, i] = 0.0

    from propulsiontwin.ml.prediction import SurrogatePredictor

    predictor = SurrogatePredictor(artifact_path=args.artifact)
    pred_result = predictor.predict(features, family, return_uncertainty=True)

    # Build comparison table.
    target_map = {
        'net_thrust_N': physics.get('net_thrust_N'),
        'TSFC_kg_per_N_s': physics.get('TSFC'),
        'fuel_air_ratio': physics.get('FAR'),
        'specific_net_thrust_N_per_kgs': physics.get('specific_thrust'),
        'nozzle_exit_velocity_ms': physics.get('V_exit'),
        'compressor_work_W': physics.get('compressor_work_W'),
        'turbine_work_W': physics.get('turbine_work_W'),
        'nozzle_exit_pressure_Pa': physics.get('P_exit'),
        'nozzle_exit_temperature_K': physics.get('T_exit'),
        'thermal_efficiency': physics.get('eta_th'),
        'propulsive_efficiency': physics.get('eta_prop'),
        'overall_efficiency': physics.get('eta_o'),
    }

    comparison = []
    for target, physics_val in target_map.items():
        pred_val = pred_result.predictions.get(target)
        if physics_val is not None and pred_val is not None:
            err = abs(physics_val - pred_val)
            rel_err = err / abs(physics_val) if physics_val != 0 else float('nan')
        else:
            err = None
            rel_err = None
        comparison.append(
            {
                'target': target,
                'physics': physics_val,
                'surrogate': pred_val,
                'abs_error': err,
                'rel_error': rel_err,
            }
        )

    output = {
        'model_id': pred_result.model_id,
        'domain': {
            'classification': pred_result.domain.classification,
            'message': pred_result.domain.message,
        },
        'physical_applicability': pred_result.physical_applicability,
        'comparison': comparison,
        'warnings': pred_result.warnings,
    }
    print(json.dumps(output, indent=2, default=str))
    return 0


def _add_common_predict_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument('--altitude-m', type=float, required=True)
    parser.add_argument('--mach', type=float, required=True)
    parser.add_argument('--pr-compressor', type=float, required=True)
    parser.add_argument('--t3-target', type=float, required=True)
    parser.add_argument('--eta-c', type=float, required=True)
    parser.add_argument('--eta-t', type=float, required=True)
    parser.add_argument('--eta-comb', type=float, required=True)
    parser.add_argument(
        '--property-model', type=str, required=True,
        choices=['constant', 'variable'],
    )
    parser.add_argument(
        '--nozzle-type', type=str, required=True,
        choices=['convergent', 'convergent_divergent'],
    )
    parser.add_argument('--epsilon', type=float, required=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='PropulsionTwin ML surrogate-modelling CLI.'
    )
    sub = parser.add_subparsers(dest='command', required=True)

    # dataset
    p_ds = sub.add_parser('dataset', help='Generate the DOE dataset.')
    p_ds.add_argument('--points', type=int, default=N_DESIGN_POINTS)
    p_ds.add_argument('--seed', type=int, default=RANDOM_SEED)
    p_ds.add_argument('--output', type=str, required=True)
    p_ds.set_defaults(func=cmd_dataset)

    # train
    p_tr = sub.add_parser('train', help='Train surrogate models.')
    p_tr.add_argument('--dataset', type=str, required=True)
    p_tr.add_argument('--output', type=str, required=True)
    p_tr.add_argument('--seed', type=int, default=RANDOM_SEED)
    p_tr.add_argument(
        '--models', type=str, nargs='*', default=None,
        help='Model names (default: all).',
    )
    p_tr.add_argument(
        '--targets', type=str, nargs='*', default=None,
        help='Target names (default: all).',
    )
    p_tr.add_argument(
        '--family', type=str, default=None,
        help='Configuration family string (optional).',
    )
    p_tr.set_defaults(func=cmd_train)

    # predict
    p_pr = sub.add_parser('predict', help='Predict performance.')
    p_pr.add_argument('--artifact', type=str, required=True)
    _add_common_predict_args(p_pr)
    p_pr.set_defaults(func=cmd_predict)

    # compare
    p_cm = sub.add_parser('compare', help='Compare surrogate vs physics.')
    p_cm.add_argument('--artifact', type=str, required=True)
    _add_common_predict_args(p_cm)
    p_cm.set_defaults(func=cmd_compare)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
