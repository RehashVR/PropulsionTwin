"""Dynamic state definitions for transient simulation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import numpy as np

from propulsiontwin.mapped_engine import FlightConditions
from propulsiontwin.mapped_engine.off_design import OffDesignResult
from propulsiontwin.operability import OperatingLimits, ConstraintReport, ThrottleSchedule


@dataclass
class TransientState:
    """Complete transient state at a given time.
    
    This is the full state vector for integration and output.
    """
    
    # Time
    t_s: float
    
    # Flight conditions (can be time-varying)
    altitude_m: float
    mach: float
    
    # Shaft dynamics
    N_rpm: float          # Shaft speed [rpm]
    omega_rad_s: float    # Shaft angular velocity [rad/s]
    
    # Fuel actuator
    w_fuel_command_kg_s: float  # Commanded fuel flow [kg/s]
    w_fuel_actual_kg_s: float   # Actual fuel flow [kg/s]
    
    # Control
    throttle: float       # Throttle command [0-1]
    t4_setpoint_K: float  # T4 setpoint [K]
    
    # Gas path (quasi-steady evaluation results)
    w_air_kg_s: float
    w_fuel_kg_s: float
    w_gas_kg_s: float
    FAR: float
    
    # Station states
    T1_K: float
    P1_Pa: float
    T2_K: float
    P2_Pa: float
    T3_K: float
    P3_Pa: float
    T4_K_out: float
    P4_Pa: float
    T_exit_K: float
    P_exit_Pa: float
    V_exit_ms: float
    M_exit: float
    
    # Component performance
    pr_compressor: float
    pr_turbine: float
    eff_compressor: float
    eff_turbine: float
    
    # Power and torque
    W_compressor_W: float
    W_turbine_W: float
    W_loss_W: float
    net_shaft_power_W: float
    torque_turbine_Nm: float
    torque_compressor_Nm: float
    torque_loss_Nm: float
    net_torque_Nm: float
    
    # Angular acceleration
    alpha_rad_s2: float
    
    # Thrust
    F_gross_N: float
    F_ram_drag_N: float
    F_pressure_N: float
    F_net_N: float
    
    # Performance
    TSFC_kg_N_s: float
    specific_thrust_N_kg_s: float
    
    # Map coordinates
    NcMap: float
    WcMap: float
    PRmap_c: float
    NpMap: float
    WpMap: float
    PRmap_t: float
    
    # Residuals
    shaft_power_residual_W: float
    nozzle_mass_flow_residual_kg_s: float
    turbine_flow_residual_kg_s: float
    
    # Map boundary status
    compressor_converged: bool
    turbine_converged: bool
    nozzle_converged: bool
    map_boundary_status: str
    
    # Constraints
    constraint_report: Optional[ConstraintReport] = None
    constraints_all_ok: bool = True
    violated_constraints: List[str] = field(default_factory=list)
    active_constraints: List[str] = field(default_factory=list)
    
    # Actuator state
    actuator_saturated: bool = False
    actuator_rate_limited: bool = False
    
    # Solver diagnostics
    gas_path_converged: bool = True
    gas_path_warnings: List[str] = field(default_factory=list)
    gas_path_iterations: int = 0
    
    def as_dict(self) -> Dict[str, Any]:
        return {
            't_s': self.t_s,
            'altitude_m': self.altitude_m,
            'mach': self.mach,
            'N_rpm': self.N_rpm,
            'omega_rad_s': self.omega_rad_s,
            'w_fuel_command_kg_s': self.w_fuel_command_kg_s,
            'w_fuel_actual_kg_s': self.w_fuel_actual_kg_s,
            'throttle': self.throttle,
            't4_setpoint_K': self.t4_setpoint_K,
            'w_air_kg_s': self.w_air_kg_s,
            'w_fuel_kg_s': self.w_fuel_kg_s,
            'w_gas_kg_s': self.w_gas_kg_s,
            'FAR': self.FAR,
            'T1_K': self.T1_K, 'P1_Pa': self.P1_Pa,
            'T2_K': self.T2_K, 'P2_Pa': self.P2_Pa,
            'T3_K': self.T3_K, 'P3_Pa': self.P3_Pa,
            'T4_K_out': self.T4_K_out, 'P4_Pa': self.P4_Pa,
            'T_exit_K': self.T_exit_K, 'P_exit_Pa': self.P_exit_Pa,
            'V_exit_ms': self.V_exit_ms, 'M_exit': self.M_exit,
            'pr_compressor': self.pr_compressor, 'pr_turbine': self.pr_turbine,
            'eff_compressor': self.eff_compressor, 'eff_turbine': self.eff_turbine,
            'W_compressor_W': self.W_compressor_W, 'W_turbine_W': self.W_turbine_W,
            'W_loss_W': self.W_loss_W, 'net_shaft_power_W': self.net_shaft_power_W,
            'torque_turbine_Nm': self.torque_turbine_Nm, 'torque_compressor_Nm': self.torque_compressor_Nm,
            'torque_loss_Nm': self.torque_loss_Nm, 'net_torque_Nm': self.net_torque_Nm,
            'alpha_rad_s2': self.alpha_rad_s2,
            'F_gross_N': self.F_gross_N, 'F_ram_drag_N': self.F_ram_drag_N,
            'F_pressure_N': self.F_pressure_N, 'F_net_N': self.F_net_N,
            'TSFC_kg_N_s': self.TSFC_kg_N_s, 'specific_thrust_N_kg_s': self.specific_thrust_N_kg_s,
            'NcMap': self.NcMap, 'WcMap': self.WcMap, 'PRmap_c': self.PRmap_c,
            'NpMap': self.NpMap, 'WpMap': self.WpMap, 'PRmap_t': self.PRmap_t,
            'shaft_power_residual_W': self.shaft_power_residual_W,
            'nozzle_mass_flow_residual_kg_s': self.nozzle_mass_flow_residual_kg_s,
            'turbine_flow_residual_kg_s': self.turbine_flow_residual_kg_s,
            'compressor_converged': self.compressor_converged,
            'turbine_converged': self.turbine_converged,
            'nozzle_converged': self.nozzle_converged,
            'map_boundary_status': self.map_boundary_status,
            'constraints_all_ok': self.constraints_all_ok,
            'violated_constraints': self.violated_constraints,
            'active_constraints': self.active_constraints,
            'actuator_saturated': self.actuator_saturated,
            'actuator_rate_limited': self.actuator_rate_limited,
            'gas_path_converged': self.gas_path_converged,
            'gas_path_warnings': self.gas_path_warnings,
            'gas_path_iterations': self.gas_path_iterations,
        }


@dataclass
class TransientStateVector:
    """Minimal state vector for numerical integration.
    
    Only the dynamic states that are integrated:
    - omega (shaft angular velocity) [rad/s]
    - w_fuel_actual (actual fuel flow) [kg/s]
    - W_accum (accumulated net shaft work) [J]
    
    All other quantities are algebraic outputs from the quasi-steady
    gas-path evaluation at each time step.
    """
    
    omega_rad_s: float
    w_fuel_actual_kg_s: float
    W_accum_J: float = 0.0
    
    def to_array(self) -> np.ndarray:
        return np.array([self.omega_rad_s, self.w_fuel_actual_kg_s, self.W_accum_J])
    
    @classmethod
    def from_array(cls, arr: np.ndarray) -> 'TransientStateVector':
        return cls(
            omega_rad_s=arr[0], 
            w_fuel_actual_kg_s=arr[1], 
            W_accum_J=arr[2] if len(arr) > 2 else 0.0,
        )


def pack_state(state: TransientState) -> TransientStateVector:
    """Extract integration state vector from full state."""
    return TransientStateVector(
        omega_rad_s=state.omega_rad_s,
        w_fuel_actual_kg_s=state.w_fuel_actual_kg_s,
        W_accum_J=0.0,  # Accumulated work starts at zero
    )


def unpack_state(
    vec: TransientStateVector,
    base_state: TransientState,
) -> TransientState:
    """Reconstruct full state from integration vector + base algebraic state.
    
    The base_state contains all algebraic variables that are recomputed
    at each integration step from the dynamic states.
    """
    new_state = TransientState(
        t_s=base_state.t_s,
        altitude_m=base_state.altitude_m,
        mach=base_state.mach,
        N_rpm=vec.omega_rad_s * 60.0 / (2.0 * np.pi),
        omega_rad_s=vec.omega_rad_s,
        w_fuel_command_kg_s=base_state.w_fuel_command_kg_s,
        w_fuel_actual_kg_s=vec.w_fuel_actual_kg_s,
        throttle=base_state.throttle,
        t4_setpoint_K=base_state.t4_setpoint_K,
        # All other fields copied from base_state (will be recomputed)
        w_air_kg_s=base_state.w_air_kg_s,
        w_fuel_kg_s=base_state.w_fuel_kg_s,
        w_gas_kg_s=base_state.w_gas_kg_s,
        FAR=base_state.FAR,
        T1_K=base_state.T1_K, P1_Pa=base_state.P1_Pa,
        T2_K=base_state.T2_K, P2_Pa=base_state.P2_Pa,
        T3_K=base_state.T3_K, P3_Pa=base_state.P3_Pa,
        T4_K_out=base_state.T4_K_out, P4_Pa=base_state.P4_Pa,
        T_exit_K=base_state.T_exit_K, P_exit_Pa=base_state.P_exit_Pa,
        V_exit_ms=base_state.V_exit_ms, M_exit=base_state.M_exit,
        pr_compressor=base_state.pr_compressor, pr_turbine=base_state.pr_turbine,
        eff_compressor=base_state.eff_compressor, eff_turbine=base_state.eff_turbine,
        W_compressor_W=base_state.W_compressor_W, W_turbine_W=base_state.W_turbine_W,
        W_loss_W=base_state.W_loss_W, net_shaft_power_W=base_state.net_shaft_power_W,
        torque_turbine_Nm=base_state.torque_turbine_Nm, torque_compressor_Nm=base_state.torque_compressor_Nm,
        torque_loss_Nm=base_state.torque_loss_Nm, net_torque_Nm=base_state.net_torque_Nm,
        alpha_rad_s2=base_state.alpha_rad_s2,
        F_gross_N=base_state.F_gross_N, F_ram_drag_N=base_state.F_ram_drag_N,
        F_pressure_N=base_state.F_pressure_N, F_net_N=base_state.F_net_N,
        TSFC_kg_N_s=base_state.TSFC_kg_N_s, specific_thrust_N_kg_s=base_state.specific_thrust_N_kg_s,
        NcMap=base_state.NcMap, WcMap=base_state.WcMap, PRmap_c=base_state.PRmap_c,
        NpMap=base_state.NpMap, WpMap=base_state.WpMap, PRmap_t=base_state.PRmap_t,
        shaft_power_residual_W=base_state.shaft_power_residual_W,
        nozzle_mass_flow_residual_kg_s=base_state.nozzle_mass_flow_residual_kg_s,
        turbine_flow_residual_kg_s=base_state.turbine_flow_residual_kg_s,
        compressor_converged=base_state.compressor_converged,
        turbine_converged=base_state.turbine_converged,
        nozzle_converged=base_state.nozzle_converged,
        map_boundary_status=base_state.map_boundary_status,
        constraint_report=base_state.constraint_report,
        constraints_all_ok=base_state.constraints_all_ok,
        violated_constraints=base_state.violated_constraints,
        active_constraints=base_state.active_constraints,
        actuator_saturated=base_state.actuator_saturated,
        actuator_rate_limited=base_state.actuator_rate_limited,
        gas_path_converged=base_state.gas_path_converged,
        gas_path_warnings=base_state.gas_path_warnings,
        gas_path_iterations=base_state.gas_path_iterations,
    )
    return new_state