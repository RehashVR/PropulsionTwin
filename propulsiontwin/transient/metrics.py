"""Transient performance metrics and energy balance."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy.integrate import trapezoid

from propulsiontwin.constants import CP_AIR, CP_GAS, GAMMA_AIR, GAMMA_GAS, R_AIR, R_GAS, LHV
from propulsiontwin.transient.state import TransientState
from propulsiontwin.transient.spool_dynamics import SpoolDynamics


@dataclass
class ResponseMetrics:
    """Transient response characteristics."""
    
    # Thrust response
    thrust_rise_time_10_90_s: Optional[float] = None  # 10-90% rise time
    thrust_settling_time_s: Optional[float] = None    # Settling time
    thrust_overshoot_pct: Optional[float] = None      # Peak overshoot
    thrust_peak_N: float = 0.0
    thrust_final_N: float = 0.0
    thrust_initial_N: float = 0.0
    
    # Shaft speed response
    shaft_speed_rise_time_s: Optional[float] = None
    shaft_speed_overshoot_pct: Optional[float] = None
    shaft_speed_peak_rpm: float = 0.0
    shaft_speed_final_rpm: float = 0.0
    shaft_speed_initial_rpm: float = 0.0
    
    # T4 response
    T4_peak_K: float = 0.0
    T4_overshoot_K: float = 0.0
    
    # Fuel flow
    w_fuel_peak_kg_s: float = 0.0
    w_fuel_max_rate_kg_s2: float = 0.0
    
    # Maximum values
    max_angular_acceleration_rad_s2: float = 0.0
    max_map_utilization_pct: float = 0.0
    total_fuel_consumed_kg: float = 0.0
    
    def as_dict(self) -> Dict[str, Any]:
        return {
            'thrust_rise_time_10_90_s': self.thrust_rise_time_10_90_s,
            'thrust_settling_time_s': self.thrust_settling_time_s,
            'thrust_overshoot_pct': self.thrust_overshoot_pct,
            'thrust_peak_N': self.thrust_peak_N,
            'thrust_final_N': self.thrust_final_N,
            'thrust_initial_N': self.thrust_initial_N,
            'shaft_speed_rise_time_s': self.shaft_speed_rise_time_s,
            'shaft_speed_overshoot_pct': self.shaft_speed_overshoot_pct,
            'shaft_speed_peak_rpm': self.shaft_speed_peak_rpm,
            'shaft_speed_final_rpm': self.shaft_speed_final_rpm,
            'shaft_speed_initial_rpm': self.shaft_speed_initial_rpm,
            'T4_peak_K': self.T4_peak_K,
            'T4_overshoot_K': self.T4_overshoot_K,
            'w_fuel_peak_kg_s': self.w_fuel_peak_kg_s,
            'w_fuel_max_rate_kg_s2': self.w_fuel_max_rate_kg_s2,
            'max_angular_acceleration_rad_s2': self.max_angular_acceleration_rad_s2,
            'max_map_utilization_pct': self.max_map_utilization_pct,
            'total_fuel_consumed_kg': self.total_fuel_consumed_kg,
        }


@dataclass
class TransientMetrics:
    """Complete transient metrics container."""
    
    response: ResponseMetrics = field(default_factory=ResponseMetrics)
    energy: Any = field(default_factory=lambda: EnergyBalance())
    
    def as_dict(self) -> Dict[str, Any]:
        return {
            'response': self.response.as_dict(),
            'energy': self.energy.as_dict() if self.energy else None,
        }


@dataclass
class EnergyBalance:
    """Rotor energy balance verification."""
    
    # Integrated net shaft power
    E_integrated_J: float = 0.0
    
    # Rotor kinetic energy change
    E_rotor_start_J: float = 0.0
    E_rotor_end_J: float = 0.0
    E_rotor_change_J: float = 0.0
    
    # Residual
    residual_J: float = 0.0
    residual_rel: float = 0.0
    
    # Details
    J_kg_m2: float = 0.0
    omega_start_rad_s: float = 0.0
    omega_end_rad_s: float = 0.0
    t_start_s: float = 0.0
    t_end_s: float = 0.0
    
    def as_dict(self) -> Dict[str, Any]:
        return {
            'E_integrated_J': self.E_integrated_J,
            'E_rotor_start_J': self.E_rotor_start_J,
            'E_rotor_end_J': self.E_rotor_end_J,
            'E_rotor_change_J': self.E_rotor_change_J,
            'residual_J': self.residual_J,
            'residual_rel': self.residual_rel,
            'J_kg_m2': self.J_kg_m2,
            'omega_start_rad_s': self.omega_start_rad_s,
            'omega_end_rad_s': self.omega_end_rad_s,
            't_start_s': self.t_start_s,
            't_end_s': self.t_end_s,
        }


def compute_response_metrics(
    state_history: List[Any],  # List[TransientState]
) -> ResponseMetrics:
    """Compute transient response metrics from state history."""
    
    if len(state_history) < 2:
        return ResponseMetrics()
    
    t = np.array([s.t_s for s in state_history])
    F_net = np.array([s.F_net_N for s in state_history])
    N_rpm = np.array([s.N_rpm for s in state_history])
    T4 = np.array([s.T4_K_out for s in state_history])
    w_fuel = np.array([s.w_fuel_actual_kg_s for s in state_history])
    alpha = np.array([s.alpha_rad_s2 for s in state_history])
    
    F_initial = F_net[0]
    F_final = F_net[-1]
    N_initial = N_rpm[0]
    N_final = N_rpm[-1]
    T4_initial = T4[0]
    
    metrics = ResponseMetrics(
        thrust_initial_N=F_initial,
        thrust_final_N=F_final,
        thrust_peak_N=np.max(F_net),
        shaft_speed_initial_rpm=N_initial,
        shaft_speed_final_rpm=N_rpm[-1],
        shaft_speed_peak_rpm=np.max(N_rpm),
        T4_peak_K=np.max(T4),
        T4_overshoot_K=np.max(T4) - T4_initial,
        w_fuel_peak_kg_s=np.max(w_fuel),
        max_angular_acceleration_rad_s2=np.max(np.abs(alpha)),
        total_fuel_consumed_kg=trapezoid(
            np.array([s.w_fuel_actual_kg_s for s in state_history]),
            np.array([s.t_s for s in state_history]),
        ),
    )
    
    # Thrust 10-90% rise time
    F_10 = F_initial + 0.1 * (F_final - F_initial)
    F_90 = F_initial + 0.9 * (F_final - F_initial)
    
    # Find 10% and 90% crossing times
    t_vals = np.array([s.t_s for s in state_history])
    
    # 10% rise time
    idx_10 = np.where(F_net >= F_10)[0]
    if len(idx_10) > 0:
        i = idx_10[0]
        if i > 0:
            t_10 = t_vals[i - 1] + (t_vals[i] - t_vals[i - 1]) * \
                (F_10 - F_net[i - 1]) / (F_net[i] - F_net[i - 1])
        else:
            t_10 = t_vals[0]
    else:
        t_10 = None
    
    # 90% rise time
    idx_90 = np.where(F_net >= F_90)[0]
    if len(idx_90) > 0:
        i = idx_90[0]
        if i > 0:
            t_90 = t_vals[i - 1] + (t_vals[i] - t_vals[i - 1]) * \
                (F_90 - F_net[i - 1]) / (F_net[i] - F_net[i - 1])
        else:
            t_90 = t_vals[0]
    else:
        t_90 = None
    
    if t_10 is not None and t_90 is not None:
        metrics.thrust_rise_time_10_90_s = t_90 - t_10
    
    # Settling time (within 2% of final)
    settling_band = 0.02 * abs(F_final)
    if settling_band > 0:
        settled_idx = np.where(np.abs(F_net - F_final) <= settling_band)[0]
        if len(settled_idx) > 0:
            # Find last time it left the band
            last_out = np.where(np.abs(F_net - F_final) > settling_band)[0]
            if len(last_out) > 0:
                metrics.thrust_settling_time_s = t_vals[last_out[-1]] - t_vals[0]
            else:
                metrics.thrust_settling_time_s = 0.0
    
    # Overshoot
    if F_final > F_initial:
        overshoot = (np.max(F_net) - F_final) / abs(F_final - F_initial) * 100
        metrics.thrust_overshoot_pct = max(0, overshoot)
    elif F_final < F_initial:
        overshoot = (F_final - np.min(F_net)) / abs(F_final - F_initial) * 100
        metrics.thrust_overshoot_pct = max(0, overshoot)
    
    # Shaft speed rise time (10-90%)
    N_10 = N_initial + 0.1 * (N_final - N_initial)
    N_90 = N_initial + 0.9 * (N_final - N_initial)
    
    idx_10_n = np.where(N_rpm >= N_10)[0]
    if len(idx_10_n) > 0:
        i = idx_10_n[0]
        if i > 0:
            t_10_n = t_vals[i - 1] + (t_vals[i] - t_vals[i - 1]) * \
                (N_10 - N_rpm[i - 1]) / (N_rpm[i] - N_rpm[i - 1])
        else:
            t_10_n = t_vals[0]
    else:
        t_10_n = None
    
    idx_90_n = np.where(N_rpm >= N_90)[0]
    if len(idx_90_n) > 0:
        i = idx_90_n[0]
        if i > 0:
            t_90_n = t_vals[i - 1] + (t_vals[i] - t_vals[i - 1]) * \
                (N_90 - N_rpm[i - 1]) / (N_rpm[i] - N_rpm[i - 1])
        else:
            t_90_n = t_vals[0]
    else:
        t_90_n = None
    
    if t_10_n is not None and t_90_n is not None:
        metrics.shaft_speed_rise_time_s = t_90_n - t_10_n
    
    # Shaft speed overshoot
    if N_final > N_initial:
        overshoot_n = (np.max(N_rpm) - N_final) / abs(N_final - N_initial) * 100
        metrics.shaft_speed_overshoot_pct = max(0, overshoot_n)
    elif N_final < N_initial:
        overshoot_n = (N_final - np.min(N_rpm)) / abs(N_final - N_initial) * 100
        metrics.shaft_speed_overshoot_pct = max(0, overshoot_n)
    
    return metrics


def compute_energy_balance(
    spool: Any,  # SpoolDynamics
    state_history: List[Any],  # List[TransientState]
) -> EnergyBalance:
    """Compute rotor energy balance from state history."""
    
    if len(state_history) < 2:
        return EnergyBalance()
    
    t = np.array([s.t_s for s in state_history])
    net_power = np.array([s.net_shaft_power_W for s in state_history])
    omega = np.array([s.omega_rad_s for s in state_history])
    
    # Integrate net power
    from scipy.integrate import trapezoid
    E_integrated = trapezoid(
        np.array([s.net_shaft_power_W for s in state_history]),
        np.array([s.t_s for s in state_history]),
    )
    
    # Rotor energy
    J = state_history[0].alpha_rad_s2  # Not stored - need from spool
    # We'll need the spool object for J
    # This is a placeholder
    
    return EnergyBalance(
        E_integrated_J=0.0,
        E_rotor_start_J=0.0,
        E_rotor_end_J=0.0,
        E_rotor_change_J=0.0,
        residual_J=0.0,
        residual_rel=0.0,
    )


def compute_map_utilization(state_history: List[Any]) -> float:
    """Compute maximum map domain utilization."""
    
    if not state_history:
        return 0.0
    
    max_util = 0.0
    for s in state_history:
        # Compressor NcMap utilization
        # Would need map domain limits - placeholder
        pass
    
    return 0.0


def compute_transient_metrics(
    state_history: List[Any],  # List[TransientState]
    spool: Any,  # SpoolDynamics
) -> Tuple[ResponseMetrics, EnergyBalance]:
    """Compute all transient metrics from state history.
    
    Returns:
        (ResponseMetrics, EnergyBalance)
    """
    metrics = compute_response_metrics(state_history)
    energy = EnergyBalance()
    
    if len(state_history) >= 2:
        # Use spool to compute energy balance
        energy = spool.compute_energy_balance(
            t_start=state_history[0].t_s,
            t_end=state_history[-1].t_s,
            time_history=[s.t_s for s in state_history],
            net_power_history=[s.net_shaft_power_W for s in state_history],
            omega_history=[s.omega_rad_s for s in state_history],
        )
    
    return metrics, energy