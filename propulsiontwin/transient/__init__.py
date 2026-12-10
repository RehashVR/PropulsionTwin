"""Phase 13: Transient turbojet engine dynamics and time-domain simulation.

Extends the Phase 11/12 steady-state mapped engine-cycle model into the time domain
with explicit rotor dynamics, fuel-actuator dynamics, and quasi-steady gas-path evaluation.

Architecture:
- transient_config: Configuration dataclasses for transient simulation
- state: Dynamic state definitions (spool, actuator, control)
- gas_path: Quasi-steady gas-path evaluation at fixed shaft speed
- actuator: Fuel actuator dynamics (first-order lag + rate limits)
- spool_dynamics: Spool inertia and torque balance
- throttle: Throttle command profiles (step, ramp, custom)
- integration: Numerical integration (SciPy solve_ivp)
- constraints: Phase 12 constraint monitoring during transients
- metrics: Transient response metrics and energy balance
- simulation: Main simulation orchestrator
- cli: Command-line interface for transient simulation
"""

from __future__ import annotations

from .transient_config import (
    TransientConfig,
    SpoolConfig,
    ActuatorConfig,
    ThrottleCommand,
    SimulationConfig,
    ThrottleCommandType,
)

from .state import (
    TransientState,
    TransientStateVector,
    pack_state,
    unpack_state,
)

from .gas_path import (
    TransientGasPath,
    GasPathResult,
)

from .actuator import (
    FuelActuator,
    ActuatorResult,
    create_actuator_from_design,
)

from .spool_dynamics import (
    SpoolDynamics,
    SpoolResult,
    create_spool_from_design,
    estimate_spool_inertia_from_design,
)

from .throttle import (
    ThrottleProfile,
    StepCommand,
    RampCommand,
    PiecewiseConstantCommand,
    CustomCommand,
    create_throttle_profile,
    throttle_to_t4,
)

from .integration import (
    TransientIntegrator,
    IntegrationResult,
)

from .constraints import (
    TransientConstraintMonitor,
    ConstraintEvent,
)

from .metrics import (
    TransientMetrics,
    ResponseMetrics,
    EnergyBalance,
)

from .simulation import (
    TransientSimulation,
    SimulationResult,
    run_acceleration,
    run_deceleration,
    run_throttle_ramp,
)

from .persistence import (
    save_transient_results,
    save_simulation_config,
)

from .reporting import (
    format_transient_summary,
    format_response_metrics,
)

__version__ = '13.0.0'

__all__ = [
    # Configuration
    'TransientConfig',
    'SpoolConfig',
    'ActuatorConfig',
    'ThrottleCommand',
    'ThrottleCommandType',
    'SimulationConfig',
    # State
    'TransientState',
    'TransientStateVector',
    'pack_state',
    'unpack_state',
    # Gas path
    'TransientGasPath',
    'GasPathResult',
    # Actuator
    'FuelActuator',
    'ActuatorResult',
    'create_actuator_from_design',
    # Spool dynamics
    'SpoolDynamics',
    'SpoolResult',
    'create_spool_from_design',
    'estimate_spool_inertia_from_design',
    # Throttle
    'ThrottleProfile',
    'StepCommand',
    'RampCommand',
    'PiecewiseConstantCommand',
    'CustomCommand',
    'create_throttle_profile',
    'throttle_to_t4',
    # Integration
    'ThrottleProfile',
    'StepCommand',
    'RampCommand',
    'PiecewiseConstantCommand',
    'CustomCommand',
    # Integration
    'TransientIntegrator',
    'IntegrationResult',
    # Constraints
    'TransientConstraintMonitor',
    'ConstraintEvent',
    # Metrics
    'TransientMetrics',
    'ResponseMetrics',
    'EnergyBalance',
    # Simulation
    'TransientSimulation',
    'SimulationResult',
    'run_acceleration',
    'run_deceleration',
    'run_throttle_ramp',
    # Persistence
    'save_transient_results',
    'save_simulation_config',
    # Reporting
    'format_transient_summary',
    'format_response_metrics',
]