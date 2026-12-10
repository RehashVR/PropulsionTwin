"""Steady-state fuel-control and throttle scheduling.

Maps a throttle command deterministically to a physical control request
(turbine-inlet-temperature setpoint), and supports direct FAR / fuel-flow
control. The schedule is configurable; the design T4 limit is preserved as
a hard ceiling. No throttle-to-thrust linearity is assumed.

This phase is steady-state only: no transient dynamics, no PID.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from ..mapped_engine import T4Schedule


@dataclass
class ControlRequest:
    """A deterministic physical control request for one operating condition."""

    altitude_m: float
    mach: float
    throttle: Optional[float] = None        # 0..1 commanded throttle
    t4_setpoint_K: Optional[float] = None   # direct T4 setpoint [K]
    far_request: Optional[float] = None     # direct fuel-air ratio request
    w_fuel_request_kg_s: Optional[float] = None  # direct fuel-flow request [kg/s]
    t4_max_K: Optional[float] = None        # hard T4 ceiling [K]

    def as_dict(self):
        return {
            'altitude_m': self.altitude_m,
            'mach': self.mach,
            'throttle': self.throttle,
            't4_setpoint_K': self.t4_setpoint_K,
            'far_request': self.far_request,
            'w_fuel_request_kg_s': self.w_fuel_request_kg_s,
            't4_max_K': self.t4_max_K,
        }


@dataclass
class ThrottleSchedule:
    """Maps throttle (0..1) to a T4 setpoint, respecting a hard ceiling.

    The schedule is intentionally NOT linear in thrust. Throttle is a pilot
    command; the mapped engine determines the resulting thrust.
    """

    t4_idle_K: float
    t4_max_K: float
    curve: str = 'linear'   # 'linear' or 'quadratic'

    def __call__(self, throttle: float) -> float:
        if not 0.0 <= throttle <= 1.0:
            raise ValueError(f'throttle must be in [0, 1], got {throttle}')
        if self.curve == 'linear':
            frac = throttle
        elif self.curve == 'quadratic':
            frac = throttle * throttle
        else:
            raise ValueError(f'unknown throttle curve: {self.curve}')
        t4 = self.t4_idle_K + frac * (self.t4_max_K - self.t4_idle_K)
        return min(max(t4, self.t4_idle_K), self.t4_max_K)


@dataclass
class FuelControl:
    """Fuel-control mode selection."""

    mode: str = 't4'   # 't4' (T4 setpoint), 'far' (FAR request), or 'wfuel'
    value: float = 0.0  # setpoint value (K or FAR or kg/s)


def default_throttle_schedule(t4_design_K: float, t4_idle_K: float = 900.0) -> ThrottleSchedule:
    """Default throttle schedule: idle T4 -> design T4 as throttle 0 -> 1.

    The idle T4 (900 K) is a provisional engineering assumption, clearly
    flagged as such - it is not a validated combustion limit.
    """
    return ThrottleSchedule(t4_idle_K=t4_idle_K, t4_max_K=t4_design_K)


def map_throttle_to_t4(
    throttle: float,
    schedule: ThrottleSchedule,
    t4_max_K: Optional[float] = None,
) -> float:
    """Convert a throttle command to a T4 setpoint [K] with a hard ceiling.

    Deterministic: same throttle + same schedule -> same T4 setpoint.
    """
    t4 = schedule(throttle)
    if t4_max_K is not None:
        t4 = min(t4, t4_max_K)
    return t4
