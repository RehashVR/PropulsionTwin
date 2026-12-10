"""Command-line interface for Phase 12 engine operability and control.

Commands:
  limits        - print documented operating limits with provenance
  evaluate      - single operating point at (altitude, mach, throttle)
  thrust        - requested-net-thrust tracking
  schedule      - throttle-schedule sweep at one flight condition
  envelope      - full operability envelope (JSON + CSV)
  pycycle       - pyCycle comparison note (documented limitations)

All commands run real calculations through the mapped engine.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..mapped_engine import (
    DesignPointEngine, FlightConditions, T4Schedule,
    load_pycycle_map, OffDesignEngine,
)
from .limits import default_limits
from .control import (
    ThrottleSchedule, default_throttle_schedule, map_throttle_to_t4,
)
from .thrust_tracking import track_requested_thrust
from .envelope import generate_operability_envelope
from .persistence import save_operability_results
from .reporting import format_operability_summary


def _build_design_result(altitude_m: float, mach: float):
    fc = FlightConditions(altitude_m=altitude_m, mach=mach)
    engine = DesignPointEngine(
        flight_conditions=fc,
        pr_compressor=13.5,
        t3_target_K=1600.0,
        eta_c=0.85,
        eta_t=0.86,
        eta_mech=0.99,
        nozzle_type='convergent',
        W_air_guess_kg_s=20.0,
        N_guess_rpm=10000.0,
    )
    return engine.solve()


def _load_maps():
    comp_map = load_pycycle_map('HPCMap')
    turb_map = load_pycycle_map('HPTMap')
    return comp_map, turb_map


def _build_limits(design, comp_map, turb_map):
    return default_limits(
        comp_map, turb_map,
        design.compressor_design.as_dict(),
        design.turbine_design.as_dict(),
        design.t3_target_K,
    )


def cmd_limits(args: argparse.Namespace) -> int:
    design = _build_design_result(0.0, 0.0)
    comp_map, turb_map = _load_maps()
    limits = _build_limits(design, comp_map, turb_map)
    print(json.dumps(limits.as_dict(), indent=2))
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    design = _build_design_result(args.altitude, args.mach)
    comp_map, turb_map = _load_maps()
    limits = _build_limits(design, comp_map, turb_map)
    schedule = default_throttle_schedule(design.t3_target_K)
    t4_K = map_throttle_to_t4(args.throttle, schedule, design.t3_target_K)
    t4_sched = T4Schedule(t4_design_K=t4_K)
    off_engine = OffDesignEngine(design, t4_sched)
    try:
        result = off_engine.solve(
            altitude_m=args.altitude, mach=args.mach,
            W_air_guess_kg_s=20.0, N_guess_rpm=10000.0,
        )
    except ValueError as exc:
        print(json.dumps({
            'altitude_m': args.altitude, 'mach': args.mach,
            'throttle': args.throttle, 't4_setpoint_K': t4_K,
            'feasible': False, 'error': str(exc),
        }, indent=2))
        return 1
    from .constraints import evaluate_constraints
    report = evaluate_constraints(
        result, limits, t4_K,
        comp_scalars=design.compressor_design.as_dict(),
        turb_scalars=design.turbine_design.as_dict(),
    )
    print(json.dumps({
        'altitude_m': args.altitude, 'mach': args.mach,
        'throttle': args.throttle, 't4_setpoint_K': t4_K,
        'feasible': report.all_ok,
        'F_net_N': result.F_net_N,
        'TSFC_kg_N_s': result.TSFC_kg_N_s,
        'W_air_kg_s': result.W_air_kg_s,
        'N_rpm': result.N_rpm,
        'pr_compressor': result.compressor_off_design.PR,
        'pr_turbine': result.pr_turbine,
        'shaft_power_residual_W': result.shaft_power_residual_W,
        'nozzle_mass_flow_residual_kg_s': getattr(result, 'nozzle_mass_flow_residual', None),
        'map_boundary_status': result.map_boundary_status,
        'constraint_report': report.as_dict(),
    }, indent=2))
    return 0 if report.all_ok else 1


def cmd_thrust(args: argparse.Namespace) -> int:
    design = _build_design_result(args.altitude, args.mach)
    comp_map, turb_map = _load_maps()
    limits = _build_limits(design, comp_map, turb_map)
    schedule = default_throttle_schedule(design.t3_target_K)
    result = track_requested_thrust(
        args.altitude, args.mach, args.thrust, design, limits, schedule,
        thrust_tol_N=args.tol,
    )
    print(json.dumps(result.as_dict(), indent=2))
    return 0 if result.feasible else 1


def cmd_schedule(args: argparse.Namespace) -> int:
    design = _build_design_result(args.altitude, args.mach)
    schedule = default_throttle_schedule(design.t3_target_K)
    rows = []
    for t in [i / 10.0 for i in range(0, 11)]:
        t4_K = map_throttle_to_t4(t, schedule, design.t3_target_K)
        t4_sched = T4Schedule(t4_design_K=t4_K)
        off_engine = OffDesignEngine(design, t4_sched)
        try:
            r = off_engine.solve(
                altitude_m=args.altitude, mach=args.mach,
                W_air_guess_kg_s=20.0, N_guess_rpm=10000.0,
            )
            rows.append({
                'throttle': t, 't4_setpoint_K': t4_K,
                'F_net_N': r.F_net_N, 'TSFC_kg_N_s': r.TSFC_kg_N_s,
                'W_air_kg_s': r.W_air_kg_s, 'N_rpm': r.N_rpm,
                'feasible': r.converged and r.map_boundary_status == 'within',
            })
        except ValueError as exc:
            rows.append({
                'throttle': t, 't4_setpoint_K': t4_K,
                'feasible': False, 'error': str(exc),
            })
    print(json.dumps({
        'altitude_m': args.altitude, 'mach': args.mach,
        'schedule': rows,
    }, indent=2))
    return 0


def cmd_envelope(args: argparse.Namespace) -> int:
    design = _build_design_result(0.0, 0.0)
    comp_map, turb_map = _load_maps()
    limits = _build_limits(design, comp_map, turb_map)
    schedule = default_throttle_schedule(design.t3_target_K)
    altitudes = [float(a) for a in args.altitudes.split(',')]
    machs = [float(m) for m in args.machs.split(',')]
    throttles = [i / 10.0 for i in range(0, 11)]
    envelope = generate_operability_envelope(
        design, limits, altitudes, machs, throttles, schedule,
    )
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    save_operability_results(
        envelope, out / 'operability_envelope.json', out / 'operability_envelope.csv',
    )
    print(format_operability_summary(envelope))
    print(f'\nSaved: {out / "operability_envelope.json"}')
    print(f'Saved: {out / "operability_envelope.csv"}')
    return 0


def cmd_pycycle(args: argparse.Namespace) -> int:
    print(json.dumps({
        'note': (
            'pyCycle comparison requires a separately-installed pyCycle with '
            'map coverage compatible with HPCMap/HPTMap. See the Phase 11 '
            'closure report for the documented pyCycle off-design '
            'limitation: the NCP01 corrected-flow ceiling (~3245-3331 lbm/s '
            'on the physical branch at 5 km/10 km) is below the required '
            'flow, so pyCycle Newton diverges out of the map domain for '
            'those conditions; PropulsionTwin converges via HPCMap.'
        ),
    }, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='propulsiontwin-operability',
        description='Phase 12: Engine operability, fuel control, thrust scheduling',
    )
    sub = parser.add_subparsers(dest='command', required=True)

    p_limits = sub.add_parser('limits', help='print operating limits with provenance')
    p_limits.set_defaults(func=cmd_limits)

    p_eval = sub.add_parser('evaluate', help='single operating point at throttle')
    p_eval.add_argument('--altitude', type=float, default=0.0)
    p_eval.add_argument('--mach', type=float, default=0.0)
    p_eval.add_argument('--throttle', type=float, default=1.0)
    p_eval.set_defaults(func=cmd_evaluate)

    p_thrust = sub.add_parser('thrust', help='requested-net-thrust tracking')
    p_thrust.add_argument('--altitude', type=float, default=0.0)
    p_thrust.add_argument('--mach', type=float, default=0.0)
    p_thrust.add_argument('--thrust', type=float, required=True)
    p_thrust.add_argument('--tol', type=float, default=50.0)
    p_thrust.set_defaults(func=cmd_thrust)

    p_sched = sub.add_parser('schedule', help='throttle schedule sweep')
    p_sched.add_argument('--altitude', type=float, default=0.0)
    p_sched.add_argument('--mach', type=float, default=0.0)
    p_sched.set_defaults(func=cmd_schedule)

    p_env = sub.add_parser('envelope', help='full operability envelope')
    p_env.add_argument('--altitudes', default='0,5000,10000,15000')
    p_env.add_argument('--machs', default='0.0,0.4,0.8')
    p_env.add_argument('--output-dir', default='results/operability')
    p_env.set_defaults(func=cmd_envelope)

    p_pyc = sub.add_parser('pycycle', help='pyCycle comparison note')
    p_pyc.set_defaults(func=cmd_pycycle)

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
