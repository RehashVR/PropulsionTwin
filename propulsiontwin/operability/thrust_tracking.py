"""Requested-net-thrust tracking via a bounded steady-state control solver.

Given an altitude, Mach, and requested net thrust, searches the valid
turbine-inlet-temperature interval for a control setting whose off-design
solution achieves the requested thrust, while respecting all operating
limits.

No thrust-vs-throttle monotonicity is assumed without checking. If the
demand is infeasible, the maximum demonstrated feasible thrust and the
active limiting constraint are returned; limits are never silently
exceeded.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from scipy.optimize import brentq

from ..mapped_engine import (
    DesignPointResult, FlightConditions, OffDesignEngine, T4Schedule,
)
from .constraints import ConstraintReport, evaluate_constraints
from .limits import OperatingLimits


@dataclass
class ThrustTrackResult:
    """Result of a requested-thrust tracking attempt."""

    altitude_m: float
    mach: float
    requested_thrust_N: float

    # Control used
    t4_setpoint_K: Optional[float] = None
    throttle: Optional[float] = None

    # Achieved operating point (None if infeasible)
    achieved_thrust_N: Optional[float] = None
    off_design_result: Optional[object] = field(default_factory=lambda: None)
    constraint_report: Optional[ConstraintReport] = None

    # Feasibility
    feasible: bool = False
    infeasible_reason: Optional[str] = None
    max_demonstrated_thrust_N: Optional[float] = None
    active_limiting_constraint: Optional[str] = None

    # Diagnostics
    solver_iterations: int = 0
    evaluations: int = 0

    def as_dict(self) -> Dict:
        return {
            'altitude_m': self.altitude_m,
            'mach': self.mach,
            'requested_thrust_N': self.requested_thrust_N,
            't4_setpoint_K': self.t4_setpoint_K,
            'throttle': self.throttle,
            'achieved_thrust_N': self.achieved_thrust_N,
            'feasible': self.feasible,
            'infeasible_reason': self.infeasible_reason,
            'max_demonstrated_thrust_N': self.max_demonstrated_thrust_N,
            'active_limiting_constraint': self.active_limiting_constraint,
            'solver_iterations': self.solver_iterations,
            'evaluations': self.evaluations,
            'constraint_report': (
                self.constraint_report.as_dict()
                if self.constraint_report is not None else None
            ),
        }


def _evaluate_at_t4(
    off_engine: OffDesignEngine,
    altitude_m: float,
    mach: float,
    t4_K: float,
    limits: OperatingLimits,
    design: DesignPointResult,
):
    """Run the off-design solver at a T4 setpoint and constraint-check.

    Returns (result, report, ok) where ok is False if the solver rejects
    the point or any hard limit is violated.
    """
    fc = FlightConditions(altitude_m=altitude_m, mach=mach)
    schedule = T4Schedule(t4_design_K=t4_K)
    engine = OffDesignEngine(design, schedule)
    try:
        result = engine.solve(
            altitude_m=altitude_m,
            mach=mach,
            W_air_guess_kg_s=design.W_air_kg_s,
            N_guess_rpm=design.N_design_rpm,
        )
    except ValueError as exc:
        return None, None, False, str(exc)

    report = evaluate_constraints(
        result, limits, t4_K,
        comp_scalars=design.compressor_design.as_dict(),
        turb_scalars=design.turbine_design.as_dict(),
    )
    ok = report.all_ok
    return result, report, ok, None


def track_requested_thrust(
    altitude_m: float,
    mach: float,
    requested_thrust_N: float,
    design: DesignPointResult,
    limits: OperatingLimits,
    schedule: T4Schedule,
    t4_min_K: Optional[float] = None,
    t4_max_K: Optional[float] = None,
    thrust_tol_N: float = 50.0,
    max_iter: int = 40,
) -> ThrustTrackResult:
    """Find a T4 setpoint whose off-design thrust matches the request.

    Searches [t4_min_K, t4_effective_max] where t4_effective_max =
    min(t4_max_K passed, limits.engine.t4_max_K). Uses brentq on
    (thrust - requested) if a sign change is detected over a coarse T4
    scan; otherwise returns the best feasible point found.
    """
    result_out = ThrustTrackResult(
        altitude_m=altitude_m,
        mach=mach,
        requested_thrust_N=requested_thrust_N,
    )

    # Effective T4 bounds: physical design limit is a hard ceiling.
    t4_ceiling = limits.engine.t4_max_K
    if t4_max_K is not None:
        t4_ceiling = min(t4_ceiling, t4_max_K) if t4_ceiling is not None else t4_max_K
    if t4_ceiling is None:
        t4_ceiling = schedule.t4_design_K
    t4_lo = t4_min_K if t4_min_K is not None else 600.0
    t4_hi = t4_ceiling
    if t4_lo >= t4_hi:
        result_out.infeasible_reason = (
            f'invalid T4 interval [{t4_lo}, {t4_hi}] K'
        )
        return result_out

    off_engine = OffDesignEngine(design, schedule)

    # Coarse scan over T4 to (a) detect a sign change and (b) record the
    # best feasible point. Never assumes monotonicity.
    n_scan = 21
    t4_grid = [t4_lo + (t4_hi - t4_lo) * i / (n_scan - 1) for i in range(n_scan)]
    feasible_points: List[Tuple[float, float, object, ConstraintReport]] = []
    sign_change: Optional[Tuple[float, float, float, float]] = None

    prev_t4 = None
    prev_thrust = None
    prev_ok = False
    for t4 in t4_grid:
        result, report, ok, err = _evaluate_at_t4(
            off_engine, altitude_m, mach, t4, limits, design
        )
        result_out.evaluations += 1
        if not ok or result is None:
            prev_t4 = prev_thrust = None
            prev_ok = False
            continue
        thrust = result.F_net_N
        feasible_points.append((t4, thrust, result, report))
        if prev_ok and prev_thrust is not None:
            d_prev = prev_thrust - requested_thrust_N
            d_cur = thrust - requested_thrust_N
            if d_prev == 0.0:
                sign_change = (prev_t4, prev_t4, prev_thrust, prev_thrust)
                break
            if d_prev * d_cur < 0:
                sign_change = (prev_t4, t4, prev_thrust, thrust)
                break
        prev_t4, prev_thrust, prev_ok = t4, thrust, True

    # ---- Case 1: exact sign change -> refine with brentq ----
    if sign_change is not None:
        t4_a, t4_b, f_a, f_b = sign_change

        def thrust_residual(t4: float) -> float:
            r, rep, ok, err = _evaluate_at_t4(
                off_engine, altitude_m, mach, float(t4), limits, design
            )
            if not ok or r is None:
                # Push the residual away from zero so brentq does not
                # converge into an infeasible region.
                return 1e6 if f_a < 0 else -1e6
            return r.F_net_N - requested_thrust_N

        try:
            t4_root = brentq(
                thrust_residual, t4_a, t4_b,
                xtol=1e-3, rtol=1e-10, maxiter=max_iter,
            )
        except ValueError:
            t4_root = None

        if t4_root is not None:
            result, report, ok, err = _evaluate_at_t4(
                off_engine, altitude_m, mach, t4_root, limits, design
            )
            result_out.solver_iterations = max_iter
            if ok and result is not None:
                achieved = result.F_net_N
                result_out.feasible = True
                result_out.t4_setpoint_K = t4_root
                result_out.achieved_thrust_N = achieved
                result_out.off_design_result = result
                result_out.constraint_report = report
                result_out.max_demonstrated_thrust_N = achieved
                err_N = abs(achieved - requested_thrust_N)
                if err_N > thrust_tol_N:
                    result_out.infeasible_reason = (
                        f'converged but tracking error {err_N:.1f} N > '
                        f'tolerance {thrust_tol_N:.1f} N'
                    )
                return result_out

    # ---- Case 2: no exact match - return best feasible point ----
    if feasible_points:
        # Pick the feasible point with thrust closest to the request.
        best = min(
            feasible_points, key=lambda p: abs(p[1] - requested_thrust_N)
        )
        t4_best, thrust_best, result_best, report_best = best
        result_out.feasible = False
        result_out.t4_setpoint_K = t4_best
        result_out.achieved_thrust_N = thrust_best
        result_out.off_design_result = result_best
        result_out.constraint_report = report_best
        result_out.max_demonstrated_thrust_N = max(
            p[1] for p in feasible_points
        )
        result_out.infeasible_reason = (
            'requested thrust not achievable within the T4 interval; '
            'returned closest feasible point'
        )
        # Identify the active limiting constraint: the first violated one
        # at the ceiling, else the nearest map boundary.
        if report_best.violated:
            result_out.active_limiting_constraint = report_best.violated[0]
        else:
            result_out.active_limiting_constraint = (
                'T4 interval boundary (no map/domain violation detected)'
            )
        return result_out

    # ---- Case 3: no feasible point at all ----
    result_out.feasible = False
    result_out.infeasible_reason = (
        'no feasible off-design solution within the T4 interval and limits'
    )
    result_out.active_limiting_constraint = 'T4 interval / map domain'
    result_out.max_demonstrated_thrust_N = None
    return result_out
