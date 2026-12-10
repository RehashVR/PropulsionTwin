"""Constraint-aware operating-point selection.

For conditions with multiple feasible solutions, applies a documented
selection policy. Policies are single-objective (no arbitrary weighting):

  - 'requested_thrust': point whose thrust is closest to the request.
  - 'min_tsfc': lowest TSFC among feasible points.
  - 'max_thrust': maximum feasible thrust.
  - 'min_fuel': minimum fuel flow for approximately the requested thrust.

A selected point always carries a complete constraint report. If surge or
choke margins are unavailable, the selection states it is not certified
against those constraints.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ..mapped_engine import OffDesignResult


class SelectionPolicy:
    REQUESTED_THRUST = 'requested_thrust'
    MIN_TSFC = 'min_tsfc'
    MAX_THRUST = 'max_thrust'
    MIN_FUEL = 'min_fuel'

    ALL = (REQUESTED_THRUST, MIN_TSFC, MAX_THRUST, MIN_FUEL)


@dataclass
class SelectedOperatingPoint:
    """One selected operating point with its full constraint report."""

    policy: str
    altitude_m: float
    mach: float
    t4_setpoint_K: float
    off_design_result: OffDesignResult
    constraint_report: object  # ConstraintReport
    selected: bool = True
    selection_notes: str = ''
    surge_choke_certified: bool = False

    @property
    def achieved_thrust_N(self) -> float:
        return self.off_design_result.F_net_N

    def as_dict(self) -> Dict[str, Any]:
        r = self.off_design_result
        return {
            'policy': self.policy,
            'altitude_m': self.altitude_m,
            'mach': self.mach,
            't4_setpoint_K': self.t4_setpoint_K,
            'achieved_thrust_N': self.achieved_thrust_N,
            'TSFC_kg_N_s': r.TSFC_kg_N_s,
            'W_air_kg_s': r.W_air_kg_s,
            'W_fuel_kg_s': r.W_fuel_kg_s,
            'FAR': r.FAR,
            'N_rpm': r.N_rpm,
            'pr_compressor': r.compressor_off_design.PR,
            'pr_turbine': r.pr_turbine,
            'T4_out_K': r.T4_K_out,
            'converged': r.converged,
            'map_boundary_status': r.map_boundary_status,
            'shaft_power_residual_W': r.shaft_power_residual_W,
            'nozzle_mass_flow_residual_kg_s': r.nozzle_mass_flow_residual,
            'surge_choke_certified': self.surge_choke_certified,
            'selection_notes': self.selection_notes,
            'constraint_report': (
                self.constraint_report.as_dict()
                if self.constraint_report is not None else None
            ),
        }


def select_operating_point(
    candidates: List[tuple],
    policy: str = SelectionPolicy.REQUESTED_THRUST,
    requested_thrust_N: Optional[float] = None,
    t4_setpoint_K: Optional[float] = None,
) -> Optional[SelectedOperatingPoint]:
    """Select one operating point from feasible candidates.

    Each candidate is a tuple:
        (t4_setpoint_K, off_design_result, constraint_report)

    Returns the selected point, or None if no candidates.
    """
    if not candidates:
        return None

    feasible = [
        c for c in candidates
        if c[1] is not None and c[1].converged and c[2] is not None
        and c[2].all_ok
    ]
    if not feasible:
        return None

    if policy == SelectionPolicy.REQUESTED_THRUST:
        if requested_thrust_N is None:
            raise ValueError(
                'requested_thrust_N is required for the requested_thrust policy'
            )
        chosen = min(
            feasible, key=lambda c: abs(c[1].F_net_N - requested_thrust_N)
        )
        notes = (
            f'selected thrust closest to request {requested_thrust_N:.1f} N; '
            f'achieved {chosen[1].F_net_N:.1f} N'
        )
    elif policy == SelectionPolicy.MIN_TSFC:
        chosen = min(feasible, key=lambda c: c[1].TSFC_kg_N_s)
        notes = f'selected minimum TSFC {chosen[1].TSFC_kg_N_s:.3e} kg/N-s'
    elif policy == SelectionPolicy.MAX_THRUST:
        chosen = max(feasible, key=lambda c: c[1].F_net_N)
        notes = f'selected maximum feasible thrust {chosen[1].F_net_N:.1f} N'
    elif policy == SelectionPolicy.MIN_FUEL:
        if requested_thrust_N is None:
            # minimum fuel in absolute terms
            chosen = min(feasible, key=lambda c: c[1].W_fuel_kg_s)
            notes = f'selected minimum fuel flow {chosen[1].W_fuel_kg_s:.5f} kg/s'
        else:
            # minimum fuel among points within 1% of requested thrust
            tol = 0.01 * abs(requested_thrust_N)
            near = [
                c for c in feasible
                if abs(c[1].F_net_N - requested_thrust_N) <= tol
            ]
            pool = near if near else feasible
            chosen = min(pool, key=lambda c: c[1].W_fuel_kg_s)
            notes = (
                f'selected minimum fuel flow {chosen[1].W_fuel_kg_s:.5f} kg/s '
                f'within 1% of requested thrust {requested_thrust_N:.1f} N'
            )
    else:
        raise ValueError(f'unknown selection policy: {policy}')

    t4_k, result, report = chosen
    surge_choke_certified = bool(
        report.margin_available.get('surge', False)
        and report.margin_available.get('choke', False)
    )
    if not surge_choke_certified:
        notes += (
            '; NOT surge/choke certified - the map has no explicit surge line '
            'or choke boundary'
        )

    return SelectedOperatingPoint(
        policy=policy,
        altitude_m=getattr(result, 'altitude_m', 0.0),
        mach=getattr(result, 'mach', 0.0),
        t4_setpoint_K=t4_k,
        off_design_result=result,
        constraint_report=report,
        selected=True,
        selection_notes=notes,
        surge_choke_certified=surge_choke_certified,
    )
