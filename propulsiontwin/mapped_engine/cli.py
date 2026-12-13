"""Phase 11 command-line interface for mapped-cycle turbojet analysis.

Commands:
  design-point   - Run design-point calibration
  off-design     - Run single off-design evaluation
  envelope       - Run full performance-envelope evaluation
  pycycle        - Run pyCycle cross-validation
"""

from __future__ import annotations

import argparse
import sys
import json
import time
from pathlib import Path
from typing import Any, Dict

from .atmosphere import FlightConditions, ISAAtmosphere
from .design_point import DesignPointEngine, DesignPointResult
from .off_design import OffDesignEngine, T4Schedule
from .envelope import PerformanceEnvelope
from .map_data import load_pycycle_map, MapProvenance, save_provenance
from .corrected_vars import corrected_flow, corrected_speed, T_STD_K, P_STD_PA

K_TO_DEGR = 9.0 / 5.0
N_TO_LBF = 1.0 / 4.4482216152605
LBF_TO_N = 4.4482216152605
KG_S_TO_LBM_S = 2.20462262185
HP_TO_W = 745.699872


def create_parser() -> argparse.ArgumentParser:
    """Create the argument parser for the mapped-engine CLI."""
    parser = argparse.ArgumentParser(
        prog='propulsiontwin-mapped',
        description='Phase 11: Map-based turbojet performance analysis',
    )
    subparsers = parser.add_subparsers(dest='command', required=True, help='Subcommand')

    # Common design-point arguments
    def add_design_args(p):
        p.add_argument('--mach', type=float, default=0.0, help='Flight Mach number')
        p.add_argument('--altitude', type=float, default=0.0, help='Altitude [m]')
        p.add_argument('--pr-compressor', type=float, default=13.5, help='Compressor pressure ratio')
        p.add_argument('--t3-target', type=float, default=1600.0, help='Turbine inlet temperature [K]')
        p.add_argument('--eta-c', type=float, default=0.85, help='Compressor efficiency')
        p.add_argument('--eta-t', type=float, default=0.86, help='Turbine efficiency')
        p.add_argument('--eta-mech', type=float, default=0.99, help='Shaft mechanical efficiency')
        p.add_argument('--w-air', type=float, default=20.0, help='Design air mass flow [kg/s]')
        p.add_argument('--N', type=float, default=10000.0, help='Design shaft speed [rpm]')
        p.add_argument('--nozzle-type', choices=['convergent', 'convergent_divergent'],
                       default='convergent', help='Nozzle type')
        p.add_argument('--output', type=Path, default=None, help='Output JSON file path')

    # --- design-point subcommand ---
    p_design = subparsers.add_parser('design-point', help='Design-point calibration')
    add_design_args(p_design)
    p_design.add_argument('--save-maps', action='store_true', help='Save map provenance metadata')

    # --- off-design subcommand ---
    p_off = subparsers.add_parser('off-design', help='Single off-design evaluation')
    p_off.add_argument('--mach', type=float, default=0.8, help='Flight Mach number')
    p_off.add_argument('--altitude', type=float, default=10000.0, help='Altitude [m]')
    p_off.add_argument('--t4-override', type=float, default=None,
                       help='Override T4 [K] (default: use design T4)')
    p_off.add_argument('--w-air-guess', type=float, default=None, help='Initial mass flow guess [kg/s]')
    p_off.add_argument('--N-guess', type=float, default=None, help='Initial shaft speed guess [rpm]')
    p_off.add_argument('--design-result', type=Path, default=None,
                       help='Path to saved design-point result JSON (required for off-design)')
    p_off.add_argument('--output', type=Path, default=None, help='Output JSON file path')

    # --- envelope subcommand ---
    p_env = subparsers.add_parser('envelope', help='Performance-envelope evaluation')
    add_design_args(p_env)
    p_env.add_argument('--altitudes', type=str, default='0,5000,10000,15000,20000',
                       help='Comma-separated altitudes [m]')
    p_env.add_argument('--machs', type=str, default='0.0,0.4,0.8,1.0',
                       help='Comma-separated Mach numbers')
    p_env.add_argument('--output-json', type=Path, default=None, help='Output JSON file path')
    p_env.add_argument('--output-csv', type=Path, default=None, help='Output CSV file path')

    # --- pycycle subcommand ---
    p_pyc = subparsers.add_parser('pycycle', help='pyCycle cross-validation')
    p_pyc.add_argument('--mach', type=float, default=0.0, help='Flight Mach number')
    p_pyc.add_argument('--altitude', type=float, default=0.0, help='Altitude [m]')
    p_pyc.add_argument('--pr-compressor', type=float, default=13.5, help='Compressor pressure ratio')
    p_pyc.add_argument('--t3-target', type=float, default=1600.0, help='Turbine inlet temperature [K]')
    p_pyc.add_argument('--eta-c', type=float, default=0.85, help='Compressor efficiency')
    p_pyc.add_argument('--eta-t', type=float, default=0.86, help='Turbine efficiency')
    p_pyc.add_argument('--output', type=Path, default=None, help='Output JSON file path')

    return parser


# ---------------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------------

def cmd_design_point(args: argparse.Namespace) -> int:
    """Run design-point calibration."""
    fc = FlightConditions(altitude_m=args.altitude, mach=args.mach)

    engine = DesignPointEngine(
        flight_conditions=fc,
        pr_compressor=args.pr_compressor,
        t3_target_K=args.t3_target,
        eta_c=args.eta_c,
        eta_t=args.eta_t,
        eta_mech=args.eta_mech,
        nozzle_type=args.nozzle_type,
        W_air_guess_kg_s=args.w_air,
        N_guess_rpm=args.N,
    )

    result = engine.solve()

    print(f"\n{'='*70}")
    print("DESIGN-POINT CALIBRATION RESULTS")
    print(f"{'='*70}")
    print(f"Flight: Mach {args.mach}, Alt {args.altitude} m")
    print(f"Design: PR_c={args.pr_compressor}, T3={args.t3_target} K, eta_c={args.eta_c}, eta_t={args.eta_t}")
    print(f"")
    print(f"Mass flow:     {result.W_air_kg_s:.4f} kg/s")
    print(f"Shaft speed:   {result.N_design_rpm:.1f} rpm")
    print(f"Turbine PR:    {result.pr_turbine:.4f} (from shaft balance)")
    print(f"FAR:           {result.FAR:.6f}")
    print(f"")
    print(f"Shaft power:   Comp={result.W_compressor_W/1e6:.3f} MW, Turb={result.W_turbine_W/1e6:.3f} MW")
    print(f"Shaft residual: {result.shaft_power_residual_W:.1f} W")
    print(f"")
    print(f"Stations:")
    print(f"  Tt1={result.T1_K:.1f} K, Pt1={result.P1_Pa/1000:.1f} kPa")
    print(f"  Tt2={result.T2_K:.1f} K, Pt2={result.P2_Pa/1000:.1f} kPa")
    print(f"  Tt3={result.T3_K:.1f} K, Pt3={result.P3_Pa/1000:.1f} kPa")
    print(f"  Tt4={result.T4_K:.1f} K, Pt4={result.P4_Pa/1000:.1f} kPa")
    print(f"  Tt8={result.T_exit_K:.1f} K, Pt8={result.P_exit_Pa/1000:.1f} kPa")
    print(f"")
    print(f"Thrust:  Fg={result.F_gross_N:.1f} N, Fn={result.F_net_N:.1f} N")
    print(f"         Ram drag={result.F_ram_drag_N:.1f} N, Pressure={result.F_pressure_N:.1f} N")
    print(f"TSFC: {result.TSFC_kg_N_s:.2e} kg/N-s")
    print(f"Nozzle throat area: {result.nozzle_design.A_throat_m2*1e4:.4f} cm^2")
    print(f"{'='*70}")

    if args.output:
        with open(args.output, 'w') as f:
            json.dump(result.as_dict(), f, indent=2)
        print(f"\nSaved design-point result to {args.output}")

    if args.save_maps:
        prov_dir = Path('results/off_design/map_provenance')
        prov_dir.mkdir(parents=True, exist_ok=True)
        save_provenance(result.compressor_design.provenance,
                        prov_dir / 'compressor_map_provenance.json')
        save_provenance(result.turbine_design.provenance,
                        prov_dir / 'turbine_map_provenance.json')
        print(f"Saved map provenance to {prov_dir}")

    return 0


def cmd_off_design(args: argparse.Namespace) -> int:
    """Run single off-design evaluation."""
    # Load design result
    if args.design_result is None:
        print("Error: --design-result is required for off-design mode.", file=sys.stderr)
        return 1

    with open(args.design_result) as f:
        design_dict = json.load(f)

    # Reconstruct DesignPointResult from dict
    # We need to rebuild the object hierarchy. For simplicity, we'll
    # create a minimal DesignPointResult from the saved dict.
    from .design_point import DesignPointResult
    from .atmosphere import FlightConditions

    fc_dict = design_dict['flight_conditions']
    fc = FlightConditions(
        altitude_m=fc_dict['altitude_m'],
        mach=fc_dict['mach'],
        inlet_recovery=fc_dict.get('inlet_recovery', 1.0),
    )

    # Reconstruct nozzle design result
    from .nozzle_compat import NozzleDesignResult
    nd = design_dict['nozzle_design']
    nozzle_design = NozzleDesignResult(
        nozzle_type=nd['nozzle_type'],
        gamma=nd['gamma'],
        R=nd['R'],
        A_throat_m2=nd['A_throat_m2'],
        A_exit_m2=nd['A_exit_m2'],
        epsilon=nd['epsilon'],
        T_exit_K=nd['T_exit_K'],
        P_exit_Pa=nd['P_exit_Pa'],
        V_exit_ms=nd['V_exit_ms'],
        M_exit=nd['M_exit'],
        rho_exit_kgm3=nd['rho_exit_kgm3'],
        m_dot_gas_kg_s=nd['m_dot_gas_kg_s'],
        choked=nd['choked'],
    )

    # Reconstruct map design results
    from .compressor_map import CompressorDesignResult
    from .turbine_map import TurbineDesignResult
    from .map_data import MapProvenance

    cd = design_dict['compressor_design']
    comp_prov = MapProvenance(**cd['provenance'])
    comp_design = CompressorDesignResult(
        Nc=cd['Nc'], Wc=cd['Wc'], PR=cd['PR'], eff=cd['eff'],
        PRmap=cd['PRmap'], effMap=cd['effMap'], WcMap=cd['WcMap'], NcMap=cd['NcMap'],
        s_Nc=cd['s_Nc'], s_PR=cd['s_PR'], s_eff=cd['s_eff'], s_Wc=cd['s_Wc'],
        provenance=comp_prov,
    )

    td = design_dict['turbine_design']
    turb_prov = MapProvenance(**td['provenance'])
    turb_design = TurbineDesignResult(
        Np=td['Np'], Wp=td['Wp'], PR=td['PR'], eff=td['eff'],
        PRmap=td['PRmap'], effMap=td['effMap'], WpMap=td['WpMap'], NpMap=td['NpMap'],
        s_Np=td['s_Np'], s_PR=td['s_PR'], s_eff=td['s_eff'], s_Wp=td['s_Wp'],
        provenance=turb_prov,
    )

    result = DesignPointResult(
        flight_conditions=fc,
        pr_compressor=design_dict['pr_compressor'],
        t3_target_K=design_dict['t3_target_K'],
        eta_c=design_dict['eta_c'],
        eta_t=design_dict['eta_t'],
        eta_comb=design_dict['eta_comb'],
        eta_mech=design_dict['eta_mech'],
        nozzle_type=design_dict['nozzle_type'],
        W_air_kg_s=design_dict['W_air_kg_s'],
        N_design_rpm=design_dict['N_design_rpm'],
        T0_K=design_dict['T0_K'], P0_Pa=design_dict['P0_Pa'],
        T1_K=design_dict['T1_K'], P1_Pa=design_dict['P1_Pa'],
        T2_K=design_dict['T2_K'], P2_Pa=design_dict['P2_Pa'],
        T3_K=design_dict['T3_K'], P3_Pa=design_dict['P3_Pa'],
        T4_K=design_dict['T4_K'], P4_Pa=design_dict['P4_Pa'],
        T5_K=design_dict['T5_K'], P5_Pa=design_dict['P5_Pa'],
        T_exit_K=design_dict['T_exit_K'], P_exit_Pa=design_dict['P_exit_Pa'],
        V_exit_ms=design_dict['V_exit_ms'], M_exit=design_dict['M_exit'],
        FAR=design_dict['FAR'], W_fuel_kg_s=design_dict['W_fuel_kg_s'],
        W_gas_kg_s=design_dict['W_gas_kg_s'],
        compressor_design=comp_design,
        turbine_design=turb_design,
        pr_turbine=design_dict['pr_turbine'],
        W_compressor_W=design_dict['W_compressor_W'],
        W_turbine_W=design_dict['W_turbine_W'],
        shaft_power_residual_W=design_dict['shaft_power_residual_W'],
        nozzle_design=nozzle_design,
        F_gross_N=design_dict['F_gross_N'],
        F_ram_drag_N=design_dict['F_ram_drag_N'],
        F_pressure_N=design_dict['F_pressure_N'],
        F_net_N=design_dict['F_net_N'],
        TSFC_kg_N_s=design_dict['TSFC_kg_N_s'],
        specific_thrust_N_kg_s=design_dict['specific_thrust_N_kg_s'],
    )

    # T4 schedule
    t4_override_K = args.t4_override
    def t4_schedule_fn(alt, mach):
        return t4_override_K if t4_override_K is not None else result.t3_target_K

    t4_schedule = T4Schedule(t4_design_K=result.t3_target_K, t4_override=t4_schedule_fn)

    engine = OffDesignEngine(result, t4_schedule)

    off_result = engine.solve(
        altitude_m=args.altitude,
        mach=args.mach,
        W_air_guess_kg_s=args.w_air_guess,
        N_guess_rpm=args.N_guess,
    )

    print(f"\n{'='*70}")
    print("OFF-DESIGN PREDICTION RESULTS")
    print(f"{'='*70}")
    print(f"Flight: Mach {args.mach}, Alt {args.altitude} m")
    print(f"T4 schedule: {off_result.t4_K:.1f} K")
    print(f"")
    print(f"Solved: W_air={off_result.W_air_kg_s:.4f} kg/s, N={off_result.N_rpm:.1f} rpm")
    print(f"FAR={off_result.FAR:.6f}, W_fuel={off_result.W_fuel_kg_s:.4f} kg/s")
    print(f"")
    print(f"Shaft power: Comp={off_result.W_compressor_W/1e6:.3f} MW, Turb={off_result.W_turbine_W/1e6:.3f} MW")
    print(f"Shaft residual: {off_result.shaft_power_residual_W:.1f} W ({off_result.shaft_power_residual_pct:.4f}%)")
    print(f"")
    print(f"Stations:")
    print(f"  Tt2={off_result.T2_K:.1f} K, Pt2={off_result.P2_Pa/1000:.1f} kPa")
    print(f"  Tt3={off_result.T3_K:.1f} K, Pt3={off_result.P3_Pa/1000:.1f} kPa")
    print(f"  Tt4={off_result.T4_K_out:.1f} K, Pt4={off_result.P4_Pa/1000:.1f} kPa")
    print(f"  Tt8={off_result.T_exit_K:.1f} K, Pt8={off_result.P_exit_Pa/1000:.1f} kPa")
    print(f"")
    print(f"Thrust:  Fg={off_result.F_gross_N:.1f} N, Fn={off_result.F_net_N:.1f} N (PREDICTED)")
    print(f"         Ram drag={off_result.F_ram_drag_N:.1f} N, Pressure={off_result.F_pressure_N:.1f} N")
    print(f"TSFC: {off_result.TSFC_kg_N_s:.2e} kg/N-s")
    print(f"")
    print(f"Converged: {off_result.converged}, Iterations: {off_result.iterations}")
    print(f"Map boundary: {off_result.map_boundary_status}")
    if off_result.warnings:
        print(f"Warnings: {off_result.warnings}")
    print(f"{'='*70}")

    if args.output:
        with open(args.output, 'w') as f:
            json.dump(off_result.as_dict(), f, indent=2)
        print(f"\nSaved off-design result to {args.output}")

    return 0


def cmd_envelope(args: argparse.Namespace) -> int:
    """Run performance-envelope evaluation."""
    fc = FlightConditions(altitude_m=args.altitude, mach=args.mach)

    engine = DesignPointEngine(
        flight_conditions=fc,
        pr_compressor=args.pr_compressor,
        t3_target_K=args.t3_target,
        eta_c=args.eta_c,
        eta_t=args.eta_t,
        eta_mech=args.eta_mech,
        nozzle_type=args.nozzle_type,
        W_air_guess_kg_s=args.w_air,
        N_guess_rpm=args.N,
    )

    design_result = engine.solve()

    altitudes = [float(a.strip()) for a in args.altitudes.split(',')]
    machs = [float(m.strip()) for m in args.machs.split(',')]

    t4_schedule = T4Schedule(t4_design_K=args.t3_target)

    envelope = PerformanceEnvelope(design_result, t4_schedule, altitudes, machs)
    points = envelope.generate()

    n_feasible = len(envelope.feasible_points)
    n_infeasible = len(envelope.infeasible_points)

    print(f"\n{'='*70}")
    print("PERFORMANCE ENVELOPE RESULTS")
    print(f"{'='*70}")
    print(f"Design: W_air={design_result.W_air_kg_s:.3f} kg/s, N={design_result.N_design_rpm:.1f} rpm")
    print(f"T4={design_result.t3_target_K} K, PR_c={args.pr_compressor}")
    print(f"Grid: {len(altitudes)} altitudes x {len(machs)} Machs = {len(points)} points")
    print(f"Feasible: {n_feasible}, Infeasible: {n_infeasible}")
    print(f"")
    print(f"{'Alt [m]':>8} {'Mach':>6} {'F_net [N]':>12} {'TSFC':>12} {'W_air [kg/s]':>12} {'N [rpm]':>10} {'Feasible':>9}")
    print(f"{'-'*75}")
    for p in points:
        if p.result is not None and p.feasible:
            r = p.result
            print(f"{p.altitude_m:>8.0f} {p.mach:>6.2f} {r.F_net_N:>12.1f} {r.TSFC_kg_N_s:>12.2e} {r.W_air_kg_s:>12.3f} {r.N_rpm:>10.1f} {'Yes':>9}")
        else:
            print(f"{p.altitude_m:>8.0f} {p.mach:>6.2f} {'N/A':>12} {'N/A':>12} {'N/A':>12} {'N/A':>10} {'No':>9}")
    print(f"{'='*70}")

    if args.output_json:
        envelope.save_json(args.output_json)
        print(f"\nSaved envelope JSON to {args.output_json}")
    if args.output_csv:
        envelope.save_csv(args.output_csv)
        print(f"Saved envelope CSV to {args.output_csv}")

    return 0


def cmd_pycycle(args: argparse.Namespace) -> int:
    """Run pyCycle cross-validation (design point).

    Requires openmdao and om-pycycle. If either is absent, the user
    is informed with a clear, actionable error message.
    """
    try:
        from .pycycle_comparison import run_pycycle_design, compare_design_point, save_comparison
    except ImportError as e:
        print(f"Error: pyCycle cross-validation requires the 'integration' optional dependency.")
        print(f"Install with (repository contributor): uv sync --group integration")
        print(f"Install with (installed-package user):")
        print(f'  python -m pip install "openmdao==3.45.2"')
        print(f'  python -m pip install "om-pycycle @ git+https://github.com/OpenMDAO/pyCycle@ee7e16126a7a54b5fe35292c53b7eb4e9572620b"')
        print(f"Underlying error: {e}")
        return 1

    alt_ft = args.altitude / 0.3048  # Convert m to ft
    t4_degR = args.t3_target * K_TO_DEGR

    # PropulsionTwin design point
    fc = FlightConditions(altitude_m=args.altitude, mach=args.mach)
    pt_engine = DesignPointEngine(
        flight_conditions=fc,
        pr_compressor=args.pr_compressor,
        t3_target_K=args.t3_target,
        eta_c=args.eta_c,
        eta_t=args.eta_t,
        nozzle_type='convergent',
        W_air_guess_kg_s=20.0,
        N_guess_rpm=10000.0,
    )
    pt_result = pt_engine.solve()

    # pyCycle design point
    pyc_result = run_pycycle_design(
        mach=args.mach,
        alt_ft=alt_ft,
        comp_pr=args.pr_compressor,
        comp_eff=args.eta_c,
        turb_eff=args.eta_t,
        t4_target_degR=t4_degR,
        fn_target_lbf=pt_result.F_net_N * N_TO_LBF,
        w_guess_lbm_s=pt_result.W_air_kg_s * KG_S_TO_LBM_S,
        turb_pr_guess=pt_result.pr_turbine,
        nmech_guess_rpm=pt_result.N_design_rpm,
        far_guess=pt_result.FAR,
    )

    # Compare
    comparison = compare_design_point(pt_result, pyc_result)

    print(f"\n{'='*70}")
    print("PYCYCLE DESIGN-POINT CROSS-VALIDATION")
    print(f"{'='*70}")
    print(f"pyCycle v4.4.1-dev (ee7e1612) + OpenMDAO 3.45.2")
    print(f"TABULAR thermodynamics (AIR_JETA_TAB_SPEC)")
    print(f"")
    print(f"{'Quantity':<28} {'PropulsionTwin':>16} {'pyCycle':>16} {'Diff %':>10}")
    print(f"{'-'*70}")
    for key in sorted(comparison.rel_diff.keys()):
        pt_val = comparison.pt[key]
        pyc_val = comparison.pyc[key]
        diff = comparison.rel_diff[key]
        # Format key for display
        label = key.replace('_', ' ').title()
        print(f"{label:<28} {pt_val:>16.4f} {pyc_val:>16.4f} {diff:>9.2f}%")
    print(f"{'='*70}")

    # Shaft balance
    print(f"\nShaft power balance:")
    print(f"  PropulsionTwin residual: {pt_result.shaft_power_residual_W:.1f} W")
    print(f"  pyCycle net shaft power: {pyc_result.shaft_pwr_net_hp*HP_TO_W:.1f} W")

    if args.output:
        save_comparison(comparison, args.output)
        print(f"\nSaved comparison to {args.output}")

    return 0


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv=None):
    parser = create_parser()
    args = parser.parse_args(argv)

    if args.command == 'design-point':
        return cmd_design_point(args)
    elif args.command == 'off-design':
        return cmd_off_design(args)
    elif args.command == 'envelope':
        return cmd_envelope(args)
    elif args.command == 'pycycle':
        return cmd_pycycle(args)
    else:
        parser.print_help()
        return 1


if __name__ == '__main__':
    sys.exit(main())