"""Command-line interface for Phase 9 engine design optimization."""

from __future__ import annotations

import argparse
import sys
import json
import time
from pathlib import Path
from typing import Any

from propulsiontwin.optimization.config import (
    OptimizationConfig,
    DesignVariable,
    MissionCondition,
    VariableCategory,
)
from propulsiontwin.optimization.objectives import create_objective_evaluator
from propulsiontwin.optimization.optimizer import run_optimization
from propulsiontwin.optimization.verification import PhysicsVerifier
from propulsiontwin.optimization.persistence import save_optimization_results
from propulsiontwin.active_learning import (
    ActiveLearningCampaign,
    CampaignConfig,
    SimulationOracle,
    OracleConfig,
    MaxPredictiveUncertainty,
    QueryByCommittee,
    DiversityAwareUncertainty,
    RandomBaseline,
)


def create_parser() -> argparse.ArgumentParser:
    """Create the argument parser for the optimization CLI."""
    parser = argparse.ArgumentParser(
        prog='propulsiontwin-optimize',
        description='Multi-objective turbojet engine design optimization (Phase 9)',
    )
    subparsers = parser.add_subparsers(dest='command', required=True, help='Subcommand')

    # Common arguments
    def add_common_args(p):
        p.add_argument(
            '--family',
            choices=['constant_convergent'],
            default='constant_convergent',
            help='Configuration family (only constant_convergent supported)',
        )
        p.add_argument(
            '--altitude',
            type=float,
            default=10000.0,
            help='Mission altitude in meters (fixed)',
        )
        p.add_argument(
            '--mach',
            type=float,
            default=0.8,
            help='Mission Mach number (fixed)',
        )
        p.add_argument(
            '--model-dir',
            type=Path,
            default=Path('results/surrogate_models'),
            help='Directory containing Phase 8 model artifacts',
        )
        p.add_argument(
            '--seed',
            type=int,
            default=42,
            help='Random seed for reproducibility',
        )

    def add_opt_args(p):
        p.add_argument(
            '--n-trials',
            type=int,
            default=500,
            help='Number of surrogate optimization trials (NSGA-II trials)',
        )
        p.add_argument(
            '--n-verification',
            type=int,
            default=120,
            help='Maximum number of physics verifications (oracle budget)',
        )
        p.add_argument(
            '--ood-percentile',
            type=float,
            default=95.0,
            help='Percentile for out-of-distribution threshold (from validation distances)',
        )

    def add_design_var_args(p):
        p.add_argument('--pr-min', type=float, default=8.0, help='Compressor PR lower bound')
        p.add_argument('--pr-max', type=float, default=18.0, help='Compressor PR upper bound')
        p.add_argument('--t3-min', type=float, default=1200.0, help='T3 target lower bound (K)')
        p.add_argument('--t3-max', type=float, default=1800.0, help='T3 target upper bound (K)')
        p.add_argument('--eta-c-min', type=float, default=0.80, help='Compressor efficiency lower bound')
        p.add_argument('--eta-c-max', type=float, default=0.90, help='Compressor efficiency upper bound')
        p.add_argument('--eta-t-min', type=float, default=0.82, help='Turbine efficiency lower bound')
        p.add_argument('--eta-t-max', type=float, default=0.90, help='Turbine efficiency upper bound')
        p.add_argument('--eta-comb-min', type=float, default=0.95, help='Combustor efficiency lower bound')
        p.add_argument('--eta-comb-max', type=float, default=1.0, help='Combustor efficiency upper bound')

    # optimize subcommand - main Phase 9 NSGA-II optimization
    optimize_parser = subparsers.add_parser('optimize', help='Execute Phase 9 NSGA-II multi-objective optimization')
    optimize_parser.add_argument('--output', type=Path, required=True, help='Output directory')
    add_common_args(optimize_parser)
    add_opt_args(optimize_parser)
    add_design_var_args(optimize_parser)

    # compare subcommand - compare acquisition strategies (legacy Phase 8)
    compare_parser = subparsers.add_parser('compare', help='Compare acquisition strategies (Phase 8 legacy)')
    compare_parser.add_argument('--output', type=Path, required=True, help='Output comparison file')
    add_common_args(compare_parser)
    add_opt_args(compare_parser)
    add_design_var_args(compare_parser)
    compare_parser.add_argument('--strategies', nargs='+', choices=['max_uncertainty', 'qbc', 'diversity', 'random'], default=['max_uncertainty', 'qbc', 'diversity', 'random'], help='Strategies to compare')
    compare_parser.add_argument('--max-iterations', type=int, default=6, help='Maximum iterations')
    compare_parser.add_argument('--batch-size', type=int, default=5, help='Batch size per iteration')

    # dataset subcommand
    dataset_parser = subparsers.add_parser('dataset', help='Generate active learning dataset')
    dataset_parser.add_argument('--output', type=Path, required=True, help='Output file path')
    add_common_args(dataset_parser)
    dataset_parser.add_argument('--n-candidates', type=int, default=2000, help='Number of candidate points')
    dataset_parser.add_argument('--method', choices=['lhs', 'sobol'], default='lhs', help='Sampling method')

    # train subcommand
    train_parser = subparsers.add_parser('train', help='Train surrogate models')
    train_parser.add_argument('--data', type=Path, required=True, help='Training data file')
    add_common_args(train_parser)
    train_parser.add_argument('--output', type=Path, required=True, help='Output model directory')

    # evaluate subcommand
    eval_parser = subparsers.add_parser('evaluate', help='Evaluate active learning campaign')
    eval_parser.add_argument('--model', type=Path, required=True, help='Model artifact path')
    eval_parser.add_argument('--test-data', type=Path, required=True, help='Test data file')
    eval_parser.add_argument('--output', type=Path, required=True, help='Output evaluation file')

    # predict subcommand
    predict_parser = subparsers.add_parser('predict', help='Make predictions with a trained model')
    predict_parser.add_argument('--model', type=Path, required=True, help='Model artifact path')
    predict_parser.add_argument('--input', type=Path, required=True, help='Input features file')
    predict_parser.add_argument('--output', type=Path, required=True, help='Output predictions file')
    predict_parser.add_argument('--return-std', action='store_true', help='Return uncertainty estimates')

    # --- mapped-engine subcommand group (Phase 11) ---
    mapped_parser = subparsers.add_parser('mapped', help='Phase 11: Map-based turbojet performance')
    mapped_subparsers = mapped_parser.add_subparsers(dest='mapped_command', required=True, help='Mapped-engine subcommand')

    # mapped design-point
    mp_design = mapped_subparsers.add_parser('design-point', help='Design-point calibration')
    mp_design.add_argument('--mach', type=float, default=0.0, help='Flight Mach number')
    mp_design.add_argument('--altitude', type=float, default=0.0, help='Altitude [m]')
    mp_design.add_argument('--pr-compressor', type=float, default=13.5, help='Compressor pressure ratio')
    mp_design.add_argument('--t3-target', type=float, default=1600.0, help='Turbine inlet temperature [K]')
    mp_design.add_argument('--eta-c', type=float, default=0.85, help='Compressor efficiency')
    mp_design.add_argument('--eta-t', type=float, default=0.86, help='Turbine efficiency')
    mp_design.add_argument('--eta-mech', type=float, default=0.99, help='Shaft mechanical efficiency')
    mp_design.add_argument('--w-air', type=float, default=20.0, help='Design air mass flow [kg/s]')
    mp_design.add_argument('--N', type=float, default=10000.0, help='Design shaft speed [rpm]')
    mp_design.add_argument('--nozzle-type', choices=['convergent', 'convergent_divergent'],
                           default='convergent', help='Nozzle type')
    mp_design.add_argument('--output', type=Path, default=None, help='Output JSON file path')
    mp_design.add_argument('--save-maps', action='store_true', help='Save map provenance metadata')

    # mapped off-design
    mp_off = mapped_subparsers.add_parser('off-design', help='Single off-design evaluation')
    mp_off.add_argument('--mach', type=float, default=0.8, help='Flight Mach number')
    mp_off.add_argument('--altitude', type=float, default=10000.0, help='Altitude [m]')
    mp_off.add_argument('--t4-override', type=float, default=None, help='Override T4 [K] (default: design T4)')
    mp_off.add_argument('--w-air-guess', type=float, default=None, help='Initial mass flow guess [kg/s]')
    mp_off.add_argument('--N-guess', type=float, default=None, help='Initial shaft speed guess [rpm]')
    mp_off.add_argument('--design-result', type=Path, default=None, help='Path to saved design-point result JSON (required)')
    mp_off.add_argument('--output', type=Path, default=None, help='Output JSON file path')

    # mapped envelope
    mp_env = mapped_subparsers.add_parser('envelope', help='Performance-envelope evaluation')
    mp_env.add_argument('--mach', type=float, default=0.0, help='Reference Mach for design point')
    mp_env.add_argument('--altitude', type=float, default=0.0, help='Reference altitude for design point [m]')
    mp_env.add_argument('--pr-compressor', type=float, default=13.5, help='Compressor pressure ratio')
    mp_env.add_argument('--t3-target', type=float, default=1600.0, help='Turbine inlet temperature [K]')
    mp_env.add_argument('--eta-c', type=float, default=0.85, help='Compressor efficiency')
    mp_env.add_argument('--eta-t', type=float, default=0.86, help='Turbine efficiency')
    mp_env.add_argument('--eta-mech', type=float, default=0.99, help='Shaft mechanical efficiency')
    mp_env.add_argument('--w-air', type=float, default=20.0, help='Design air mass flow [kg/s]')
    mp_env.add_argument('--N', type=float, default=10000.0, help='Design shaft speed [rpm]')
    mp_env.add_argument('--nozzle-type', choices=['convergent', 'convergent_divergent'],
                        default='convergent', help='Nozzle type')
    mp_env.add_argument('--altitudes', type=str, default='0,5000,10000,15000,20000', help='Comma-separated altitudes [m]')
    mp_env.add_argument('--machs', type=str, default='0.0,0.4,0.8,1.0', help='Comma-separated Mach numbers')
    mp_env.add_argument('--output-json', type=Path, default=None, help='Output JSON file path')
    mp_env.add_argument('--output-csv', type=Path, default=None, help='Output CSV file path')

    # mapped pycycle
    mp_pyc = mapped_subparsers.add_parser('pycycle', help='pyCycle design-point cross-validation')
    mp_pyc.add_argument('--mach', type=float, default=0.0, help='Flight Mach number')
    mp_pyc.add_argument('--altitude', type=float, default=0.0, help='Altitude [m]')
    mp_pyc.add_argument('--pr-compressor', type=float, default=13.5, help='Compressor pressure ratio')
    mp_pyc.add_argument('--t3-target', type=float, default=1600.0, help='Turbine inlet temperature [K]')
    mp_pyc.add_argument('--eta-c', type=float, default=0.85, help='Compressor efficiency')
    mp_pyc.add_argument('--eta-t', type=float, default=0.86, help='Turbine efficiency')
    mp_pyc.add_argument('--output', type=Path, default=None, help='Output JSON file path')

    return parser


def build_config(args: argparse.Namespace) -> OptimizationConfig:
    """Build OptimizationConfig from CLI arguments."""
    # Build design variables with potential overrides
    design_variables = [
        DesignVariable(
            name="pr_compressor",
            category=VariableCategory.DESIGN,
            lower_bound=args.pr_min,
            upper_bound=args.pr_max,
            default=13.5,
            description="Compressor pressure ratio",
            units="-",
        ),
        DesignVariable(
            name="t3_target",
            category=VariableCategory.DESIGN,
            lower_bound=args.t3_min,
            upper_bound=args.t3_max,
            default=1600.0,
            description="Turbine inlet temperature",
            units="K",
        ),
        DesignVariable(
            name="eta_c",
            category=VariableCategory.DESIGN,
            lower_bound=args.eta_c_min,
            upper_bound=args.eta_c_max,
            default=0.85,
            description="Compressor isentropic efficiency",
            units="-",
        ),
        DesignVariable(
            name="eta_t",
            category=VariableCategory.DESIGN,
            lower_bound=args.eta_t_min,
            upper_bound=args.eta_t_max,
            default=0.86,
            description="Turbine isentropic efficiency",
            units="-",
        ),
        DesignVariable(
            name="eta_comb",
            category=VariableCategory.DESIGN,
            lower_bound=args.eta_comb_min,
            upper_bound=args.eta_comb_max,
            default=1.0,
            description="Combustor pressure recovery / efficiency",
            units="-",
        ),
    ]

    mission = MissionCondition(
        altitude_m=args.altitude,
        mach=args.mach,
        description=f"Cruise at {args.altitude/1000:.0f} km, Mach {args.mach}",
    )

    config = OptimizationConfig(
        family=('constant', 'convergent', 1.0),
        mission=mission,
        design_variables=design_variables,
        n_trials=args.n_trials,
        n_verification=args.n_verification,
        seed=args.seed,
        output_dir=args.output,
        model_dir=str(args.model_dir),
        ood_threshold_percentile=args.ood_percentile,
    )

    return config


def run_optimization_command(args: argparse.Namespace) -> int:
    """Execute the optimization command."""
    print("=" * 60)
    print("PropulsionTwin Phase 9: Engine Design Optimization")
    print("=" * 60)

    config = build_config(args)

    print(f"Family: {config.family}")
    print(f"Mission: {config.mission.description}")
    print(f"Design variables: {[v.name for v in config.design_variables]}")
    print(f"Trials: {config.n_trials}")
    print(f"Verification budget: {config.n_verification}")
    print(f"Seed: {config.seed}")
    print(f"Model dir: {config.model_dir}")
    print(f"Output dir: {config.output_dir}")
    print()

    # Create output directory
    config.output_dir.mkdir(parents=True, exist_ok=True)

    # Run surrogate optimization
    print("Starting surrogate-based multi-objective optimization...")
    start_time = time.time()

    result = run_optimization(config, config.model_dir)

    opt_time = time.time() - start_time
    print(f"\nOptimization completed in {opt_time:.1f} seconds")
    print(f"Total trials: {result.n_trials}")
    print(f"Feasible: {result.n_feasible}")
    print(f"OOD rejected: {result.n_ood}")
    print(f"Constraint violations: {result.n_infeasible}")
    print(f"Pareto candidates: {len(result.pareto_candidates)}")

    if result.best_thrust:
        print(f"\nBest thrust (feasible): {result.best_thrust.objectives.thrust:.1f} N")
    if result.best_tsfc:
        print(f"Best TSFC (feasible): {result.best_tsfc.objectives.tsfc:.6f} kg/(N·s)")

    # Select candidates for physics verification
    print(f"\nSelecting up to {config.n_verification} candidates for physics verification...")
    verifier = PhysicsVerifier(config)
    verification_candidates = verifier.select_verification_candidates(
        result.pareto_candidates,
        max_verifications=config.n_verification,
    )
    print(f"Selected {len(verification_candidates)} candidates for verification")

    # Run physics verification
    print("Running physics-based verification...")
    ver_start = time.time()
    verification_results = verifier.verify_batch(
        verification_candidates,
        max_verifications=config.n_verification,
    )
    ver_time = time.time() - ver_start
    print(f"Verification completed in {ver_time:.1f} seconds")

    # Print verification summary
    valid = [r for r in verification_results if r.is_valid]
    print(f"\nValid verifications: {len(valid)}/{len(verification_results)}")

    if valid:
        thrust_errors = [r.thrust_error_abs for r in valid if r.thrust_error_abs is not None]
        tsfc_errors = [r.tsfc_error_abs for r in valid if r.tsfc_error_abs is not None]
        if thrust_errors:
            print(f"Thrust error (mean): {sum(thrust_errors)/len(thrust_errors):.1f} N")
        if tsfc_errors:
            print(f"TSFC error (mean): {sum(tsfc_errors)/len(tsfc_errors):.6f} kg/(N·s)")

    # Compute physics-verified Pareto frontier
    from propulsiontwin.optimization.pareto import pareto_frontier
    physics_valid = [
        r.candidate for r in verification_results if r.is_valid
    ]
    physics_pareto = pareto_frontier(physics_valid)

    print(f"\nPhysics-verified Pareto candidates: {len(physics_pareto)}")

    # Save all results
    print(f"\nSaving results to {config.output_dir}...")
    from propulsiontwin.optimization.persistence import save_optimization_results
    saved = save_optimization_results(
        result, config, str(config.output_dir), verification_results
    )

    for name, path in saved.items():
        print(f"  {name}: {path}")

    # Save physics-verified Pareto
    from propulsiontwin.optimization.persistence import OptimizationPersistence
    persistence = OptimizationPersistence(config.output_dir)
    persistence.save_pareto_csv(physics_pareto, "physics_pareto_frontier.csv")
    print(f"  physics_pareto_frontier.csv: {config.output_dir / 'physics_pareto_frontier.csv'}")

    # Generate visualizations
    print("\nGenerating visualizations...")
    from propulsiontwin.optimization.visualization import create_all_visualizations
    vis_saved = create_all_visualizations(
        result, verification_results, config.output_dir / "plots"
    )
    for name, path in vis_saved.items():
        print(f"  {name}: {path}")

    total_time = time.time() - start_time
    print(f"\nTotal elapsed time: {total_time:.1f} seconds")
    print("Optimization complete!")

    return 0


def compare_strategies_command(args: argparse.Namespace) -> int:
    """Execute the strategy comparison command (Phase 8 legacy)."""
    print("=" * 60)
    print("PropulsionTwin Phase 8: Strategy Comparison (Legacy)")
    print("=" * 60)

    config = build_config(args)

    print(f"Family: {config.family}")
    print(f"Mission: {config.mission.description}")
    print(f"Strategies: {args.strategies}")
    print(f"Max iterations: {args.max_iterations}")
    print(f"Batch size: {args.batch_size}")
    print(f"Seed: {args.seed}")
    print(f"Model dir: {config.model_dir}")
    print(f"Output: {args.output}")
    print()

    # Create output directory
    args.output.parent.mkdir(parents=True, exist_ok=True)

    # Run comparison for each strategy
    comparison_results = {}
    all_verification_results = {}

    for strategy in args.strategies:
        print(f"\n{'='*40}")
        print(f"Running strategy: {strategy}")
        print(f"{'='*40}")

        # Create config for this strategy
        strategy_config = OptimizationConfig(
            family=config.family,
            mission=config.mission,
            design_variables=config.design_variables,
            n_trials=args.max_iterations * args.batch_size,
            n_verification=args.n_verification,
            seed=args.seed + hash(strategy) % 1000,
            output_dir=args.output.parent / f"strategy_{strategy}" if args.output.parent else Path(f"results/optimization/compare_{strategy}"),
            model_dir=config.model_dir,
            ood_threshold_percentile=args.ood_percentile,
        )

        # Run optimization for this strategy
        print(f"Running optimization for {strategy}...")
        start_time = time.time()

        result = run_optimization(strategy_config, config.model_dir)

        opt_time = time.time() - start_time
        print(f"  Completed in {opt_time:.1f} seconds")
        print(f"  Feasible: {result.n_feasible}/{result.n_trials}")
        print(f"  OOD rejected: {result.n_ood}")
        print(f"  Pareto candidates: {len(result.pareto_candidates)}")

        if result.best_thrust:
            print(f"  Best thrust: {result.best_thrust.objectives.thrust:.1f} N")
        if result.best_tsfc:
            print(f"  Best TSFC: {result.best_tsfc.objectives.tsfc:.6f} kg/(N·s)")

        # Select candidates for physics verification
        verifier = PhysicsVerifier(strategy_config)
        verification_candidates = verifier.select_verification_candidates(
            result.pareto_candidates,
            max_verifications=args.n_verification,
        )

        # Run physics verification
        print("Running physics verification...")
        verification_results = verifier.verify_batch(
            verification_candidates,
            max_verifications=args.n_verification,
        )

        valid = [r for r in verification_results if r.is_valid]
        print(f"Valid verifications: {len(valid)}/{len(verification_results)}")

        if valid:
            thrust_errors = [r.thrust_error_abs for r in valid if r.thrust_error_abs is not None]
            tsfc_errors = [r.tsfc_error_abs for r in valid if r.tsfc_error_abs is not None]
            if thrust_errors:
                print(f"  Thrust error (mean): {sum(thrust_errors)/len(thrust_errors):.1f} N")
            if tsfc_errors:
                print(f"  TSFC error (mean): {sum(tsfc_errors)/len(tsfc_errors):.6f} kg/(N·s)")

        # Compute physics-verified Pareto frontier
        from propulsiontwin.optimization.pareto import pareto_frontier
        physics_valid = [r.candidate for r in verification_results if r.is_valid]
        physics_pareto = pareto_frontier(physics_valid)

        print(f"Physics-verified Pareto candidates: {len(physics_pareto)}")

        comparison_results[strategy] = {
            'result': result,
            'verification_results': verification_results,
            'physics_pareto': physics_pareto,
            'runtime': time.time() - start_time,
        }
        all_verification_results[strategy] = verification_results

    # Save comparison results
    print(f"\nSaving comparison results to {args.output}...")
    args.output.parent.mkdir(parents=True, exist_ok=True)

    comparison = {
        'family': str(config.family),
        'strategies': args.strategies,
        'max_iterations': args.max_iterations,
        'batch_size': args.batch_size,
        'seed': args.seed,
        'results': {},
    }

    for strategy, data in comparison_results.items():
        result = data['result']
        comparison['results'][strategy] = {
            'n_trials': result.n_trials,
            'n_feasible': result.n_feasible,
            'n_ood': result.n_ood,
            'n_infeasible': result.n_infeasible,
            'pareto_candidates': len(result.pareto_candidates),
            'best_thrust': result.best_thrust.objectives.thrust if result.best_thrust else None,
            'best_tsfc': result.best_tsfc.objectives.tsfc if result.best_tsfc else None,
            'runtime': data['runtime'],
            'physics_pareto_size': len(data['physics_pareto']),
        }

    with open(args.output, 'w') as f:
        json.dump(comparison, f, indent=2, default=str)

    print(f"Comparison saved to {args.output}")
    return 0


def dataset_command(args: argparse.Namespace) -> int:
    """Generate candidate pool for active learning."""
    from propulsiontwin.active_learning.candidate_generation import (
        CandidatePoolGenerator,
        CandidateConfig,
        build_family_feature_bounds,
    )
    from propulsiontwin.ml.preprocessing import FeatureSchema

    config = build_config(args)

    if args.family == 'constant_convergent':
        family = ('constant', 'convergent', None)
    elif args.family == 'constant_cd':
        family = ('constant', 'convergent_divergent', None)
    elif args.family == 'variable_convergent':
        family = ('variable', 'convergent', None)
    elif args.family == 'variable_cd':
        family = ('variable', 'convergent_divergent', None)

    schema = FeatureSchema()
    bounds = build_family_feature_bounds(schema, family)

    fixed = {}
    if family[1] == 'convergent':
        fixed['epsilon'] = 1.0

    config = CandidateConfig(
        n_candidates=args.n_candidates,
        seed=args.seed,
        sampling_method=args.method,
        feature_bounds=bounds,
        fixed_features=fixed,
    )

    generator = CandidatePoolGenerator(config)
    candidates = generator.generate()

    import numpy as np
    np.save(args.output, candidates)
    print(f"Generated {len(candidates)} candidates, saved to {args.output}")
    return 0


def train_command(args: argparse.Namespace) -> int:
    """Train surrogate models on active learning data."""
    import json
    import numpy as np
    import pandas as pd

    from propulsiontwin.ml.dataset import SurrogateDataset, SimRecord, DesignPoint
    from propulsiontwin.ml.preprocessing import preprocess
    from propulsiontwin.ml.training import train_all_models, select_best_models
    from propulsiontwin.ml.persistence import SurrogateArtifact, save_artifact

    # Load dataset
    with open(args.data) as f:
        data = json.load(f)

    records = []
    for rd in data['records']:
        dp = rd['design_point']
        family = (
            dp['family']['property_model'],
            dp['family']['nozzle_type'],
            dp['family']['epsilon'],
        )
        design_point = DesignPoint(features=dp['features'], family=family)
        records.append(
            SimRecord(
                design_point=design_point,
                family=family,
                status=rd['status'],
                validity=rd['validity'],
                outputs=rd['outputs'],
                warnings=rd.get('warnings', []),
                error_message=rd.get('error_message', ''),
                solver_diagnostics=rd.get('solver_diagnostics', {}),
            )
        )

    dataset = SurrogateDataset(records=records, config=data.get('config', {}))
    preprocessed = preprocess(dataset, seed=args.seed if hasattr(args, 'seed') else 42)

    # Parse family
    if args.family == 'constant_convergent':
        family = ('constant', 'convergent', 1.0)
    elif args.family == 'constant_cd':
        family = ('constant', 'convergent_divergent', 4.0)
    elif args.family == 'variable_convergent':
        family = ('variable', 'convergent', 1.0)
    elif args.family == 'variable_cd':
        family = ('variable', 'convergent_divergent', 4.0)

    models = train_all_models(
        preprocessed,
        targets=['net_thrust_N', 'TSFC_kg_per_N_s', 'specific_net_thrust_N_per_kgs', 'eta_prop'],
        models=['GaussianProcessRegressor', 'RandomForestRegressor', 'DummyRegressor'],
        train_family=str(family),
    )

    # Save best model per target
    output_dir = args.output
    output_dir.mkdir(parents=True, exist_ok=True)

    from propulsiontwin.ml.training import select_best_models
    best = select_best_models(models)

    for target, result in best.items():
        import joblib
        artifact = SurrogateArtifact(
            model_id=f"{result.model_name}_{target}",
            dataset_id='ds_42',
            model_name=result.model_name,
            pipeline=result.pipeline,
            feature_schema=preprocessed.feature_schema,
            preprocessor=preprocessed.preprocessor,
            targets=[target],
            train_family=str(family),
            train_bounds={},
            metrics={'train': result.train_metrics, 'val': result.val_metrics, 'test': {}},
            train_indices=preprocessed.partition_ids.get('train', []),
            val_indices=preprocessed.partition_ids.get('val', []),
            test_indices=preprocessed.partition_ids.get('test', []),
            random_seed=42,
        )
        path = output_dir / f"surrogate_{result.model_name}_{target}.joblib"
        save_artifact(artifact, str(path))
        print(f"Saved {path}")

    print(f"Training complete. Output directory: {output_dir}")
    return 0


def evaluate_command(args: argparse.Namespace) -> int:
    """Evaluate active learning campaign."""
    import joblib
    import json
    import numpy as np

    from propulsiontwin.ml.persistence import load_artifact
    from propulsiontwin.ml.training import _regression_metrics
    from propulsiontwin.ml.preprocessing import ALL_TARGETS, preprocess
    from propulsiontwin.ml.dataset import SurrogateDataset, family_key

    artifact = load_artifact(str(args.model))

    # Load test data
    with open(args.test_data) as f:
        data = json.load(f)

    # Evaluate on test data
    metrics = {}
    for target in artifact.targets:
        if target in data.get('outputs', {}):
            y_true = np.array(data['outputs'][target])
            # Use artifact's pipeline to predict
            X = preprocess(data, seed=42).X_test  # Simplified - would need proper feature extraction
            y_pred = artifact.pipeline.predict(X)
            metrics[target] = _regression_metrics(y_true, y_pred)

    output = {
        'model_id': artifact.model_id,
        'dataset_id': artifact.dataset_id,
        'metrics': metrics,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, 'w') as f:
        json.dump(output, f, indent=2)

    print(f"Evaluation saved to {args.output}")
    return 0


def predict_command(args: argparse.Namespace) -> int:
    """Make predictions with trained model."""
    import joblib
    import json
    import numpy as np

    artifact = load_artifact(str(args.model))

    # Load input features
    with open(args.input) as f:
        inputs = json.load(f)

    predictions = {}
    stds = {}
    for target in artifact.targets:
        if target in inputs:
            feature_input = inputs[target] if isinstance(inputs, dict) and target in inputs else inputs
            try:
                from propulsiontwin.ml.preprocessing import FeatureSchema
                schema = FeatureSchema()
                X_processed = []
                for feat_name in schema.all_features:
                    if feat_name in feature_input:
                        X_processed.append(float(feature_input[feat_name]))
                    else:
                        X_processed.append(0.0)
                X_processed = np.array(X_processed).reshape(1, -1)
                pred = artifact.pipeline.predict(X_processed)
                predictions[target] = float(pred[0])
                if args.return_std:
                    try:
                        pred, std = artifact.pipeline.predict(X_processed, return_std=True)
                        stds[target] = float(std[0])
                    except Exception:
                        stds[target] = None
            except Exception as e:
                raise RuntimeError(f"Cannot predict target '{target}': {e}")

    output = {
        'model_id': artifact.model_id,
        'predictions': predictions,
    }

    if args.return_std and stds:
        output['stds'] = stds

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, 'w') as f:
        json.dump(output, f, indent=2)

    print(f"Predictions saved to {args.output}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = create_parser()
    args = parser.parse_args(argv)

    if args.command == 'optimize':
        return run_optimization_command(args)
    elif args.command == 'compare':
        return compare_strategies_command(args)
    elif args.command == 'dataset':
        return dataset_command(args)
    elif args.command == 'train':
        return train_command(args)
    elif args.command == 'evaluate':
        return evaluate_command(args)
    elif args.command == 'predict':
        return predict_command(args)
    elif args.command == 'mapped':
        return mapped_command(args)
    else:
        parser.print_help()
        return 1


def mapped_command(args: argparse.Namespace) -> int:
    """Dispatch mapped-engine (Phase 11) subcommands."""
    from propulsiontwin.mapped_engine.cli import (
        cmd_design_point,
        cmd_off_design,
        cmd_envelope,
        cmd_pycycle,
    )

    if args.mapped_command == 'design-point':
        return cmd_design_point(args)
    elif args.mapped_command == 'off-design':
        return cmd_off_design(args)
    elif args.mapped_command == 'envelope':
        return cmd_envelope(args)
    elif args.mapped_command == 'pycycle':
        return cmd_pycycle(args)
    else:
        print(f"Unknown mapped subcommand: {args.mapped_command}")
        return 1


if __name__ == '__main__':
    sys.exit(main())