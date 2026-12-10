"""Throttle command profiles for transient simulation."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Callable, Tuple

import numpy as np

from propulsiontwin.transient.transient_config import ThrottleCommand, ThrottleCommandType


class ThrottleProfile(ABC):
    """Abstract base class for throttle command profiles."""
    
    @abstractmethod
    def __call__(self, t_s: float) -> float:
        """Evaluate throttle command at time t.
        
        Args:
            t_s: Time [s]
            
        Returns:
            Throttle command [0-1]
        """
        pass
    
    @abstractmethod
    def get_parameters(self) -> Dict[str, Any]:
        """Return profile parameters for serialization."""
        pass


@dataclass
class StepCommand(ThrottleProfile):
    """Step throttle command.
    
    Instant step from initial to final throttle at t_step.
    """
    
    throttle_initial: float = 0.0
    throttle_final: float = 1.0
    t_step_s: float = 0.0
    
    def __call__(self, t_s: float) -> float:
        if t_s < self.t_step_s:
            return self.throttle_initial
        return self.throttle_final
    
    def get_parameters(self) -> Dict[str, Any]:
        return {
            'type': 'step',
            'throttle_initial': self.throttle_initial,
            'throttle_final': self.throttle_final,
            't_step_s': self.t_step_s,
        }


@dataclass
class RampCommand(ThrottleProfile):
    """Linear throttle ramp.
    
    Linear ramp from initial to final throttle over t_ramp.
    """
    
    throttle_initial: float = 0.0
    throttle_final: float = 1.0
    t_ramp_start_s: float = 0.0
    t_ramp_end_s: float = 5.0
    
    def __call__(self, t_s: float) -> float:
        if t_s <= self.t_ramp_start_s:
            return self.throttle_initial
        if t_s >= self.t_ramp_end_s:
            return self.throttle_final
        # Linear interpolation
        frac = (t_s - self.t_ramp_start_s) / (self.t_ramp_end_s - self.t_ramp_start_s)
        return self.throttle_initial + frac * (self.throttle_final - self.throttle_initial)
    
    def get_parameters(self) -> Dict[str, Any]:
        return {
            'type': 'ramp',
            'throttle_initial': self.throttle_initial,
            'throttle_final': self.throttle_final,
            't_ramp_start_s': self.t_ramp_start_s,
            't_ramp_end_s': self.t_ramp_end_s,
        }


@dataclass
class PiecewiseConstantCommand(ThrottleProfile):
    """Piecewise-constant throttle command.
    
    Sequence of (time, throttle) pairs. Throttle is constant
    between specified time points.
    """
    
    # List of (t_s, throttle) pairs, sorted by time
    segments: List[Tuple[float, float]] = field(default_factory=list)
    
    def __post_init__(self):
        # Sort by time
        self.segments = sorted(self.segments, key=lambda x: x[0])
    
    def __call__(self, t_s: float) -> float:
        if not self.segments:
            return 0.0
        
        # Find the segment
        for i, (t, throttle) in enumerate(self.segments):
            if t_s < t:
                if i == 0:
                    return self.segments[0][1]
                return self.segments[i - 1][1]
        
        # Past last segment
        return self.segments[-1][1]
    
    def get_parameters(self) -> Dict[str, Any]:
        return {
            'type': 'piecewise_constant',
            'segments': self.segments,
        }


@dataclass
class CustomCommand(ThrottleProfile):
    """Custom throttle command from callable.
    
    User-provided callable t_s -> throttle.
    """
    
    func: Callable[[float], float]
    
    def __call__(self, t_s: float) -> float:
        return self.func(t_s)
    
    def get_parameters(self) -> Dict[str, Any]:
        return {
            'type': 'custom',
            'function': str(self.func),
        }


def create_throttle_profile(command: ThrottleCommand) -> ThrottleProfile:
    """Factory function to create throttle profile from command specification."""
    
    if command.command_type == ThrottleCommandType.STEP:
        return StepCommand(
            throttle_initial=command.parameters.get('throttle_initial', 0.0),
            throttle_final=command.parameters.get('throttle_final', 1.0),
            t_step_s=command.parameters.get('t_step_s', 0.0),
        )
    
    elif command.command_type == ThrottleCommandType.RAMP:
        return RampCommand(
            throttle_initial=command.parameters.get('throttle_initial', 0.0),
            throttle_final=command.parameters.get('throttle_final', 1.0),
            t_ramp_start_s=command.parameters.get('t_ramp_start_s', 0.0),
            t_ramp_end_s=command.parameters.get('t_ramp_end_s', 5.0),
        )
    
    elif command.command_type == ThrottleCommandType.PIECEWISE_CONSTANT:
        segments = command.parameters.get('segments', [])
        return PiecewiseConstantCommand(segments=segments)
    
    elif command.command_type == ThrottleCommandType.CUSTOM:
        func = command.parameters.get('func')
        if func is None or not callable(func):
            raise ValueError("Custom command requires a callable 'func' parameter")
        return CustomCommand(func=func)
    
    else:
        raise ValueError(f"Unknown throttle command type: {command.command_type}")


def throttle_to_t4(
    throttle: float,
    throttle_schedule: Any,  # ThrottleSchedule
    t4_max_K: Optional[float] = None,
) -> float:
    """Map throttle to T4 setpoint using throttle schedule.
    
    Args:
        throttle: Throttle command [0-1]
        throttle_schedule: Phase 12 ThrottleSchedule
        t4_max_K: Optional T4 ceiling [K]
        
    Returns:
        T4 setpoint [K]
    """
    t4 = throttle_schedule(throttle)
    if t4_max_K is not None:
        t4 = min(t4, t4_max_K)
    return t4