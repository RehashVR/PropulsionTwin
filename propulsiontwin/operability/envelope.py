"""Steady-state operability envelope generation.

Evaluates the mapped engine over a grid of altitudes, Mach numbers, and
throttle commands (mapped to T4 setpoints). For each condition records the
complete operating-point record plus constraint report. Unsupported flight
conditions are preserved with their rejection reasons.

Does not manufacture operating points outside the map domain.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ..mapped_engine import (
    DesignPointResult, FlightConditions, OffDesignEngine, OffDesignResult,
    T4Schedule,
)
from .control import ThrottleSchedule
from .constraints import ConstraintReport, evaluate_constraints
from .limits import OperatingLimits


@dataclass
class OperabilityPoint:
    """Single point in the operability envelope."""

    altitude_m: float
    mach: float
    throttle: float
    t4_setpoint_K: float
    result: Optional[OffDesignResult] = None
    constraint_report: Optional[ConstraintReport] = None
    error: Optional[str] = None

    @property
    def feasible(self) -> bool:
        return (
            self.result is not None
            and self.result.converged
            and self.constraint_report is not None
            and self.constraint_report.all_ok
        )

    def as_dict(self) -> Dict[str, Any]:
        if self.result is None:
            return {
                'altitude_m': self.altitude_m,
                'mach': self.mach,
                'throttle': self.throttle,
                't4_setpoint_K': self.t4_setpoint_K,
                'feasible': False,
                'error': self.error,
            }
        r = self.result
        return {
            'altitude_m': r.altitude_m,
            'mach': r.mach,
            'throttle': self.throttle,
            't4_setpoint_K': self.t4_setpoint_K,
            'feasible': self.feasible,
            'W_air_kg_s': r.W_air_kg_s,
            'W_fuel_kg_s': r.W_fuel_kg_s,
            'FAR': r.FAR,
            'N_rpm': r.N_rpm,
            'pr_compressor': r.compressor_off_design.PR,
            'pr_turbine': r.pr_turbine,
            'T4_out_K': r.T4_K_out,
            'F_net_N': r.F_net_N,
            'TSFC_kg_N_s': r.TSFC_kg_N_s,
            'shaft_power_residual_W': r.shaft_power_residual_W,
            'nozzle_mass_flow_residual_kg_s': getattr(r, 'nozzle_mass_flow_residual', None),
            'map_boundary_status': r.map_boundary_status,
            'constraint_report': (
                self.constraint_report.as_dict()
                if self.constraint_report is not None else None
            ),
            'error': self.error,
        }


@dataclass
class OperabilityEnvelope:
    """Complete operability envelope over a flight/throttle grid."""

    design: DesignPointResult
    altitudes_m: List[float]
    machs: List[float]
    throttles: List[float]
    points: List[OperabilityPoint] = field(default_factory=list)

    @property
    def feasible_points(self) -> List[OperabilityPoint]:
        return [p for p in self.points if p.feasible]

    @property
    def infeasible_points(self) -> List[OperabilityPoint]:
        return [p for p in self.points if not p.feasible]

    def as_dict(self) -> Dict[str, Any]:
        return {
            'design': {
                'W_air_kg_s': self.design.W_air_kg_s,
                'N_design_rpm': self.design.N_design_rpm,
                'F_net_N': self.design.F_net_N,
                'TSFC_kg_N_s': self.design.TSFC_kg_N_s,
                'pr_turbine': self.design.pr_turbine,
            },
            'altitudes_m': self.altitudes_m,
            'machs': self.machs,
            'throttles': self.throttles,
            'n_points': len(self.points),
            'n_feasible': len(self.feasible_points),
            'n_infeasible': len(self.infeasible_points),
            'points': [p.as_dict() for p in self.points],
        }

    def max_thrust_at(self, altitude_m: float, mach: float) -> Optional[float]:
        """Maximum feasible thrust at one flight condition."""
        cands = [
            p for p in self.points
            if p.altitude_m == altitude_m and p.mach == mach and p.feasible
        ]
        if not cands:
            return None
        return max(p.result.F_net_N for p in cands)

    def as_csv_rows(self) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for p in self.points:
            row = {
                'altitude_m': p.altitude_m,
                'mach': p.mach,
                'throttle': p.throttle,
                't4_setpoint_K': p.t4_setpoint_K,
                'feasible': p.feasible,
                'error': p.error or '',
            }
            if p.result is not None:
                r = p.result
                row.update({
                    'W_air_kg_s': r.W_air_kg_s,
                    'W_fuel_kg_s': r.W_fuel_kg_s,
                    'FAR': r.FAR,
                    'N_rpm': r.N_rpm,
                    'pr_compressor': r.compressor_off_design.PR,
                    'pr_turbine': r.pr_turbine,
                    'T4_out_K': r.T4_K_out,
                    'F_net_N': r.F_net_N,
                    'TSFC_kg_N_s': r.TSFC_kg_N_s,
                    'shaft_power_residual_W': r.shaft_power_residual_W,
                    'nozzle_mass_flow_residual_kg_s': getattr(r, 'nozzle_mass_flow_residual', None),
                    'map_boundary_status': r.map_boundary_status,
                })
            if p.constraint_report is not None:
                row['constraints_all_ok'] = p.constraint_report.all_ok
                row['n_violated'] = len(p.constraint_report.violated)
                row['violated_constraints'] = '; '.join(
                    p.constraint_report.violated
                )
            rows.append(row)
        return rows


def generate_operability_envelope(
    design: DesignPointResult,
    limits: OperatingLimits,
    altitudes_m: List[float],
    machs: List[float],
    throttles: List[float],
    throttle_schedule: ThrottleSchedule,
) -> OperabilityEnvelope:
    """Evaluate the operability envelope over the grid.

    For each (altitude, Mach, throttle): map throttle -> T4 setpoint via the
    throttle schedule, run the off-design solver, constraint-check, and
    record.
    """
    envelope = OperabilityEnvelope(
        design=design,
        altitudes_m=list(altitudes_m),
        machs=list(machs),
        throttles=list(throttles),
    )

    for alt in altitudes_m:
        for mach in machs:
            for throttle in throttles:
                t4_K = throttle_schedule(throttle)
                if t4_K > limits.engine.t4_max_K:
                    envelope.points.append(OperabilityPoint(
                        altitude_m=alt, mach=mach, throttle=throttle,
                        t4_setpoint_K=t4_K,
                        error=(
                            f'T4 setpoint {t4_K:.1f} K exceeds engine limit '
                            f'{limits.engine.t4_max_K:.1f} K'
                        ),
                    ))
                    continue
                fc = FlightConditions(altitude_m=alt, mach=mach)
                # Constant-T4 schedule for this throttle command; T4Schedule
                # takes (altitude, mach) and returns the fixed setpoint.
                t4_sched = T4Schedule(t4_design_K=t4_K)
                engine = OffDesignEngine(design, t4_sched)
                try:
                    result = engine.solve(
                        altitude_m=alt,
                        mach=mach,
                        W_air_guess_kg_s=design.W_air_kg_s,
                        N_guess_rpm=design.N_design_rpm,
                    )
                except ValueError as exc:
                    envelope.points.append(OperabilityPoint(
                        altitude_m=alt, mach=mach, throttle=throttle,
                        t4_setpoint_K=t4_K,
                        error=str(exc),
                    ))
                    continue
                report = evaluate_constraints(
                    result, limits, t4_K,
                    comp_scalars=design.compressor_design.as_dict(),
                    turb_scalars=design.turbine_design.as_dict(),
                )
                envelope.points.append(OperabilityPoint(
                    altitude_m=alt, mach=mach, throttle=throttle,
                    t4_setpoint_K=t4_K,
                    result=result,
                    constraint_report=report,
                ))

    envelope.n_points = len(envelope.points)
    envelope.n_feasible = len(envelope.feasible_points)
    envelope.n_infeasible = len(envelope.infeasible_points)
    return envelope
