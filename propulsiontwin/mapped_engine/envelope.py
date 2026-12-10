"""Performance envelope generation for off-design turbojet analysis.

Generates a multi-condition performance deck over a grid of altitudes
and Mach numbers, with feasibility checking and trend analysis.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from pathlib import Path
import json

from .off_design import OffDesignEngine, OffDesignResult, T4Schedule
from .design_point import DesignPointResult


@dataclass
class EnvelopePoint:
    """Single point in the performance envelope."""

    altitude_m: float
    mach: float
    result: OffDesignResult = field(repr=False)

    @property
    def feasible(self) -> bool:
        if self.result is None:
            return False
        return self.result.converged and self.result.map_boundary_status == 'within'

    @property
    def F_net_N(self) -> float:
        return self.result.F_net_N

    @property
    def TSFC_kg_N_s(self) -> float:
        return self.result.TSFC_kg_N_s

    @property
    def W_air_kg_s(self) -> float:
        return self.result.W_air_kg_s

    @property
    def N_rpm(self) -> float:
        return self.result.N_rpm

    @property
    def pr_compressor(self) -> float:
        return self.result.compressor_off_design.PR

    @property
    def pr_turbine(self) -> float:
        return self.result.pr_turbine

    @property
    def FAR(self) -> float:
        return self.result.FAR

    @property
    def t4_K(self) -> float:
        return self.result.t4_K

    def as_dict(self) -> Dict[str, Any]:
        d = self.result.as_dict()
        d['feasible'] = self.feasible
        return d


class PerformanceEnvelope:
    """Multi-condition performance envelope.

    Evaluates off-design performance over a grid of altitudes and Mach
    numbers using a frozen design-point configuration.

    Parameters
    ----------
    design_result : DesignPointResult
        Completed design-point result.
    t4_schedule : T4Schedule
        Turbine-inlet-temperature schedule.
    altitudes_m : list of float
        Altitudes to evaluate [m].
    machs : list of float
        Mach numbers to evaluate [-].
    """

    DEFAULT_ALTITUDES_M = [0.0, 5000.0, 10000.0, 15000.0, 20000.0]
    DEFAULT_MACHS = [0.0, 0.4, 0.8, 1.0]

    def __init__(
        self,
        design_result: DesignPointResult,
        t4_schedule: T4Schedule,
        altitudes_m: Optional[List[float]] = None,
        machs: Optional[List[float]] = None,
    ):
        self.design = design_result
        self.t4_schedule = t4_schedule
        self.altitudes_m = altitudes_m or self.DEFAULT_ALTITUDES_M
        self.machs = machs or self.DEFAULT_MACHS

        self.engine = OffDesignEngine(design_result, t4_schedule)
        self.points: List[EnvelopePoint] = []

    def generate(self) -> List[EnvelopePoint]:
        """Evaluate all altitude-Mach combinations.

        Returns
        -------
        list of EnvelopePoint
            All evaluated points (feasible and infeasible).
        """
        self.points = []

        for alt in self.altitudes_m:
            for mach in self.machs:
                try:
                    result = self.engine.solve(
                        altitude_m=alt,
                        mach=mach,
                        W_air_guess_kg_s=self.design.W_air_kg_s,
                        N_guess_rpm=self.design.N_design_rpm,
                    )
                    point = EnvelopePoint(
                        altitude_m=alt,
                        mach=mach,
                        result=result,
                    )
                except ValueError as e:
                    # Infeasible operating point - create a placeholder
                    point = EnvelopePoint(
                        altitude_m=alt,
                        mach=mach,
                        result=None,  # type: ignore
                    )
                    # Store the error
                    point._error = str(e)
                    point._feasible = False
                self.points.append(point)

        return self.points

    @property
    def feasible_points(self) -> List[EnvelopePoint]:
        """Return only feasible (converged, within map) points."""
        return [p for p in self.points if p.result is not None and p.feasible]

    @property
    def infeasible_points(self) -> List[EnvelopePoint]:
        """Return infeasible points."""
        return [p for p in self.points if not p.feasible]

    def as_dict(self) -> Dict[str, Any]:
        """Serialize the complete envelope to a dictionary."""
        return {
            'design_point': {
                'W_air_kg_s': self.design.W_air_kg_s,
                'N_design_rpm': self.design.N_design_rpm,
                'T3_target_K': self.design.t3_target_K,
                'pr_compressor': self.design.pr_compressor,
                'F_net_N': self.design.F_net_N,
                'TSFC_kg_N_s': self.design.TSFC_kg_N_s,
            },
            't4_schedule': {
                't4_design_K': self.t4_schedule.t4_design_K,
            },
            'altitudes_m': self.altitudes_m,
            'machs': self.machs,
            'n_points': len(self.points),
            'n_feasible': len(self.feasible_points),
            'n_infeasible': len(self.infeasible_points),
            'points': [
                p.as_dict() if p.result is not None else {
                    'altitude_m': p.altitude_m,
                    'mach': p.mach,
                    'feasible': False,
                    'error': getattr(p, '_error', 'Unknown error'),
                }
                for p in self.points
            ] if self.points else [],
        }

    def save_json(self, path: str | Path) -> None:
        """Save envelope results to a JSON file."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'w') as f:
            json.dump(self.as_dict(), f, indent=2)

    def save_csv(self, path: str | Path) -> None:
        """Save feasible envelope points to a CSV file."""
        import csv

        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)

        fieldnames = [
            'altitude_m', 'mach', 'feasible',
            'W_air_kg_s', 'N_rpm', 'FAR', 'W_fuel_kg_s', 'W_gas_kg_s',
            'T2_K', 'P2_Pa', 'T3_K', 'P3_Pa', 'T4_K_out', 'P4_Pa',
            'T_exit_K', 'P_exit_Pa', 'V_exit_ms', 'M_exit',
            'pr_turbine', 'pr_compressor',
            'W_compressor_W', 'W_turbine_W', 'shaft_power_residual_W',
            'F_gross_N', 'F_ram_drag_N', 'F_pressure_N', 'F_net_N',
            'TSFC_kg_N_s', 'specific_thrust_N_kg_s',
            'converged', 'map_boundary_status',
        ]

        with open(path, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for p in self.points:
                if p.result is None:
                    row = {
                        'altitude_m': p.altitude_m,
                        'mach': p.mach,
                        'feasible': False,
                    }
                    for fn in fieldnames:
                        if fn not in row:
                            row[fn] = ''
                    writer.writerow(row)
                else:
                    r = p.result
                    writer.writerow({
                        'altitude_m': r.altitude_m,
                        'mach': r.mach,
                        'feasible': p.feasible,
                        'W_air_kg_s': r.W_air_kg_s,
                        'N_rpm': r.N_rpm,
                        'FAR': r.FAR,
                        'W_fuel_kg_s': r.W_fuel_kg_s,
                        'W_gas_kg_s': r.W_gas_kg_s,
                        'T2_K': r.T2_K,
                        'P2_Pa': r.P2_Pa,
                        'T3_K': r.T3_K,
                        'P3_Pa': r.P3_Pa,
                        'T4_K_out': r.T4_K_out,
                        'P4_Pa': r.P4_Pa,
                        'T_exit_K': r.T_exit_K,
                        'P_exit_Pa': r.P_exit_Pa,
                        'V_exit_ms': r.V_exit_ms,
                        'M_exit': r.M_exit,
                        'pr_turbine': r.pr_turbine,
                        'pr_compressor': r.compressor_off_design.PR,
                        'W_compressor_W': r.W_compressor_W,
                        'W_turbine_W': r.W_turbine_W,
                        'shaft_power_residual_W': r.shaft_power_residual_W,
                        'F_gross_N': r.F_gross_N,
                        'F_ram_drag_N': r.F_ram_drag_N,
                        'F_pressure_N': r.F_pressure_N,
                        'F_net_N': r.F_net_N,
                        'TSFC_kg_N_s': r.TSFC_kg_N_s,
                        'specific_thrust_N_kg_s': r.specific_thrust_N_kg_s,
                        'converged': r.converged,
                        'map_boundary_status': r.map_boundary_status,
                    })

    # ------------------------------------------------------------------
    # Trend analysis
    # ------------------------------------------------------------------

    def thrust_lapse_vs_altitude(self) -> Dict[float, List[tuple]]:
        """Net thrust vs altitude for each Mach (feasible points only).

        Returns dict: mach -> list of (altitude, F_net_N).
        """
        trends = {}
        for mach in self.machs:
            pts = [
                (p.altitude_m, p.F_net_N)
                for p in self.points
                if p.result is not None and abs(p.mach - mach) < 1e-6 and p.feasible
            ]
            pts.sort()
            trends[mach] = pts
        return trends

    def tsfc_vs_altitude(self) -> Dict[float, List[tuple]]:
        """TSFC vs altitude for each Mach (feasible points only)."""
        trends = {}
        for mach in self.machs:
            pts = [
                (p.altitude_m, p.TSFC_kg_N_s)
                for p in self.points
                if p.result is not None and abs(p.mach - mach) < 1e-6 and p.feasible
            ]
            pts.sort()
            trends[mach] = pts
        return trends

    def thrust_vs_mach(self) -> Dict[float, List[tuple]]:
        """Net thrust vs Mach for each altitude (feasible points only)."""
        trends = {}
        for alt in self.altitudes_m:
            pts = [
                (p.mach, p.F_net_N)
                for p in self.points
                if p.result is not None and abs(p.altitude_m - alt) < 1e-6 and p.feasible
            ]
            pts.sort()
            trends[alt] = pts
        return trends

    def tsfc_vs_mach(self) -> Dict[float, List[tuple]]:
        """TSFC vs Mach for each altitude (feasible points only)."""
        trends = {}
        for alt in self.altitudes_m:
            pts = [
                (p.mach, p.TSFC_kg_N_s)
                for p in self.points
                if p.result is not None and abs(p.altitude_m - alt) < 1e-6 and p.feasible
            ]
            pts.sort()
            trends[alt] = pts
        return trends