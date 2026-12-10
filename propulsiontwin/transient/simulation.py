"""Main transient simulation orchestrator."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np

from propulsiontwin.mapped_engine import (
    DesignPointResult, FlightConditions, OffDesignEngine, T4Schedule,
)
from propulsiontwin.operability import (
    OperatingLimits, ThrottleSchedule, default_limits, default_throttle_schedule,
)
from propulsiontwin.transient.transient_config import (
    TransientConfig, SpoolConfig, ActuatorConfig, ThrottleCommand,
    SimulationConfig,
)
from propulsiontwin.transient.state import TransientState, TransientStateVector
from propulsiontwin.transient.gas_path import TransientGasPath, GasPathResult
from propulsiontwin.transient.actuator import FuelActuator, ActuatorResult, create_actuator_from_design
from propulsiontwin.transient.spool_dynamics import SpoolDynamics, SpoolResult, create_spool_from_design
from propulsiontwin.transient.throttle import (
    ThrottleProfile, create_throttle_profile, throttle_to_t4,
    StepCommand, RampCommand, PiecewiseConstantCommand,
)
from propulsiontwin.transient.gas_path import TransientGasPath, GasPathResult
from propulsiontwin.transient.actuator import FuelActuator, create_actuator_from_design
from propulsiontwin.transient.spool_dynamics import SpoolDynamics, create_spool_from_design
from propulsiontwin.transient.integration import TransientIntegrator, IntegrationResult, integrate_transient
from propulsiontwin.transient.constraints import TransientConstraintMonitor, ConstraintEvent
from propulsiontwin.transient.metrics import TransientMetrics, ResponseMetrics, EnergyBalance, compute_transient_metrics

from propulsiontwin.mapped_engine import DesignPointResult, FlightConditions
from propulsiontwin.operability import OperatingLimits, ThrottleSchedule


@dataclass
class SimulationResult:
    """Complete transient simulation result."""
    
    # Configuration used
    config: Any  # TransientConfig
    
    # Integration result
    integration: Any  # IntegrationResult
    
    # State history
    state_history: List[Any] = field(default_factory=list)  # List[TransientState]
    
    # Constraint events
    constraint_events: List[Any] = field(default_factory=list)  # List[ConstraintEvent]
    
    # Metrics
    response_metrics: Optional[Any] = None  # ResponseMetrics
    energy_balance: Optional[Any] = None  # EnergyBalance
    
    # Success
    success: bool = True
    message: str = ""
    
    def as_dict(self) -> Dict[str, Any]:
        return {
            'config': self.config.to_dict() if hasattr(self.config, 'to_dict') else str(self.config),
            'integration': self.integration.as_dict() if self.integration else None,
            'state_history': [s.as_dict() for s in self.state_history],
            'constraint_events': [e.as_dict() for e in self.constraint_events],
            'response_metrics': self.response_metrics.as_dict() if self.response_metrics else None,
            'energy_balance': self.energy_balance.as_dict() if self.energy_balance else None,
            'success': self.success,
            'message': self.message,
        }


class TransientSimulation:
    """Main transient simulation orchestrator.
    
    Coordinates gas path, actuator, spool dynamics, integration,
    constraint monitoring, and metrics computation.
    """
    
    def __init__(self, config: TransientConfig):
        self.config = config
        
        # Components
        self.gas_path: Optional[Any] = None  # TransientGasPath
        self.actuator: Optional[Any] = None  # FuelActuator
        self.spool: Optional[Any] = None  # SpoolDynamics
        self.throttle_profile: Optional[Any] = None  # ThrottleProfile
        self.constraint_monitor: Optional[Any] = None  # TransientConstraintMonitor
        self.integrator: Optional[Any] = None  # TransientIntegrator
        
        # State
        self.initial_state: Optional[Any] = None  # TransientState
        self.state_history: List[Any] = []  # List[TransientState]
        self.constraint_events: List[Any] = []
        self.integration_result: Optional[Any] = None  # IntegrationResult
        self.response_metrics: Optional[Any] = None  # ResponseMetrics
        self.energy_balance: Optional[Any] = None  # EnergyBalance
    
    def setup(self) -> None:
        """Initialize all simulation components from config."""
        
        sim = self.config.simulation
        
        # Gas path evaluator
        self.gas_path = TransientGasPath(
            design_result=sim.design_result,
            limits=sim.limits,
            eta_mech=sim.spool.eta_mech,
        )
        
        # Fuel actuator
        self.actuator = FuelActuator(sim.actuator)
        # Initialize at design fuel flow
        self.actuator.reset(sim.design_result.W_fuel_kg_s)
        
        # Spool dynamics
        self.spool = SpoolDynamics(sim.spool)
        
        # Throttle profile
        self.throttle_profile = create_throttle_profile(sim.throttle_command)
        
        # Constraint monitor
        if sim.limits is not None:
            self.constraint_monitor = TransientConstraintMonitor(
                limits=sim.limits,
                design_result=sim.design_result,
            )
        
        # Integrator
        self.integrator = TransientIntegrator(
            gas_path=self.gas_path,
            actuator=self.actuator,
            spool=self.spool,
            throttle_profile=self.throttle_profile,
            throttle_schedule=sim.throttle_schedule,
            limits=sim.limits,
            design_result=sim.design_result,
            config=sim,
        )
    
    def create_initial_state(self) -> Any:
        """Create initial TransientState from steady-state design point."""
        
        sim = self.config.simulation
        
        # Use design point as initial condition (can be overridden)
        if isinstance(sim.initial_conditions, dict) and 'off_design_result' in sim.initial_conditions:
            # Use provided off-design result
            off_result = sim.initial_conditions['off_design_result']
            w_air = off_result.W_air_kg_s
            N_rpm = off_result.N_rpm
            w_fuel = off_result.W_fuel_kg_s
            throttle = sim.initial_conditions.get('throttle', 1.0)
            t4_setpoint = sim.initial_conditions.get('t4_setpoint_K', sim.design_result.t3_target_K)
        else:
            # Default to design point
            w_air = sim.design_result.W_air_kg_s
            N_rpm = sim.design_result.N_design_rpm
            w_fuel = sim.design_result.W_fuel_kg_s
            throttle = 1.0
            t4_setpoint = sim.design_result.t3_target_K
        
        omega = N_rpm * 2.0 * np.pi / 60.0
        
        # Create initial gas path evaluation to get full state
        fc = FlightConditions(
            altitude_m=sim.flight_conditions.altitude_m,
            mach=sim.flight_conditions.mach,
        )
        
        gas_path = TransientGasPath(
            design_result=sim.design_result,
            limits=sim.limits,
            eta_mech=sim.spool.eta_mech,
        )
        
        # Evaluate at initial condition
        initial_gas = gas_path.evaluate(
            N_rpm=N_rpm,
            w_fuel_kg_s=w_fuel,
            t4_setpoint_K=t4_setpoint,
            altitude_m=sim.flight_conditions.altitude_m,
            mach=sim.flight_conditions.mach,
        )
        
        # Actuator
        self.actuator.reset(w_fuel)
        
        # Build full initial state
        return TransientState(
            t_s=sim.t_start_s,
            altitude_m=sim.flight_conditions.altitude_m,
            mach=sim.flight_conditions.mach,
            N_rpm=N_rpm,
            omega_rad_s=initial_gas.omega_rad_s,
            w_fuel_command_kg_s=w_fuel,
            w_fuel_actual_kg_s=w_fuel,
            throttle=throttle,
            t4_setpoint_K=t4_setpoint,
            w_air_kg_s=initial_gas.w_air_kg_s,
            w_fuel_kg_s=initial_gas.w_fuel_kg_s,
            w_gas_kg_s=initial_gas.w_gas_kg_s,
            FAR=initial_gas.FAR,
            T1_K=initial_gas.T1_K, P1_Pa=initial_gas.P1_Pa,
            T2_K=initial_gas.T2_K, P2_Pa=initial_gas.P2_Pa,
            T3_K=initial_gas.T3_K, P3_Pa=initial_gas.P3_Pa,
            T4_K_out=initial_gas.T4_K_out, P4_Pa=initial_gas.P4_Pa,
            T_exit_K=initial_gas.T_exit_K, P_exit_Pa=initial_gas.P_exit_Pa,
            V_exit_ms=initial_gas.V_exit_ms, M_exit=initial_gas.M_exit,
            pr_compressor=initial_gas.pr_compressor, pr_turbine=initial_gas.pr_turbine,
            eff_compressor=initial_gas.eff_compressor, eff_turbine=initial_gas.eff_turbine,
            W_compressor_W=initial_gas.W_compressor_W, W_turbine_W=initial_gas.W_turbine_W,
            W_loss_W=initial_gas.W_loss_W, net_shaft_power_W=initial_gas.net_shaft_power_W,
            torque_turbine_Nm=initial_gas.torque_turbine_Nm, torque_compressor_Nm=initial_gas.torque_compressor_Nm,
            torque_loss_Nm=initial_gas.torque_loss_Nm, net_torque_Nm=initial_gas.net_torque_Nm,
            alpha_rad_s2=initial_gas.alpha_rad_s2,
            F_gross_N=initial_gas.F_gross_N, F_ram_drag_N=initial_gas.F_ram_drag_N,
            F_pressure_N=initial_gas.F_pressure_N, F_net_N=initial_gas.F_net_N,
            TSFC_kg_N_s=initial_gas.TSFC_kg_N_s, specific_thrust_N_kg_s=initial_gas.specific_thrust_N_kg_s,
            NcMap=initial_gas.NcMap, WcMap=initial_gas.WcMap, PRmap_c=initial_gas.PRmap_c,
            NpMap=initial_gas.NpMap, WpMap=initial_gas.WpMap, PRmap_t=initial_gas.PRmap_t,
            shaft_power_residual_W=initial_gas.shaft_power_residual_W,
            nozzle_mass_flow_residual_kg_s=initial_gas.nozzle_mass_flow_residual_kg_s,
            turbine_flow_residual_kg_s=initial_gas.turbine_flow_residual_kg_s,
            compressor_converged=initial_gas.compressor_converged,
            turbine_converged=initial_gas.turbine_converged,
            nozzle_converged=initial_gas.nozzle_converged,
            map_boundary_status=initial_gas.map_boundary_status,
            constraints_all_ok=True,
            violated_constraints=[],
            active_constraints=[],
            actuator_saturated=False,
            actuator_rate_limited=False,
            gas_path_converged=True,
            gas_path_warnings=[],
            gas_path_iterations=0,
        )
    
    def run(self) -> SimulationResult:
        """Run the complete transient simulation."""
        
        # Setup components
        self.setup()
        
        # Create initial state
        self.initial_state = self.create_initial_state()
        
        # Initialize constraint monitor
        if self.constraint_monitor:
            self.constraint_monitor.evaluate(
                self.config.simulation.t_start_s,
                self.initial_state,
            )
        
        # Initialize integrator
        self.integrator.initialize(self.initial_state)
        
        # Store initial state
        self.state_history = [self.initial_state]
        
        # Run integration
        self.integration_result = self.integrator.integrate()
        
        # Collect constraint events
        self.constraint_events = []
        if self.constraint_monitor:
            self.constraint_events = self.constraint_monitor.get_history()
        
        # Build state history from integration (simplified)
        # In full implementation, would reconstruct full states from integration output
        
        # Compute metrics
        self.response_metrics = None
        self.energy_balance = None
        
        if self.state_history:
            from .metrics import compute_transient_metrics
            self.response_metrics, self.energy_balance = compute_transient_metrics(
                self.state_history, self.spool
            )
        
        return SimulationResult(
            config=self.config,
            integration=self.integration_result,
            state_history=self.state_history,
            constraint_events=self.constraint_events,
            response_metrics=self.response_metrics,
            energy_balance=self.energy_balance,
            success=self.integration_result.success if self.integration_result else False,
            message=self.integration_result.message if self.integration_result else "Not run",
        )


def run_acceleration(
    design_result: DesignPointResult,
    altitude_m: float,
    mach: float,
    throttle_initial: float = 0.3,
    throttle_final: float = 1.0,
    t_step_s: float = 0.0,
    t_end_s: float = 10.0,
    J_kg_m2: float = 0.5,
    eta_mech: float = 0.99,
    **kwargs,
) -> SimulationResult:
    """Run acceleration transient simulation.
    
    Starts from steady-state at throttle_initial, steps to throttle_final.
    
    Args:
        design_result: Design point result
        altitude_m: Flight altitude [m]
        mach: Flight Mach number
        throttle_initial: Initial throttle [0-1]
        throttle_final: Final throttle [0-1]
        t_step_s: Time of step [s]
        t_end_s: Simulation end time [s]
        J_kg_m2: Spool inertia [kg·m²]
        eta_mech: Mechanical efficiency
        
    Returns:
        SimulationResult
    """
    
    # Create throttle command
    throttle_cmd = ThrottleCommand(
        command_type='step',
        parameters={
            'throttle_initial': throttle_initial,
            'throttle_final': throttle_final,
            't_step_s': t_step_s,
        }
    )
    
    # Create throttle schedule
    throttle_schedule = default_throttle_schedule(design_result.t3_target_K)
    
    # Operating limits
    limits = default_limits(
        load_pycycle_map('HPCMap'),
        load_pycycle_map('HPTMap'),
        design_result.compressor_design.as_dict(),
        design_result.turbine_design.as_dict(),
        design_result.t3_target_K,
    )
    
    # Create configuration
    config = TransientConfig(
        simulation=SimulationConfig(
            initial_conditions={
                'throttle': throttle_initial,
                't4_setpoint_K': throttle_schedule(throttle_initial),
            },
            flight_conditions=FlightConditions(altitude_m=altitude_m, mach=mach),
            throttle_command=throttle_cmd,
            spool=SpoolConfig(
                J_kg_m2=J_kg_m2,
                eta_mech=eta_mech,
                J_provenance=kwargs.get('J_provenance', 'illustrative'),
            ),
            actuator=ActuatorConfig(
                tau_s=kwargs.get('actuator_tau_s', 0.1),
                w_fuel_min_kg_s=0.0,
                w_fuel_max_kg_s=design_result.W_fuel_kg_s * 2.0,
                dw_fuel_dt_max_kg_s2=kwargs.get('actuator_rate_limit', 5.0),
                dw_fuel_dt_min_kg_s2=-kwargs.get('actuator_rate_limit', 5.0),
            ),
            throttle_schedule=throttle_schedule,
            limits=limits,
            design_result=design_result,
            t_start_s=0.0,
            t_end_s=t_end_s,
            dt_max_s=kwargs.get('dt_max_s', 0.01),
            rtol=kwargs.get('rtol', 1e-6),
            atol=kwargs.get('atol', 1e-9),
            method=kwargs.get('method', 'RK45'),
        ),
        name=f"acceleration_{altitude_m}m_M{mach}",
        description=f"Acceleration from throttle {throttle_initial} to {throttle_final}",
    )
    
    # Run simulation
    sim = TransientSimulation(config)
    return sim.run()


def run_deceleration(
    design_result: DesignPointResult,
    altitude_m: float,
    mach: float,
    throttle_initial: float = 1.0,
    throttle_final: float = 0.3,
    t_step_s: float = 0.0,
    t_end_s: float = 10.0,
    J_kg_m2: float = 0.5,
    eta_mech: float = 0.99,
    **kwargs,
) -> SimulationResult:
    """Run deceleration transient simulation."""
    
    throttle_cmd = ThrottleCommand(
        command_type='step',
        parameters={
            'throttle_initial': throttle_initial,
            'throttle_final': throttle_final,
            't_step_s': t_step_s,
        }
    )
    
    throttle_schedule = default_throttle_schedule(design_result.t3_target_K)
    
    limits = default_limits(
        load_pycycle_map('HPCMap'),
        load_pycycle_map('HPTMap'),
        design_result.compressor_design.as_dict(),
        design_result.turbine_design.as_dict(),
        design_result.t3_target_K,
    )
    
    config = TransientConfig(
        simulation=SimulationConfig(
            initial_conditions={
                'throttle': throttle_initial,
                't4_setpoint_K': throttle_schedule(throttle_initial),
            },
            flight_conditions=FlightConditions(altitude_m=altitude_m, mach=mach),
            throttle_command=throttle_cmd,
            spool=SpoolConfig(
                J_kg_m2=J_kg_m2,
                eta_mech=eta_mech,
                J_provenance=kwargs.get('J_provenance', 'illustrative'),
            ),
            actuator=ActuatorConfig(
                tau_s=kwargs.get('actuator_tau_s', 0.1),
                w_fuel_min_kg_s=0.0,
                w_fuel_max_kg_s=design_result.W_fuel_kg_s * 2.0,
                dw_fuel_dt_max_kg_s2=kwargs.get('actuator_rate_limit', 5.0),
                dw_fuel_dt_min_kg_s2=-kwargs.get('actuator_rate_limit', 5.0),
            ),
            throttle_schedule=throttle_schedule,
            limits=limits,
            design_result=design_result,
            t_start_s=0.0,
            t_end_s=t_end_s,
            dt_max_s=kwargs.get('dt_max_s', 0.01),
            rtol=kwargs.get('rtol', 1e-6),
            atol=kwargs.get('atol', 1e-9),
            method=kwargs.get('method', 'RK45'),
        ),
        name=f"deceleration_{altitude_m}m_M{mach}",
        description=f"Deceleration from throttle {throttle_initial} to {throttle_final}",
    )
    
    sim = TransientSimulation(config)
    return sim.run()


def run_throttle_ramp(
    design_result: DesignPointResult,
    altitude_m: float,
    mach: float,
    throttle_initial: float = 0.0,
    throttle_final: float = 1.0,
    t_ramp_start_s: float = 0.0,
    t_ramp_end_s: float = 5.0,
    t_end_s: float = 10.0,
    J_kg_m2: float = 0.5,
    eta_mech: float = 0.99,
    **kwargs,
) -> SimulationResult:
    """Run linear throttle ramp transient simulation."""
    
    throttle_cmd = ThrottleCommand(
        command_type='ramp',
        parameters={
            'throttle_initial': throttle_initial,
            'throttle_final': throttle_final,
            't_ramp_start_s': t_ramp_start_s,
            't_ramp_end_s': t_ramp_end_s,
        }
    )
    
    throttle_schedule = default_throttle_schedule(design_result.t3_target_K)
    
    limits = default_limits(
        load_pycycle_map('HPCMap'),
        load_pycycle_map('HPTMap'),
        design_result.compressor_design.as_dict(),
        design_result.turbine_design.as_dict(),
        design_result.t3_target_K,
    )
    
    config = TransientConfig(
        simulation=SimulationConfig(
            initial_conditions={
                'throttle': throttle_initial,
                't4_setpoint_K': throttle_schedule(throttle_initial),
            },
            flight_conditions=FlightConditions(altitude_m=altitude_m, mach=mach),
            throttle_command=throttle_cmd,
            spool=SpoolConfig(
                J_kg_m2=J_kg_m2,
                eta_mech=eta_mech,
                J_provenance=kwargs.get('J_provenance', 'illustrative'),
            ),
            actuator=ActuatorConfig(
                tau_s=kwargs.get('actuator_tau_s', 0.1),
                w_fuel_min_kg_s=0.0,
                w_fuel_max_kg_s=design_result.W_fuel_kg_s * 2.0,
                dw_fuel_dt_max_kg_s2=kwargs.get('actuator_rate_limit', 5.0),
                dw_fuel_dt_min_kg_s2=-kwargs.get('actuator_rate_limit', 5.0),
            ),
            throttle_schedule=throttle_schedule,
            limits=limits,
            design_result=design_result,
            t_start_s=0.0,
            t_end_s=t_end_s,
            dt_max_s=kwargs.get('dt_max_s', 0.01),
            rtol=kwargs.get('rtol', 1e-6),
            atol=kwargs.get('atol', 1e-9),
            method=kwargs.get('method', 'RK45'),
        ),
        name=f"throttle_ramp_{altitude_m}m_M{mach}",
        description=f"Throttle ramp from {throttle_initial} to {throttle_final} over {t_ramp_end_s - t_ramp_start_s}s",
    )
    
    sim = TransientSimulation(config)
    return sim.run()


# Need imports
import numpy as np
from propulsiontwin.mapped_engine import FlightConditions
from propulsiontwin.operability import default_limits, default_throttle_schedule
from propulsiontwin.mapped_engine.map_data import load_pycycle_map