"""Fuel actuator dynamics for transient simulation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Callable

import numpy as np

from propulsiontwin.constants import CP_AIR, CP_GAS, GAMMA_AIR, GAMMA_GAS, R_AIR, R_GAS, LHV
from propulsiontwin.transient.transient_config import ActuatorConfig


@dataclass
class ActuatorResult:
    """Result from fuel actuator evaluation."""
    
    # Inputs (echoed)
    t_s: float
    w_fuel_command_kg_s: float
    
    # State
    w_fuel_actual_kg_s: float
    dw_fuel_dt_kg_s2: float
    
    # Limits
    saturated: bool = False
    rate_limited: bool = False
    saturated_min: bool = False
    saturated_max: bool = False
    rate_limited_accel: bool = False
    rate_limited_decel: bool = False
    
    def as_dict(self) -> Dict[str, Any]:
        return {
            't_s': self.t_s,
            'w_fuel_command_kg_s': self.w_fuel_command_kg_s,
            'w_fuel_actual_kg_s': self.w_fuel_actual_kg_s,
            'dw_fuel_dt_kg_s2': self.dw_fuel_dt_kg_s2,
            'saturated': self.saturated,
            'rate_limited': self.rate_limited,
            'saturated_min': self.saturated_min,
            'saturated_max': self.saturated_max,
            'rate_limited_accel': self.rate_limited_accel,
            'rate_limited_decel': self.rate_limited_decel,
        }


class FuelActuator:
    """Fuel actuator dynamics model.
    
    First-order lag with rate and flow bounds:
    
    τ * dw_fuel/dt = w_fuel_command - w_fuel_actual
    
    Subject to:
    - w_fuel_min <= w_fuel_actual <= w_fuel_max
    - dw_fuel/dt_min <= dw_fuel/dt <= dw_fuel/dt_max
    - Optional separate acceleration/deceleration rate limits
    
    The actuator output is the actual fuel flow that reaches the combustor.
    """
    
    def __init__(self, config: ActuatorConfig):
        self.config = config
        self.w_fuel_actual_kg_s = config.w_fuel_initial_kg_s
        self.last_t_s = 0.0
    
    def reset(self, w_fuel_initial_kg_s: Optional[float] = None):
        """Reset actuator to initial state."""
        if w_fuel_initial_kg_s is not None:
            self.w_fuel_actual_kg_s = w_fuel_initial_kg_s
        else:
            self.w_fuel_actual_kg_s = self.config.w_fuel_initial_kg_s
        self.last_t_s = 0.0
    
    def evaluate(
        self,
        t_s: float,
        w_fuel_command_kg_s: float,
        dt_s: Optional[float] = None,
    ) -> ActuatorResult:
        """Evaluate actuator response to commanded fuel flow.
        
        Args:
            t_s: Current time [s]
            w_fuel_command_kg_s: Commanded fuel flow [kg/s]
            dt_s: Time step [s]. If None, uses t_s - last_t_s.
            
        Returns:
            ActuatorResult with actual fuel flow and rate.
        """
        if dt_s is None:
            dt_s = t_s - self.last_t_s
        if dt_s <= 0:
            dt_s = 1e-6
        
        # Clamp commanded fuel flow to physical bounds
        w_cmd = np.clip(
            w_fuel_command_kg_s,
            self.config.w_fuel_min_kg_s,
            self.config.w_fuel_max_kg_s,
        )
        
        # First-order response: τ * dw/dt = w_cmd - w_actual
        # Analytical solution: w_actual(t+dt) = w_cmd + (w_actual - w_cmd) * exp(-dt/τ)
        tau = self.config.tau_s
        w_unclamped = w_cmd + (self.w_fuel_actual_kg_s - w_cmd) * np.exp(-dt_s / tau)
        
        # Apply flow bounds
        w_clamped = np.clip(
            w_unclamped,
            self.config.w_fuel_min_kg_s,
            self.config.w_fuel_max_kg_s,
        )
        
        # Compute rate
        dw_dt = (w_clamped - self.w_fuel_actual_kg_s) / dt_s
        
        # Apply rate limits
        if self.config.use_separate_rates and self.config.dw_fuel_dt_accel_kg_s2 is not None and self.config.dw_fuel_dt_decel_kg_s2 is not None:
            rate_max = self.config.dw_fuel_dt_accel_kg_s2 if w_clamped >= self.w_fuel_actual_kg_s else self.config.dw_fuel_dt_decel_kg_s2
            rate_min = self.config.dw_fuel_dt_decel_kg_s2 if w_clamped >= self.w_fuel_actual_kg_s else self.config.dw_fuel_dt_accel_kg_s2
        else:
            rate_max = self.config.dw_fuel_dt_max_kg_s2
            rate_min = self.config.dw_fuel_dt_min_kg_s2
        
        # Check rate limits
        rate_limited = False
        rate_limited_accel = False
        rate_limited_decel = False
        
        if dw_dt > rate_max:
            dw_dt = rate_max
            rate_limited = True
            rate_limited_accel = True
        elif dw_dt < rate_min:
            dw_dt = rate_min
            rate_limited = True
            rate_limited_decel = True
        
        # Apply rate-limited change
        w_final = self.w_fuel_actual_kg_s + dw_dt * dt_s
        
        # Final bounds check
        w_final = np.clip(
            w_final,
            self.config.w_fuel_min_kg_s,
            self.config.w_fuel_max_kg_s,
        )
        
        # Track saturation
        saturated = False
        saturated_min = False
        saturated_max = False
        
        if w_final <= self.config.w_fuel_min_kg_s + 1e-9:
            saturated = True
            saturated_min = True
        elif w_final >= self.config.w_fuel_max_kg_s - 1e-9:
            saturated = True
            saturated_max = True
        
        # Update state
        self.w_fuel_actual_kg_s = w_final
        self.last_t_s = t_s
        
        return ActuatorResult(
            t_s=t_s,
            w_fuel_command_kg_s=w_fuel_command_kg_s,
            w_fuel_actual_kg_s=self.w_fuel_actual_kg_s,
            dw_fuel_dt_kg_s2=dw_dt,
            saturated=saturated,
            rate_limited=rate_limited,
            saturated_min=saturated_min,
            saturated_max=saturated_max,
            rate_limited_accel=rate_limited_accel,
            rate_limited_decel=rate_limited_decel,
        )
    
    def get_state(self) -> Dict[str, float]:
        """Get current actuator state."""
        return {
            'w_fuel_actual_kg_s': self.w_fuel_actual_kg_s,
            'last_t_s': self.last_t_s,
        }
    
    def set_state(self, w_fuel_actual_kg_s: float, t_s: float = 0.0):
        """Set actuator state directly."""
        self.w_fuel_actual_kg_s = np.clip(
            w_fuel_actual_kg_s,
            self.config.w_fuel_min_kg_s,
            self.config.w_fuel_max_kg_s,
        )
        self.last_t_s = t_s
    
    def analytical_step_response(self, t_s: float, w_cmd: float) -> float:
        """Analytical step response for verification (no limits)."""
        return w_cmd + (self.w_fuel_actual_kg_s - w_cmd) * np.exp(-t_s / self.config.tau_s)


def create_actuator_from_design(
    design_result: Any,  # DesignPointResult
    tau_s: float = 0.1,
    rate_limit_kg_s2: float = 5.0,
    w_fuel_min_kg_s: float = 0.0,
    w_fuel_max_kg_s: float = 2.0,
    tau_provenance: str = "illustrative",
    rate_limit_provenance: str = "illustrative",
) -> FuelActuator:
    """Create actuator with parameters derived from design point."""
    
    config = ActuatorConfig(
        tau_s=tau_s,
        w_fuel_min_kg_s=w_fuel_min_kg_s,
        w_fuel_max_kg_s=w_fuel_max_kg_s,
        dw_fuel_dt_max_kg_s2=rate_limit_kg_s2,
        dw_fuel_dt_min_kg_s2=-rate_limit_kg_s2,
        tau_provenance=tau_provenance,
        rate_limit_provenance=rate_limit_provenance,
    )
    
    actuator = FuelActuator(config)
    # Initialize at design fuel flow
    actuator.reset(design_result.W_fuel_kg_s)
    
    return actuator