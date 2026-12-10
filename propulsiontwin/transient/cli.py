"""Phase 13 command-line interface for transient turbojet simulation."""

from __future__ import annotations

import argparse
import sys
import json
import time
from pathlib import Path
from typing import Any, Dict

import numpy as np

from propulsiontwin.mapped_engine import (
    DesignPointResult, FlightConditions, DesignPointEngine,
)
from propulsiontwin.mapped_engine.map_data import load_pycycle_map
from propulsiontwin.operability import (
    default_limits, default_throttle_schedule,
)
from propulsiontwin.transient.transient_config import (
    TransientConfig, SpoolConfig, ActuatorConfig, ThrottleCommand,
    SimulationConfig, ThrottleCommandType,
)
from propulsiontwin.transient.simulation import (
    TransientSimulation, run_acceleration, run_deceleration, run_throttle_ramp,
)
from propulsiontwin.transient.persistence import save_transient_results, save_simulation_config
from propulsiontwin.transient.reporting import format_transient_summary, create_transient_plots, save_transient_plots_json


def create_parser() -> argparse.ArgumentParser:
    """Create the argument parser for the transient CLI."""
    parser = argparse.ArgumentParser(
        prog='propulsiontwin-transient',
        description='Phase 13: Transient turbojet engine dynamics simulation',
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
        p.add_argument('--design-result', type=Path, default=None,
                       help='Path to saved design-point result JSON (required)')
    
    def add_transient_args(p):
        p.add_argument('--J', type=float, default=0.5, help='Spool polar moment of inertia [kg·m²]')
        p.add_argument('--J-provenance', type=str, default='illustrative',
                       choices=['engine_spec', 'scaled_estimate', 'illustrative'],
                       help='Provenance of inertia value')
        p.add_argument('--actuator-tau', type=float, default=0.1, help='Actuator time constant [s]')
        p.add_argument('--actuator-rate-limit', type=float, default=5.0,
                       help='Fuel flow rate limit [kg/s²]')
        p.add_argument('--t-end', type=float, default=10.0, help='Simulation end time [s]')
        p.add_argument('--dt-max', type=float, default=0.01, help='Max integration step [s]')
        p.add_argument('--rtol', type=float, default=1e-6, help='Relative tolerance')
        p.add_argument('--atol', type=float, default=1e-9, help='Absolute tolerance')
        p.add_argument('--method', choices=['RK45', 'DOP853', 'Radau', 'BDF', 'LSODA'],
                       default='RK45', help='Integration method')
        p.add_argument('--output-json', type=Path, default=None, help='Output JSON file path')
        p.add_argument('--output-csv', type=Path, default=None, help='Output CSV file path')
        p.add_argument('--output-plots', type=Path, default=None, help='Output plots directory')
        p.add_argument('--config-output', type=Path, default=None, help='Save config JSON')
    
    # --- acceleration subcommand ---
    p_accel = subparsers.add_parser('acceleration', help='Run acceleration transient')
    add_design_args(p_accel)
    add_transient_args(p_accel)
    p_accel.add_argument('--throttle-initial', type=float, default=0.3, help='Initial throttle [0-1]')
    p_accel.add_argument('--throttle-final', type=float, default=1.0, help='Final throttle [0-1]')
    p_accel.add_argument('--t-step', type=float, default=0.0, help='Step time [s]')
    
    # --- deceleration subcommand ---
    p_decel = subparsers.add_parser('deceleration', help='Run deceleration transient')
    add_design_args(p_decel)
    add_transient_args(p_decel)
    p_decel.add_argument('--throttle-initial', type=float, default=1.0, help='Initial throttle [0-1]')
    p_decel.add_argument('--throttle-final', type=float, default=0.3, help='Final throttle [0-1]')
    p_decel.add_argument('--t-step', type=float, default=0.0, help='Step time [s]')
    
    # --- throttle-ramp subcommand ---
    p_ramp = subparsers.add_parser('throttle-ramp', help='Run throttle ramp transient')
    add_design_args(p_ramp)
    add_transient_args(p_ramp)
    p_ramp.add_argument('--throttle-initial', type=float, default=0.0, help='Initial throttle [0-1]')
    p_ramp.add_argument('--throttle-final', type=float, default=1.0, help='Final throttle [0-1]')
    p_ramp.add_argument('--t-ramp-start', type=float, default=0.0, help='Ramp start time [s]')
    p_ramp.add_argument('--t-ramp-end', type=float, default=5.0, help='Ramp end time [s]')
    
    # --- config subcommand ---
    p_config = subparsers.add_parser('config', help='Inspect transient configuration')
    add_design_args(p_config)
    add_transient_args(p_config)
    p_config.add_argument('--throttle-type', choices=['step', 'ramp', 'piecewise', 'custom'],
                          default='step', help='Throttle command type')
    p_config.add_argument('--throttle-initial', type=float, default=0.0)
    p_config.add_argument('--throttle-final', type=float, default=1.0)
    p_config.add_argument('--t-step', type=float, default=0.0)
    p_config.add_argument('--t-ramp-start', type=float, default=0.0)
    p_config.add_argument('--t-ramp-end', type=float, default=5.0)
    p_config.add_argument('--segments', type=str, default='',
                          help='Piecewise segments as "t1,throttle1;t2,throttle2;..."')
    
    # --- verify subcommand ---
    p_verify = subparsers.add_parser('verify', help='Run transient verification tests')
    add_design_args(p_verify)
    add_transient_args(p_verify)
    p_verify.add_argument('--test', choices=['energy', 'inertia', 'convergence', 'steady_state', 'all'],
                          default='all', help='Verification test to run')
    
    return parser


def load_design_result(path: Path) -> Any:
    """Load design point result from JSON file."""
    with open(path) as f:
        design_dict = json.load(f)
    
    # Reconstruct DesignPointResult from dict
    from ...mapped_engine import FlightConditions
    from ...mapped_engine.design_point import DesignPointResult
    from ...mapped_engine.nozzle_compat import NozzleDesignResult
    from ...mapped_engine.compressor_map import CompressorDesignResult
    from ...mapped_engine.turbine_map import TurbineDesignResult
    from ...mapped_engine.map_data import MapProvenance
    
    fc_dict = design_dict['flight_conditions']
    fc = FlightConditions(
        altitude_m=fc_dict['altitude_m'],
        mach=fc_dict['mach'],
        inlet_recovery=fc_dict.get('inlet_recovery', 1.0),
    )
    
    # Reconstruct nozzle design result
    from ...mapped_engine.nozzle_compat import NozzleDesignResult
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
    from ...mapped_engine.compressor_map import CompressorDesignResult
    from ...mapped_engine.turbine_map import TurbineDesignResult
    from ...mapped_engine.map_data import MapProvenance
    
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
    
    return result


def cmd_acceleration(args: argparse.Namespace) -> int:
    """Run acceleration transient simulation."""
    # Load design result
    design_result = load_design_result(args.design_result)
    
    # Run simulation
    result = run_acceleration(
        design_result=design_result,
        altitude_m=args.altitude,
        mach=args.mach,
        throttle_initial=args.throttle_initial,
        throttle_final=args.throttle_final,
        t_step_s=args.t_step,
        t_end_s=args.t_end,
        J_kg_m2=args.J,
        eta_mech=args.eta_mech,
        J_provenance=args.J_provenance,
        actuator_tau_s=args.actuator_tau,
        actuator_rate_limit=args.actuator_rate_limit,
        dt_max_s=args.dt_max,
        rtol=args.rtol,
        atol=args.atol,
        method=args.method,
    )
    
    # Print summary
    print(format_transient_summary(result))
    
    # Save results
    if args.output_json:
        from .persistence import save_transient_results
        save_transient_results(result, args.output_json, args.output_csv)
        print(f"\nSaved results to {args.output_json}")
        if args.output_csv:
            print(f"Saved CSV to {args.output_csv}")
    
    if args.config_output:
        from .persistence import save_simulation_config
        config = TransientConfig(
            simulation=SimulationConfig(
                initial_conditions={
                    'throttle': args.throttle_initial,
                    't4_setpoint_K': default_throttle_schedule(
                        load_design_result(args.design_result).t3_target_K
                    )(args.throttle_initial),
                },
                flight_conditions=FlightConditions(altitude_m=args.altitude, mach=args.mach),
                throttle_command=ThrottleCommand(
                    command_type=ThrottleCommandType.STEP,
                    parameters={
                        'throttle_initial': args.throttle_initial,
                        'throttle_final': args.throttle_final,
                        't_step_s': args.t_step,
                    }
                ),
                spool=SpoolConfig(
                    J_kg_m2=args.J,
                    eta_mech=args.eta_mech,
                    J_provenance=args.J_provenance,
                ),
                actuator=ActuatorConfig(
                    tau_s=args.actuator_tau,
                    w_fuel_min_kg_s=0.0,
                    w_fuel_max_kg_s=load_design_result(args.design_result).W_fuel_kg_s * 2.0,
                    dw_fuel_dt_max_kg_s2=args.actuator_rate_limit,
                    dw_fuel_dt_min_kg_s2=-args.actuator_rate_limit,
                ),
                throttle_schedule=default_throttle_schedule(load_design_result(args.design_result).t3_target_K),
                limits=default_limits(
                    load_pycycle_map('HPCMap'),
                    load_pycycle_map('HPTMap'),
                    load_design_result(args.design_result).compressor_design.as_dict(),
                    load_design_result(args.design_result).turbine_design.as_dict(),
                    load_design_result(args.design_result).t3_target_K,
                ),
                design_result=load_design_result(args.design_result),
                t_start_s=0.0,
                t_end_s=args.t_end,
                dt_max_s=args.dt_max,
                rtol=args.rtol,
                atol=args.atol,
                method=args.method,
            ),
        )
        save_simulation_config(config, args.config_output)
        print(f"Saved config to {args.config_output}")
    
    # Generate plots
    if args.output_plots:
        from .reporting import create_transient_plots
        create_transient_plots(result, args.output_plots)
        print(f"Saved plots to {args.output_plots}")
    
    return 0 if result.success else 1


def cmd_deceleration(args: argparse.Namespace) -> int:
    """Run deceleration transient simulation."""
    # Load design result
    design_result = load_design_result(args.design_result)
    
    # Run simulation
    result = run_deceleration(
        design_result=design_result,
        altitude_m=args.altitude,
        mach=args.mach,
        throttle_initial=args.throttle_initial,
        throttle_final=args.throttle_final,
        t_step_s=args.t_step,
        t_end_s=args.t_end,
        J_kg_m2=args.J,
        eta_mech=args.eta_mech,
        J_provenance=args.J_provenance,
        actuator_tau_s=args.actuator_tau,
        actuator_rate_limit=args.actuator_rate_limit,
        dt_max_s=args.dt_max,
        rtol=args.rtol,
        atol=args.atol,
        method=args.method,
    )
    
    # Print summary
    print(format_transient_summary(result))
    
    # Save results
    if args.output_json:
        from .persistence import save_transient_results
        save_transient_results(result, args.output_json, args.output_csv)
        print(f"\nSaved results to {args.output_json}")
        if args.output_csv:
            print(f"Saved CSV to {args.output_csv}")
    
    if args.config_output:
        from .persistence import save_simulation_config
        config = TransientConfig(
            simulation=SimulationConfig(
                initial_conditions={
                    'throttle': args.throttle_initial,
                    't4_setpoint_K': default_throttle_schedule(
                        load_design_result(args.design_result).t3_target_K
                    )(args.throttle_initial),
                },
                flight_conditions=FlightConditions(altitude_m=args.altitude, mach=args.mach),
                throttle_command=ThrottleCommand(
                    command_type=ThrottleCommandType.STEP,
                    parameters={
                        'throttle_initial': args.throttle_initial,
                        'throttle_final': args.throttle_final,
                        't_step_s': args.t_step,
                    }
                ),
                spool=SpoolConfig(
                    J_kg_m2=args.J,
                    eta_mech=args.eta_mech,
                    J_provenance=args.J_provenance,
                ),
                actuator=ActuatorConfig(
                    tau_s=args.actuator_tau,
                    w_fuel_min_kg_s=0.0,
                    w_fuel_max_kg_s=load_design_result(args.design_result).W_fuel_kg_s * 2.0,
                    dw_fuel_dt_max_kg_s2=args.actuator_rate_limit,
                    dw_fuel_dt_min_kg_s2=-args.actuator_rate_limit,
                ),
                throttle_schedule=default_throttle_schedule(load_design_result(args.design_result).t3_target_K),
                limits=default_limits(
                    load_pycycle_map('HPCMap'),
                    load_pycycle_map('HPTMap'),
                    load_design_result(args.design_result).compressor_design.as_dict(),
                    load_design_result(args.design_result).turbine_design.as_dict(),
                    load_design_result(args.design_result).t3_target_K,
                ),
                design_result=load_design_result(args.design_result),
                t_start_s=0.0,
                t_end_s=args.t_end,
                dt_max_s=args.dt_max,
                rtol=args.rtol,
                atol=args.atol,
                method=args.method,
            ),
        )
        save_simulation_config(config, args.config_output)
        print(f"Saved config to {args.config_output}")
    
    if args.output_plots:
        from .reporting import create_transient_plots
        create_transient_plots(result, args.output_plots)
        print(f"Saved plots to {args.output_plots}")
    
    return 0 if result.success else 1


def cmd_throttle_ramp(args: argparse.Namespace) -> int:
    """Run throttle ramp transient simulation."""
    # Load design result
    design_result = load_design_result(args.design_result)
    
    # Run simulation
    result = run_throttle_ramp(
        design_result=design_result,
        altitude_m=args.altitude,
        mach=args.mach,
        throttle_initial=args.throttle_initial,
        throttle_final=args.throttle_final,
        t_ramp_start_s=args.t_ramp_start,
        t_ramp_end_s=args.t_ramp_end,
        t_end_s=args.t_end,
        J_kg_m2=args.J,
        eta_mech=args.eta_mech,
        J_provenance=args.J_provenance,
        actuator_tau_s=args.actuator_tau,
        actuator_rate_limit=args.actuator_rate_limit,
        dt_max_s=args.dt_max,
        rtol=args.rtol,
        atol=args.atol,
        method=args.method,
    )
    
    # Print summary
    print(format_transient_summary(result))
    
    # Save results
    if args.output_json:
        from .persistence import save_transient_results
        save_transient_results(result, args.output_json, args.output_csv)
        print(f"\nSaved results to {args.output_json}")
        if args.output_csv:
            print(f"Saved CSV to {args.output_csv}")
    
    if args.config_output:
        from .persistence import save_simulation_config
        config = TransientConfig(
            simulation=SimulationConfig(
                initial_conditions={
                    'throttle': args.throttle_initial,
                    't4_setpoint_K': default_throttle_schedule(
                        load_design_result(args.design_result).t3_target_K
                    )(args.throttle_initial),
                },
                flight_conditions=FlightConditions(altitude_m=args.altitude, mach=args.mach),
                throttle_command=ThrottleCommand(
                    command_type=ThrottleCommandType.RAMP,
                    parameters={
                        'throttle_initial': args.throttle_initial,
                        'throttle_final': args.throttle_final,
                        't_ramp_start_s': args.t_ramp_start,
                        't_ramp_end_s': args.t_ramp_end,
                    }
                ),
                spool=SpoolConfig(
                    J_kg_m2=args.J,
                    eta_mech=args.eta_mech,
                    J_provenance=args.J_provenance,
                ),
                actuator=ActuatorConfig(
                    tau_s=args.actuator_tau,
                    w_fuel_min_kg_s=0.0,
                    w_fuel_max_kg_s=load_design_result(args.design_result).W_fuel_kg_s * 2.0,
                    dw_fuel_dt_max_kg_s2=args.actuator_rate_limit,
                    dw_fuel_dt_min_kg_s2=-args.actuator_rate_limit,
                ),
                throttle_schedule=default_throttle_schedule(load_design_result(args.design_result).t3_target_K),
                limits=default_limits(
                    load_pycycle_map('HPCMap'),
                    load_pycycle_map('HPTMap'),
                    load_design_result(args.design_result).compressor_design.as_dict(),
                    load_design_result(args.design_result).turbine_design.as_dict(),
                    load_design_result(args.design_result).t3_target_K,
                ),
                design_result=load_design_result(args.design_result),
                t_start_s=0.0,
                t_end_s=args.t_end,
                dt_max_s=args.dt_max,
                rtol=args.rtol,
                atol=args.atol,
                method=args.method,
            ),
        )
        save_simulation_config(config, args.config_output)
        print(f"Saved config to {args.config_output}")
    
    if args.output_plots:
        from .reporting import create_transient_plots
        create_transient_plots(result, args.output_plots)
        print(f"Saved plots to {args.output_plots}")
    
    return 0 if result.success else 1


def cmd_config(args: argparse.Namespace) -> int:
    """Inspect transient configuration."""
    # Load design result
    design_result = load_design_result(args.design_result)
    
    # Create throttle command
    if args.throttle_type == 'step':
        throttle_cmd = ThrottleCommand(
            command_type=ThrottleCommandType.STEP,
            parameters={
                'throttle_initial': args.throttle_initial,
                'throttle_final': args.throttle_final,
                't_step_s': args.t_step,
            }
        )
    elif args.throttle_type == 'ramp':
        throttle_cmd = ThrottleCommand(
            command_type=ThrottleCommandType.RAMP,
            parameters={
                'throttle_initial': args.throttle_initial,
                'throttle_final': args.throttle_final,
                't_ramp_start_s': args.t_ramp_start,
                't_ramp_end_s': args.t_ramp_end,
            }
        )
    elif args.throttle_type == 'piecewise':
        segments = []
        if args.segments:
            for seg in args.segments.split(';'):
                t_str, th_str = seg.split(',')
                segments.append((float(t_str.strip()), float(th_str.strip())))
        throttle_cmd = ThrottleCommand(
            command_type=ThrottleCommandType.PIECEWISE_CONSTANT,
            parameters={'segments': segments}
        )
    else:
        throttle_cmd = ThrottleCommand(
            command_type=ThrottleCommandType.CUSTOM,
            parameters={'func': lambda t: 0.5}
        )
    
    # Create configuration
    config = TransientConfig(
        simulation=SimulationConfig(
            initial_conditions={
                'throttle': args.throttle_initial,
                't4_setpoint_K': default_throttle_schedule(design_result.t3_target_K)(args.throttle_initial),
            },
            flight_conditions=FlightConditions(altitude_m=args.altitude, mach=args.mach),
            throttle_command=throttle_cmd,
            spool=SpoolConfig(
                J_kg_m2=args.J,
                eta_mech=args.eta_mech,
                J_provenance=args.J_provenance,
            ),
            actuator=ActuatorConfig(
                tau_s=args.actuator_tau,
                w_fuel_min_kg_s=0.0,
                w_fuel_max_kg_s=design_result.W_fuel_kg_s * 2.0,
                dw_fuel_dt_max_kg_s2=args.actuator_rate_limit,
                dw_fuel_dt_min_kg_s2=-args.actuator_rate_limit,
            ),
            throttle_schedule=default_throttle_schedule(design_result.t3_target_K),
            limits=default_limits(
                load_pycycle_map('HPCMap'),
                load_pycycle_map('HPTMap'),
                design_result.compressor_design.as_dict(),
                design_result.turbine_design.as_dict(),
                design_result.t3_target_K,
            ),
            design_result=design_result,
            t_start_s=0.0,
            t_end_s=args.t_end,
            dt_max_s=args.dt_max,
            rtol=args.rtol,
            atol=args.atol,
            method=args.method,
        ),
        name=f"config_{args.throttle_type}",
        description=f"Transient config: {args.throttle_type} throttle",
    )
    
    # Print config
    print(json.dumps(config.to_dict(), indent=2))
    
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    """Run transient verification tests."""
    # Load design result
    design_result = load_design_result(args.design_result)
    
    test = args.test
    
    if test in ('energy', 'all'):
        print("Running energy balance verification...")
        # Energy balance test
        result = run_acceleration(
            design_result=design_result,
            altitude_m=args.altitude,
            mach=args.mach,
            throttle_initial=0.3,
            throttle_final=1.0,
            t_end_s=10.0,
            J_kg_m2=args.J,
        )
        if result.energy_balance:
            eb = result.energy_balance
            print(f"  Energy residual: {eb.residual_J:.3f} J ({eb.residual_rel*100:.3f}%)")
            if abs(eb.residual_rel) < 1e-3:
                print("  PASS: Energy balance within 0.1%")
            else:
                print("  FAIL: Energy balance exceeds 0.1%")
    
    if test in ('inertia', 'all'):
        print("Running inertia sensitivity test...")
        # Run with two different inertias
        J1 = args.J
        J2 = args.J * 2.0
        
        result1 = run_acceleration(
            design_result=design_result,
            altitude_m=args.altitude,
            mach=args.mach,
            throttle_initial=0.3,
            throttle_final=1.0,
            t_end_s=10.0,
            J_kg_m2=J1,
        )
        
        result2 = run_acceleration(
            design_result=design_result,
            altitude_m=args.altitude,
            mach=args.mach,
            throttle_initial=0.3,
            throttle_final=1.0,
            t_end_s=10.0,
            J_kg_m2=J2,
        )
        
        if result1.response_metrics and result2.response_metrics:
            m1 = result1.response_metrics
            m2 = result2.response_metrics
            print(f"  J={J1}: rise_time={m1.shaft_speed_rise_time_s:.3f}s, overshoot={m1.shaft_speed_overshoot_pct:.1f}%")
            print(f"  J={J2}: rise_time={m2.shaft_speed_rise_time_s:.3f}s, overshoot={m2.shaft_speed_overshoot_pct:.1f}%")
            
            # Higher inertia should give slower response
            if m1.shaft_speed_rise_time_s and m2.shaft_speed_rise_time_s:
                if m2.shaft_speed_rise_time_s > m1.shaft_speed_rise_time_s:
                    print("  PASS: Higher inertia produces slower response")
                else:
                    print("  FAIL: Inertia sensitivity incorrect")
    
    if test in ('convergence', 'all'):
        print("Running numerical convergence test...")
        # Run with different tolerances
        tol_pairs = [
            (1e-6, 1e-9),
            (1e-8, 1e-11),
            (1e-10, 1e-13),
        ]
        
        results = []
        for rtol, atol in tol_pairs:
            result = run_acceleration(
                design_result=design_result,
                altitude_m=args.altitude,
                mach=args.mach,
                throttle_initial=0.3,
                throttle_final=1.0,
                t_end_s=10.0,
                J_kg_m2=args.J,
                rtol=rtol,
                atol=atol,
            )
            if result.response_metrics:
                results.append((rtol, result.response_metrics.thrust_final_N))
                print(f"  rtol={rtol}: thrust_final={result.response_metrics.thrust_final_N:.3f} N")
        
        if len(results) >= 2:
            # Check convergence
            diff = abs(results[-1][1] - results[0][1])
            if diff < 1.0:  # Less than 1 N difference
                print(f"  PASS: Converged within 1 N ({diff:.3f} N)")
            else:
                print(f"  FAIL: Not converged ({diff:.3f} N difference)")
    
    if test in ('steady_state', 'all'):
        print("Running steady-state consistency test...")
        # Run transient to steady state and compare with Phase 12
        result = run_acceleration(
            design_result=design_result,
            altitude_m=args.altitude,
            mach=args.mach,
            throttle_initial=0.3,
            throttle_final=1.0,
            t_end_s=30.0,  # Long time to settle
            J_kg_m2=args.J,
        )
        
        # Compare final state with steady-state off-design
        from ...mapped_engine import OffDesignEngine, T4Schedule
        from ...operability import default_throttle_schedule
        
        schedule = default_throttle_schedule(design_result.t3_target_K)
        t4_setpoint = schedule(1.0)
        
        t4_sched = T4Schedule(t4_design_K=t4_setpoint)
        engine = OffDesignEngine(design_result, t4_sched)
        steady_result = engine.solve(
            altitude_m=args.altitude,
            mach=args.mach,
        )
        
        if result.state_history and steady_result:
            final_transient = result.state_history[-1]
            print(f"  Transient final F_net: {final_transient.F_net_N:.1f} N")
            print(f"  Steady-state F_net: {steady_result.F_net_N:.1f} N")
            diff = abs(final_transient.F_net_N - steady_result.F_net_N)
            rel_diff = diff / steady_result.F_net_N * 100
            print(f"  Difference: {diff:.1f} N ({rel_diff:.2f}%)")
            
            if rel_diff < 1.0:
                print("  PASS: Transient converges to steady-state within 1%")
            else:
                print("  FAIL: Transient does not match steady-state within 1%")
    
    return 0


def main(argv=None):
    parser = create_parser()
    args = parser.parse_args(argv)
    
    if args.command == 'acceleration':
        return cmd_acceleration(args)
    elif args.command == 'deceleration':
        return cmd_deceleration(args)
    elif args.command == 'throttle-ramp':
        return cmd_throttle_ramp(args)
    elif args.command == 'config':
        return cmd_config(args)
    elif args.command == 'verify':
        return cmd_verify(args)
    else:
        parser.print_help()
        return 1


if __name__ == '__main__':
    sys.exit(main())