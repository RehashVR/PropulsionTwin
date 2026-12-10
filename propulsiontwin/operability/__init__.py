"""Phase 12: Constraint-aware steady-state engine control and operability.

Builds on the Phase 11 mapped engine-cycle model (design-point calibration,
off-design prediction, component maps, corrected variables). Provides:

- Documented operating limits with provenance (map-data, physical, or
  provisional engineering assumption).
- Constraint evaluation against off-design solver outputs.
- Compressor/turbine operating margins (surge/choke only where genuine map
  data support them).
- Configurable steady-state fuel-control (throttle/T4/FAR) scheduling.
- Requested-net-thrust tracking via a bounded control solver.
- Constraint-aware operating-point selection.
- Steady-state operability envelope generation.
- Persistence (JSON/CSV) and reporting.

This phase is steady-state only: no spool inertia, no transient dynamics,
no PID control.

All quantities are SI internally.
"""

from __future__ import annotations

from .limits import (
    OperatingLimits,
    Limit,
    LimitSource,
    LimitType,
    CompressorLimits,
    TurbineLimits,
    EngineLimits,
    default_limits,
)
from .constraints import ConstraintEvaluation, ConstraintReport, evaluate_constraints
from .control import (
    ControlRequest,
    ThrottleSchedule,
    FuelControl,
    default_throttle_schedule,
    map_throttle_to_t4,
)
from .thrust_tracking import ThrustTrackResult, track_requested_thrust
from .selection import SelectionPolicy, select_operating_point
from .envelope import OperabilityEnvelope, OperabilityPoint, generate_operability_envelope
from .persistence import save_operability_results
from .reporting import format_operability_summary, format_constraint_report

__version__ = '12.0.0'

__all__ = [
    'OperatingLimits', 'Limit', 'LimitSource', 'LimitType',
    'CompressorLimits', 'TurbineLimits', 'EngineLimits', 'default_limits',
    'ConstraintEvaluation', 'ConstraintReport', 'evaluate_constraints',
    'ControlRequest', 'ThrottleSchedule', 'FuelControl',
    'default_throttle_schedule', 'map_throttle_to_t4',
    'ThrustTrackResult', 'track_requested_thrust',
    'SelectionPolicy', 'select_operating_point',
    'OperabilityEnvelope', 'OperabilityPoint', 'generate_operability_envelope',
    'save_operability_results', 'format_operability_summary', 'format_constraint_report',
]
