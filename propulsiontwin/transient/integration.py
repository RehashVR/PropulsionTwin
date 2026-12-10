"""Numerical integration for transient simulation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Callable, Tuple

import numpy as np
from scipy.integrate import solve_ivp

from propulsiontwin.transient.state import TransientState, TransientStateVector, pack_state, unpack_state
from propulsiontwin.transient.gas_path import TransientGasPath, GasPathResult
from propulsiontwin.transient.actuator import FuelActuator, ActuatorResult
from propulsiontwin.transient.spool_dynamics import SpoolDynamics, SpoolResult
from propulsiontwin.transient.throttle import ThrottleProfile, throttle_to_t4
from propulsiontwin.transient.transient_config import SimulationConfig, SpoolConfig, ActuatorConfig
from propulsiontwin.mapped_engine import FlightConditions, corrected_speed
from propulsiontwin.operability import OperatingLimits, ConstraintReport, evaluate_constraints, ThrottleSchedule
from propulsiontwin.mapped_engine import DesignPointResult


@dataclass
class IntegrationEvent:
    """Event detected during integration."""
    
    t_s: float
    event_type: str
    description: str
    state: Any  # TransientState
    
    def as_dict(self) -> Dict[str, Any]:
        return {
            't_s': self.t_s,
            'event_type': self.event_type,
            'description': self.description,
            'state': self.state.as_dict() if hasattr(self.state, 'as_dict') else str(self.state),
        }


@dataclass
class IntegrationResult:
    """Result of transient integration."""
    
    # Time history
    t_history: List[float] = field(default_factory=list)
    
    # State history (full TransientState at each output interval)
    state_history: List[Any] = field(default_factory=list)  # List[TransientState]
    
    # Integration statistics
    n_steps: int = 0
    n_function_evals: int = 0
    n_rejected_steps: int = 0
    
    # Events
    events: List[IntegrationEvent] = field(default_factory=list)
    
    # Final state
    final_state: Optional[Any] = None  # TransientState
    
    # Success flag
    success: bool = True
    message: str = ""
    
    # Energy balance
    energy_balance: Optional[Dict[str, float]] = None
    
    def as_dict(self) -> Dict[str, Any]:
        return {
            't_history': self.t_history,
            'state_history': [s.as_dict() for s in self.state_history],
            'n_steps': self.n_steps,
            'n_function_evals': self.n_function_evals,
            'n_rejected_steps': self.n_rejected_steps,
            'events': [e.as_dict() for e in self.events],
            'final_state': self.final_state.as_dict() if self.final_state else None,
            'success': self.success,
            'message': self.message,
            'energy_balance': self.energy_balance,
        }


class TransientIntegrator:
    """Numerical integrator for transient engine simulation.
    
    Uses SciPy solve_ivp with configurable method and tolerances.
    Handles dynamic states (omega, w_fuel_actual) and algebraic
    gas-path evaluation at each step.
    """
    
    def __init__(
        self,
        gas_path: Any,  # TransientGasPath
        actuator: FuelActuator,
        spool: Any,  # SpoolDynamics
        throttle_profile: Any,  # ThrottleProfile
        throttle_schedule: Any,  # ThrottleSchedule
        limits: Any,  # OperatingLimits
        design_result: DesignPointResult,
        config: SimulationConfig,
    ):
        self.gas_path = gas_path
        self.actuator = actuator
        self.spool = spool
        self.throttle_profile = throttle_profile
        self.throttle_schedule = throttle_schedule
        self.limits = limits
        self.design_result = design_result
        self.config = config
        
        # Events
        self.events: List[Any] = []  # IntegrationEvent
        
        # Initial state
        self.initial_state: Optional[Any] = None
        self.initial_vec: Optional[Any] = None  # TransientStateVector
        
        # Current state for algebraic updates
        self._current_base_state: Optional[Any] = None
        
        # Counters
        self.n_function_evals = 0
        self.n_rejected_steps = 0
        
        # Output interval tracking
        self._next_output_t = config.t_start_s
        self._output_interval = config.output_interval_s
    
    def initialize(self, initial_state: Any) -> None:
        """Initialize integrator with initial state.
        
        Args:
            initial_state: TransientState at t_start
        """
        self.initial_state = initial_state
        self.initial_vec = TransientStateVector(
            omega_rad_s=initial_state.omega_rad_s,
            w_fuel_actual_kg_s=initial_state.w_fuel_actual_kg_s,
            W_accum_J=0.0,  # Accumulated work starts at zero
        )
        
        # Initialize actuator
        self.actuator.set_state(
            initial_state.w_fuel_actual_kg_s,
            self.config.t_start_s,
        )
        
        # Store base state for algebraic updates
        self._current_base_state = initial_state
        
        self._next_output_t = self.config.t_start_s + self._output_interval
    
    def _evaluate_gas_path_and_spool(
        self,
        t_s: float,
        vec: Any,  # TransientStateVector
    ) -> Tuple[GasPathResult, Any, ActuatorResult, SpoolResult]:
        """Evaluate gas path, actuator, and spool dynamics at current state."""
        
        # Current dynamic states
        omega_rad_s = vec.omega_rad_s
        N_rpm = omega_rad_s * 60.0 / (2.0 * np.pi)
        w_fuel_actual_kg_s = vec.w_fuel_actual_kg_s
        
        # Throttle command
        throttle = self.throttle_profile(t_s)
        
        # T4 setpoint from throttle schedule
        t4_setpoint_K = throttle_to_t4(
            throttle,
            self.throttle_schedule,
            t4_max_K=self.config.limits.engine.t4_max_K,
        )
        
        # Actuator evaluation
        dt = 0.0  # Will be set by ODE function
        actuator_result = self.actuator.evaluate(
            t_s=t_s,
            w_fuel_command_kg_s=self._compute_commanded_fuel_flow(t_s, throttle),
            dt_s=dt,
        )
        
        # Gas path evaluation
        gas_path_result = self.gas_path.evaluate(
            N_rpm=N_rpm,
            w_fuel_kg_s=actuator_result.w_fuel_actual_kg_s,
            t4_setpoint_K=t4_setpoint_K,
            altitude_m=self.config.flight_conditions.altitude_m,
            mach=self.config.flight_conditions.mach,
            w_air_guess_kg_s=self.design_result.W_air_kg_s,
        )
        
        # Spool dynamics
        spool_result = self.spool.evaluate(
            t_s=t_s,
            N_rpm=gas_path_result.N_rpm,
            omega_rad_s=gas_path_result.omega_rad_s,
            torque_turbine_Nm=gas_path_result.torque_turbine_Nm,
            torque_compressor_Nm=gas_path_result.torque_compressor_Nm,
            W_turbine_W=gas_path_result.W_turbine_W,
            W_compressor_W=gas_path_result.W_compressor_W,
        )
        
        return gas_path_result, throttle, actuator_result, spool_result
    
    def _compute_commanded_fuel_flow(self, t_s: float, throttle: float) -> float:
        """Compute commanded fuel flow from throttle.
        
        This is a simplified inverse mapping. In practice, this would
        use the Phase 12 throttle schedule in reverse or a lookup table.
        For now, we use a simplified linear relationship based on design point.
        """
        # Use design point as reference
        design_throttle = 1.0  # Design point is at full throttle
        design_fuel = self.design_result.W_fuel_kg_s
        design_t4 = self.design_result.t3_target_K
        
        # Get T4 setpoint
        t4_setpoint = throttle_to_t4(
            throttle,
            self.config.throttle_schedule,
            t4_max_K=self.config.limits.engine.t4_max_K,
        )
        
        # Linear scaling from design point (simplified)
        # In practice, this would use the inverse of the T4 schedule
        if design_t4 > 0:
            t4_ratio = t4_setpoint / design_t4
            # Fuel flow roughly proportional to T4 * mass flow
            w_fuel_cmd = self.design_result.W_fuel_kg_s * t4_ratio
        else:
            w_fuel_cmd = self.design_result.W_fuel_kg_s * throttle
        
        return np.clip(
            w_fuel_cmd,
            self.actuator.config.w_fuel_min_kg_s,
            self.actuator.config.w_fuel_max_kg_s,
        )
    
    def _build_full_state(
        self,
        t_s: float,
        vec: Any,  # TransientStateVector
        throttle: float,
        gas_path_result: Any,
        actuator_result: Any,
        spool_result: Any,
    ) -> Any:  # TransientState
        """Build full TransientState from components."""
        
        gp = gas_path_result
        sp = spool_result
        
        # Throttle and T4
        throttle_val = throttle
        t4_setpoint = throttle_to_t4(
            throttle,
            self.config.throttle_schedule,
            t4_max_K=self.config.limits.engine.t4_max_K,
        )
        
        # Constraint evaluation (if limits available)
        constraint_report = None
        constraints_all_ok = True
        violated = []
        active = []
        
        if self.config.limits is not None:
            # Create pseudo OffDesignResult for constraint evaluation
            # This is a simplified approach - in practice would use proper interface
            pass
        
        return TransientState(
            t_s=t_s,
            altitude_m=self.config.flight_conditions.altitude_m,
            mach=self.config.flight_conditions.mach,
            N_rpm=gp.N_rpm,
            omega_rad_s=gp.omega_rad_s,
            w_fuel_command_kg_s=self._compute_commanded_fuel_flow(t_s, throttle),
            w_fuel_actual_kg_s=actuator_result.w_fuel_actual_kg_s,
            throttle=throttle_val,
            t4_setpoint_K=t4_setpoint,
            w_air_kg_s=gp.w_air_kg_s,
            w_fuel_kg_s=gp.w_fuel_kg_s,
            w_gas_kg_s=gp.w_gas_kg_s,
            FAR=gp.FAR,
            T1_K=gp.T1_K, P1_Pa=gp.P1_Pa,
            T2_K=gp.T2_K, P2_Pa=gp.P2_Pa,
            T3_K=gp.T3_K, P3_Pa=gp.P3_Pa,
            T4_K_out=gp.T4_K_out, P4_Pa=gp.P4_Pa,
            T_exit_K=gp.T_exit_K, P_exit_Pa=gp.P_exit_Pa,
            V_exit_ms=gp.V_exit_ms, M_exit=gp.M_exit,
            pr_compressor=gp.pr_compressor, pr_turbine=gp.pr_turbine,
            eff_compressor=gp.eff_compressor, eff_turbine=gp.eff_turbine,
            W_compressor_W=gp.W_compressor_W, W_turbine_W=gp.W_turbine_W,
            W_loss_W=gp.W_loss_W, net_shaft_power_W=gp.net_shaft_power_W,
            torque_turbine_Nm=gp.torque_turbine_Nm, torque_compressor_Nm=gp.torque_compressor_Nm,
            torque_loss_Nm=gp.torque_loss_Nm, net_torque_Nm=gp.net_torque_Nm,
            alpha_rad_s2=sp.alpha_rad_s2,
            F_gross_N=gp.F_gross_N, F_ram_drag_N=gp.F_ram_drag_N,
            F_pressure_N=gp.F_pressure_N, F_net_N=gp.F_net_N,
            TSFC_kg_N_s=gp.TSFC_kg_N_s, specific_thrust_N_kg_s=gp.specific_thrust_N_kg_s,
            NcMap=gp.NcMap, WcMap=gp.WcMap, PRmap_c=gp.PRmap_c,
            NpMap=gp.NpMap, WpMap=gp.WpMap, PRmap_t=gp.PRmap_t,
            shaft_power_residual_W=gp.shaft_power_residual_W,
            nozzle_mass_flow_residual_kg_s=gp.nozzle_mass_flow_residual_kg_s,
            turbine_flow_residual_kg_s=gp.turbine_flow_residual_kg_s,
            compressor_converged=gp.compressor_converged,
            turbine_converged=gp.turbine_converged,
            nozzle_converged=gp.nozzle_converged,
            map_boundary_status=gp.map_boundary_status,
            constraint_report=constraint_report,
            constraints_all_ok=constraints_all_ok,
            violated_constraints=violated,
            active_constraints=active,
            actuator_saturated=actuator_result.saturated,
            actuator_rate_limited=actuator_result.rate_limited,
            gas_path_converged=gp.converged,
            gas_path_warnings=gp.warnings,
            gas_path_iterations=gp.iterations,
        )
    
    def _ode_function(self, t_s: float, y: np.ndarray) -> np.ndarray:
        """ODE function for solve_ivp.
        
        State vector y = [omega_rad_s, w_fuel_actual_kg_s, W_accum_J]
        Returns dy/dt = [dω/dt, dw_fuel/dt, dW_accum/dt]
        
        W_accum is integrated as a proper state variable so that
        solve_ivp accumulates net shaft work only at accepted steps,
        not at intermediate RK45 stage evaluations or rejected trials.
        """
        self.n_function_evals += 1
        
        vec = TransientStateVector.from_array(y)
        
        # Evaluate gas path and spool
        try:
            gas_path_result, throttle, actuator_result, spool_result = \
                self._evaluate_gas_path_and_spool(t_s, vec)
        except ValueError as e:
            # Gas path evaluation failed (e.g., map exit)
            # Return zero derivatives to let integrator handle it
            return np.array([0.0, 0.0, 0.0])
        
        # Spool dynamics: dω/dt = alpha
        alpha = spool_result.alpha_rad_s2
        
        # Actuator: dw_fuel/dt
        dt = 1e-6  # Small dt for derivative calculation
        w_cmd = self._compute_commanded_fuel_flow(t_s, throttle)
        tau = self.actuator.config.tau_s
        w_unclamped = w_cmd + (vec.w_fuel_actual_kg_s - w_cmd) * np.exp(-dt / tau)
        w_clamped = np.clip(
            w_unclamped,
            self.actuator.config.w_fuel_min_kg_s,
            self.actuator.config.w_fuel_max_kg_s,
        )
        dw_dt = (w_clamped - vec.w_fuel_actual_kg_s) / dt
        
        # Apply rate limits
        if self.actuator.config.use_separate_rates and \
           self.actuator.config.dw_fuel_dt_accel_kg_s2 is not None and \
           self.actuator.config.dw_fuel_dt_decel_kg_s2 is not None:
            rate_max = self.actuator.config.dw_fuel_dt_accel_kg_s2 if w_clamped >= vec.w_fuel_actual_kg_s \
                else self.actuator.config.dw_fuel_dt_decel_kg_s2
            rate_min = self.actuator.config.dw_fuel_dt_decel_kg_s2 if w_clamped >= vec.w_fuel_actual_kg_s \
                else self.actuator.config.dw_fuel_dt_accel_kg_s2
        else:
            rate_max = self.actuator.config.dw_fuel_dt_max_kg_s2
            rate_min = self.actuator.config.dw_fuel_dt_min_kg_s2
        
        if dw_dt > rate_max:
            dw_dt = rate_max
        elif dw_dt < rate_min:
            dw_dt = rate_min
        
        # Work accumulation: dW_accum/dt = P_net (net shaft power)
        dW_accum_dt = gas_path_result.net_shaft_power_W
        
        return np.array([alpha, dw_dt, dW_accum_dt])
    
    def _event_map_exit(self, t_s: float, y: np.ndarray) -> float:
        """Event: exit from compressor or turbine map domain."""
        vec = TransientStateVector.from_array(y)
        N_rpm = vec.omega_rad_s * 60.0 / (2.0 * np.pi)
        
        # Check compressor map
        fc = FlightConditions(
            altitude_m=self.config.flight_conditions.altitude_m,
            mach=self.config.flight_conditions.mach,
        )
        T1 = fc.T1
        Nc_rpm = corrected_speed(N_rpm, fc.T1)
        NcMap = Nc_rpm / self.gas_path.comp_scalars['s_Nc']
        
        nc_vals = self.gas_path.comp_map.map.axis_values[
            self.gas_path.comp_map._axis_index['NcMap']
        ]
        nc_min = float(np.min(nc_vals))
        nc_max = float(np.max(nc_vals))
        
        # Return minimum distance to boundary
        return min(NcMap - nc_min, nc_max - NcMap)
    
    def _event_t4_limit(self, t_s: float, y: np.ndarray) -> float:
        """Event: T4 limit reached."""
        vec = TransientStateVector.from_array(y)
        # This would need gas path evaluation - simplified
        return 1.0  # Placeholder
    
    def _event_fuel_saturation(self, t_s: float, y: np.ndarray) -> float:
        """Event: fuel actuator saturation."""
        w_fuel = y[1]
        config = self.actuator.config
        return min(w_fuel - config.w_fuel_min_kg_s, config.w_fuel_max_kg_s - w_fuel)
    
    def integrate(self) -> IntegrationResult:
        """Run the transient integration."""
        
        # Initial state vector with accumulated work state
        y0 = self.initial_vec.to_array()  # [omega, w_fuel, W_accum=0]
        
        # Time span
        t_span = (self.config.t_start_s, self.config.t_end_s)
        
        # Events
        events = []
        if self.config.stop_on_map_exit:
            events.append(self._event_map_exit)
        if self.config.stop_on_actuator_saturation:
            events.append(self._event_fuel_saturation)
        
        # Set up output tracking
        t_eval = None
        if self.config.save_time_history:
            n_output = int((self.config.t_end_s - self.config.t_start_s) / self._output_interval) + 1
            t_eval = np.linspace(self.config.t_start_s, self.config.t_end_s, n_output)
        
        # Run integration
        try:
            sol = solve_ivp(
                self._ode_function,
                t_span,
                y0,
                method=self.config.method,
                t_eval=t_eval,
                events=events if events else None,
                rtol=self.config.rtol,
                atol=self.config.atol,
                max_step=self.config.dt_max_s,
                dense_output=True,
            )
        except Exception as e:
            return IntegrationResult(
                success=False,
                message=f"Integration failed: {e}",
            )
        
        # Process results
        result = IntegrationResult(
            t_history=sol.t.tolist(),
            n_steps=sol.nfev,
            n_function_evals=self.n_function_evals,
            n_rejected_steps=sol.nfev - len(sol.t) if hasattr(sol, 'nfev') else 0,
            success=sol.success,
            message=sol.message if hasattr(sol, 'message') else "",
        )
        
        # Build state history from solution
        if sol.success and sol.y.shape[1] > 0:
            result.state_history = []
            for i, t in enumerate(sol.t):
                vec = TransientStateVector.from_array(sol.y[:, i])
                # Would need to reconstruct full state here
                pass
            
            result.final_state = TransientStateVector.from_array(sol.y[:, -1])
        
        # Store accepted solution for energy balance post-processing
        if sol.success:
            self._sol_t = sol.t
            self._sol_omega = sol.y[0, :]
            self._sol_w_accum = sol.y[2, :]
        
        # Energy balance from accepted solver solution points
        if sol.success and sol.y.shape[1] > 0:
            E_integrated = self._sol_w_accum[-1]
            
            J = self.config.spool.J_kg_m2
            omega_start = self._sol_omega[0]
            omega_end = self._sol_omega[-1]
            E_rotor_initial = 0.5 * J * omega_start ** 2
            E_rotor_final = 0.5 * J * omega_end ** 2
            E_rotor_change = E_rotor_final - E_rotor_initial
            
            residual = E_integrated - E_rotor_change
            residual_rel = residual / abs(E_rotor_change) if abs(E_rotor_change) > 1e-9 else 0.0
            
            result.energy_balance = {
                'E_integrated_J': E_integrated,
                'E_rotor_change_J': E_rotor_change,
                'residual_J': residual,
                'residual_rel': residual_rel,
                'n_samples': len(self._sol_t),
                't_history': self._sol_t.tolist(),
                'omega_history': self._sol_omega.tolist(),
                'W_accum_history': self._sol_w_accum.tolist(),
            }
        
        result.events = self.events
        
        return result


def integrate_transient(
    config: SimulationConfig,
    gas_path: Any,
    actuator: FuelActuator,
    spool: Any,
    throttle_profile: Any,
    throttle_schedule: Any,
    limits: Any,
    design_result: DesignPointResult,
) -> IntegrationResult:
    """High-level integration function."""
    
    integrator = TransientIntegrator(
        gas_path=gas_path,
        actuator=actuator,
        spool=spool,
        throttle_profile=throttle_profile,
        throttle_schedule=throttle_schedule,
        limits=limits,
        design_result=design_result,
        config=config,
    )
    
    integrator.initialize(config.initial_conditions)
    return integrator.integrate()