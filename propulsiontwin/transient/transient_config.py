"""Transient simulation configuration dataclasses."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Callable
from enum import Enum

from propulsiontwin.mapped_engine import FlightConditions
from propulsiontwin.mapped_engine.off_design import T4Schedule
from propulsiontwin.operability import OperatingLimits, ThrottleSchedule


class ThrottleCommandType(Enum):
    """Type of throttle command profile."""
    STEP = "step"
    RAMP = "ramp"
    PIECEWISE_CONSTANT = "piecewise_constant"
    CUSTOM = "custom"


@dataclass
class ThrottleCommand:
    """Throttle command specification."""
    
    command_type: ThrottleCommandType
    # For STEP: throttle_final, time_step
    # For RAMP: throttle_initial, throttle_final, t_ramp
    # For PIECEWISE_CONSTANT: list of (t, throttle) pairs
    # For CUSTOM: callable(t) -> throttle
    parameters: Dict[str, Any] = field(default_factory=dict)
    
    def __post_init__(self):
        if isinstance(self.command_type, str):
            self.command_type = ThrottleCommandType(self.command_type)


@dataclass
class SpoolConfig:
    """Spool inertia and mechanical loss configuration.
    
    The spool inertia J is a REQUIRED parameter with explicit provenance.
    If no engine-specific value is available, provide illustrative values
    and document the assumption clearly.
    """
    
    # Spool polar moment of inertia [kg·m²] - REQUIRED, no default
    J_kg_m2: float
    
    # Mechanical loss model
    # Option 1: eta_mech (from Phase 11, default 0.99)
    #   P_loss = W_comp * (1/eta_mech - 1)
    # Option 2: Explicit loss torque (N·m) or loss power (W) as function of N
    eta_mech: float = 0.99
    loss_model: str = "eta_mech"  # "eta_mech" | "constant_power" | "constant_torque" | "custom"
    loss_constant: float = 0.0  # W or N·m depending on loss_model
    loss_custom: Optional[Callable[[float], float]] = None  # N -> W or N·m
    
    # Provenance tracking
    J_provenance: str = "illustrative"  # "engine_spec" | "scaled_estimate" | "illustrative"
    J_source_doc: str = ""
    
    def __post_init__(self):
        if self.J_kg_m2 <= 0:
            raise ValueError("Spool inertia J_kg_m2 must be positive")
        if self.eta_mech <= 0 or self.eta_mech > 1:
            raise ValueError("eta_mech must be in (0, 1]")
        if self.loss_model not in ("eta_mech", "constant_power", "constant_torque", "custom"):
            raise ValueError(f"Unknown loss_model: {self.loss_model}")


@dataclass
class ActuatorConfig:
    """Fuel actuator dynamics configuration.
    
    First-order lag with rate and flow bounds.
    """
    
    # Actuator time constant [s]
    tau_s: float = 0.1
    
    # Fuel flow bounds [kg/s]
    w_fuel_min_kg_s: float = 0.0
    w_fuel_max_kg_s: float = 2.0
    
    # Rate limits [kg/s²]
    dw_fuel_dt_max_kg_s2: float = 5.0   # Maximum increase rate
    dw_fuel_dt_min_kg_s2: float = -5.0  # Maximum decrease rate (negative)
    
    # Separate acceleration/deceleration rate limits (optional)
    use_separate_rates: bool = False
    dw_fuel_dt_accel_kg_s2: Optional[float] = None
    dw_fuel_dt_decel_kg_s2: Optional[float] = None
    
    # Initial actual fuel flow [kg/s]
    w_fuel_initial_kg_s: float = 0.0
    
    # Provenance
    tau_provenance: str = "illustrative"
    rate_limit_provenance: str = "illustrative"
    
    def __post_init__(self):
        if self.tau_s <= 0:
            raise ValueError("Actuator time constant tau_s must be positive")
        if self.w_fuel_min_kg_s < 0:
            raise ValueError("Minimum fuel flow must be non-negative")
        if self.w_fuel_max_kg_s <= self.w_fuel_min_kg_s:
            raise ValueError("Maximum fuel flow must exceed minimum")
        if self.dw_fuel_dt_max_kg_s2 < 0:
            raise ValueError("Maximum increase rate must be non-negative")
        if self.dw_fuel_dt_min_kg_s2 > 0:
            raise ValueError("Maximum decrease rate must be non-positive")


@dataclass
class SimulationConfig:
    """Transient simulation configuration."""
    
    # Initial steady-state operating point (must be a valid Phase 12 result)
    initial_conditions: Dict[str, Any]  # Contains OffDesignResult or equivalent
    
    # Flight conditions (can be constant or time-varying)
    flight_conditions: FlightConditions
    
    # Throttle command profile
    throttle_command: ThrottleCommand
    
    # Spool configuration
    spool: SpoolConfig
    
    # Actuator configuration
    actuator: ActuatorConfig
    
    # Throttle schedule (Phase 12)
    throttle_schedule: ThrottleSchedule
    
    # Operating limits (Phase 12)
    limits: OperatingLimits
    
    # Design point result (for map scalars, geometry)
    design_result: Any  # DesignPointResult
    
    # Integration settings
    t_start_s: float = 0.0
    t_end_s: float = 10.0
    dt_max_s: float = 0.01
    rtol: float = 1e-6
    atol: float = 1e-9
    method: str = "RK45"  # "RK45", "DOP853", "Radau", "BDF", "LSODA"
    
    # Event handling
    stop_on_map_exit: bool = True
    stop_on_constraint_violation: bool = True
    stop_on_actuator_saturation: bool = False
    
    # Output
    save_time_history: bool = True
    output_interval_s: float = 0.01
    
    def __post_init__(self):
        if self.t_end_s <= self.t_start_s:
            raise ValueError("t_end_s must be greater than t_start_s")
        if self.dt_max_s <= 0:
            raise ValueError("dt_max_s must be positive")
        if self.rtol <= 0 or self.atol < 0:
            raise ValueError("Tolerances must be positive")
        if self.method not in ("RK45", "DOP853", "Radau", "BDF", "LSODA"):
            raise ValueError(f"Unknown integration method: {self.method}")


@dataclass
class TransientConfig:
    """Complete transient simulation configuration container."""
    
    simulation: SimulationConfig
    
    # Metadata
    name: str = "transient_simulation"
    description: str = ""
    tags: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary (excluding callables)."""
        # Custom serialization for non-serializable fields
        return {
            'simulation': self._serialize_simulation(self.simulation),
            'name': self.name,
            'description': self.description,
            'tags': self.tags,
        }
    
    def _serialize_simulation(self, sim: SimulationConfig) -> Dict[str, Any]:
        return {
            'initial_conditions': str(type(sim.initial_conditions)),
            'flight_conditions': sim.flight_conditions.as_dict() if hasattr(sim.flight_conditions, 'as_dict') else str(sim.flight_conditions),
            'throttle_command': {
                'type': sim.throttle_command.command_type.value,
                'parameters': {k: v for k, v in sim.throttle_command.parameters.items() if not callable(v)}
            },
            'spool': {
                'J_kg_m2': sim.spool.J_kg_m2,
                'eta_mech': sim.spool.eta_mech,
                'loss_model': sim.spool.loss_model,
                'loss_constant': sim.spool.loss_constant,
                'J_provenance': sim.spool.J_provenance,
                'J_source_doc': sim.spool.J_source_doc,
            },
            'actuator': {
                'tau_s': sim.actuator.tau_s,
                'w_fuel_min_kg_s': sim.actuator.w_fuel_min_kg_s,
                'w_fuel_max_kg_s': sim.actuator.w_fuel_max_kg_s,
                'dw_fuel_dt_max_kg_s2': sim.actuator.dw_fuel_dt_max_kg_s2,
                'dw_fuel_dt_min_kg_s2': sim.actuator.dw_fuel_dt_min_kg_s2,
                'use_separate_rates': sim.actuator.use_separate_rates,
                'tau_provenance': sim.actuator.tau_provenance,
                'rate_limit_provenance': sim.actuator.rate_limit_provenance,
            },
            'throttle_schedule': str(type(sim.throttle_schedule)),
            'limits': str(type(sim.limits)),
            'design_result': str(type(sim.design_result)),
            't_start_s': sim.t_start_s,
            't_end_s': sim.t_end_s,
            'dt_max_s': sim.dt_max_s,
            'rtol': sim.rtol,
            'atol': sim.atol,
            'method': sim.method,
            'stop_on_map_exit': sim.stop_on_map_exit,
            'stop_on_constraint_violation': sim.stop_on_constraint_violation,
            'stop_on_actuator_saturation': sim.stop_on_actuator_saturation,
            'save_time_history': sim.save_time_history,
            'output_interval_s': sim.output_interval_s,
        }