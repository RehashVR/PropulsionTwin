"""Turbine performance map model with design and off-design modes.

Implements the pyCycle map scaling convention:

Design mode scalars:
    s_Np = Np / NpMap
    s_PR = (PR - 1) / (PRmap - 1)
    s_eff = eff / effMap
    s_Wp = Wp / WpMap

Off-design scaled outputs:
    PR = (PRmap - 1) * s_PR + 1
    eff = effMap * s_eff
    Wp = WpMap * s_Wp
    Np = NpMap * s_Np

For the turbine map, PRmap is an axis (not an output), and WpMap/effMap
are outputs. Off-design solves for NpMap and PRmap.

Uses scipy RegularGridInterpolator for map interpolation with explicit
out-of-domain rejection (no silent extrapolation).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

import numpy as np

from .map_data import MapDataSource, MapProvenance, KG_S_TO_LBM_S, LBM_S_TO_KG_S


@dataclass
class TurbineDesignResult:
    """Result from turbine map design-point calculation."""

    # Design operating point (inputs)
    Np: float          # Corrected shaft speed [rpm]
    Wp: float          # Corrected mass flow [kg/s]
    PR: float          # Pressure ratio [-] (turbine PR = P_in/P_out > 1)
    eff: float         # Adiabatic efficiency [-]

    # Unscaled map values at design point
    PRmap: float
    effMap: float
    WpMap: float
    NpMap: float

    # Map scalars (frozen for off-design)
    s_Np: float
    s_PR: float
    s_eff: float
    s_Wp: float

    # Map provenance
    provenance: MapProvenance = field(repr=False)

    def as_dict(self) -> Dict[str, Any]:
        return {
            'Np': self.Np,
            'Wp': self.Wp,
            'PR': self.PR,
            'eff': self.eff,
            'PRmap': self.PRmap,
            'effMap': self.effMap,
            'WpMap': self.WpMap,
            'NpMap': self.NpMap,
            's_Np': self.s_Np,
            's_PR': self.s_PR,
            's_eff': self.s_eff,
            's_Wp': self.s_Wp,
            'provenance': self.provenance.as_dict(),
        }


@dataclass
class TurbineOffDesignResult:
    """Result from turbine map off-design calculation."""

    # Off-design operating point (inputs)
    Np_target: float   # Required corrected shaft speed [rpm]
    Wp_target: float   # Required corrected mass flow [kg/s]

    # Solved map coordinates
    NpMap: float       # Map corrected speed coordinate [rpm]
    PRmap: float       # Map pressure ratio coordinate [-]

    # Scaled map outputs
    PR: float          # Pressure ratio [-]
    eff: float         # Adiabatic efficiency [-]

    # Unscaled map values at solved point
    effMap: float
    WpMap: float

    # Scalars used (from design)
    s_Np: float
    s_PR: float
    s_eff: float
    s_Wp: float

    converged: bool
    iterations: int

    def as_dict(self) -> Dict[str, Any]:
        return {
            'Np_target': self.Np_target,
            'Wp_target': self.Wp_target,
            'NpMap': self.NpMap,
            'PRmap': self.PRmap,
            'PR': self.PR,
            'eff': self.eff,
            'effMap': self.effMap,
            'WpMap': self.WpMap,
            's_Np': self.s_Np,
            's_PR': self.s_PR,
            's_eff': self.s_eff,
            's_Wp': self.s_Wp,
            'converged': self.converged,
            'iterations': self.iterations,
        }


class TurbineMapModel:
    """Turbine map model supporting design and off-design modes.

    Parameters
    ----------
    map_source : MapDataSource
        Loaded turbine map data source (e.g., LPT2269).
    """

    def __init__(self, map_source: MapDataSource):
        if map_source.provenance.map_type != 'turbine':
            raise ValueError(
                f"Map '{map_source.provenance.map_identifier}' is not a turbine map "
                f"(type={map_source.provenance.map_type})"
            )
        self.map = map_source
        self.provenance = map_source.provenance

        self._axis_index = {name: i for i, name in enumerate(map_source.axis_names)}
        self._output_index = {name: i for i, name in enumerate(map_source.output_names)}

        # Default values (middle of ranges)
        np_vals = self.map.axis_values[self._axis_index['NpMap']]
        pr_vals = self.map.axis_values[self._axis_index['PRmap']]
        alpha_vals = self.map.axis_values[self._axis_index['alphaMap']]

        self._default_npmap = float(np.mean(np_vals))
        self._default_prmap = float(np.mean(pr_vals))
        self._default_alpha = float(alpha_vals[0])

        # Design scalars (set in design mode)
        self._scalars: Optional[Dict[str, float]] = None

    def _map_point(self, NpMap: float, PRmap: float) -> Tuple[float, ...]:
        """Build a full map interpolation point (alphaMap, NpMap, PRmap)."""
        return (self._default_alpha, NpMap, PRmap)

    # ------------------------------------------------------------------
    # Design mode
    # ------------------------------------------------------------------

    def design(
        self,
        Np: float,
        Wp: float,
        PR: float,
        eff: float,
    ) -> TurbineDesignResult:
        """Compute turbine map design-point scalars.

        In design mode, the operating point is specified directly
        (Np, Wp, PR, eff). The unscaled map is interpolated at default
        NpMap and PRmap to get WpMap, effMap, then scalars computed.

        Parameters
        ----------
        Np : float
            Design corrected shaft speed [rpm].
        Wp : float
            Design corrected mass flow [kg/s].
        PR : float
            Design pressure ratio [-] (P_in / P_out).
        eff : float
            Design adiabatic efficiency [-].

        Returns
        -------
        TurbineDesignResult
            Design result with frozen scalars.
        """
        # Interpolate unscaled map at default operating point
        point = self._map_point(self._default_npmap, self._default_prmap)
        WpMap_lbm_s = self.map.interpolate('WpMap', point)
        WpMap = WpMap_lbm_s * LBM_S_TO_KG_S  # convert to kg/s
        effMap = self.map.interpolate('effMap', point)

        # Compute scalars (pyCycle convention)
        s_Np = Np / self._default_npmap
        s_PR = (PR - 1.0) / (self._default_prmap - 1.0)
        s_eff = eff / effMap
        s_Wp = Wp / WpMap

        self._scalars = {
            's_Np': s_Np,
            's_PR': s_PR,
            's_eff': s_eff,
            's_Wp': s_Wp,
        }

        result = TurbineDesignResult(
            Np=Np,
            Wp=Wp,
            PR=PR,
            eff=eff,
            PRmap=self._default_prmap,
            effMap=effMap,
            WpMap=WpMap,
            NpMap=self._default_npmap,
            s_Np=s_Np,
            s_PR=s_PR,
            s_eff=s_eff,
            s_Wp=s_Wp,
            provenance=self.provenance,
        )
        return result

    # ------------------------------------------------------------------
    # Off-design mode
    # ------------------------------------------------------------------

    def off_design(
        self,
        Np_target: float,
        Wp_target: float,
        scalars: Dict[str, float],
    ) -> TurbineOffDesignResult:
        """Solve turbine map off-design operating point.

        Given frozen design scalars and target corrected flow/speed,
        solves for the map coordinates (NpMap, PRmap) and scaled
        outputs (PR, eff).

        Parameters
        ----------
        Np_target : float
            Required corrected shaft speed [rpm].
        Wp_target : float
            Required corrected mass flow [kg/s].
        scalars : dict
            Design scalars from TurbineDesignResult.as_dict() or
            design() result.

        Returns
        -------
        TurbineOffDesignResult
            Off-design result with solved operating point.

        Raises
        ------
        ValueError
            If the operating point is outside the map domain.
        """
        s_Np = scalars['s_Np']
        s_PR = scalars['s_PR']
        s_eff = scalars['s_eff']
        s_Wp = scalars['s_Wp']

        np_vals = self.map.axis_values[self._axis_index['NpMap']]
        pr_vals = self.map.axis_values[self._axis_index['PRmap']]

        # From speed constraint: NpMap * s_Np = Np_target
        NpMap_solved = Np_target / s_Np

        # Check NpMap is within map domain
        np_min = float(np.min(np_vals))
        np_max = float(np.max(np_vals))
        if NpMap_solved < np_min or NpMap_solved > np_max:
            raise ValueError(
                f"Turbine off-design: required NpMap={NpMap_solved:.3f} rpm is outside "
                f"map domain [{np_min:.3f}, {np_max:.3f}] rpm."
            )

        # Solve for PRmap such that WpMap(NpMap_solved, PRmap) * s_Wp = Wp_target
        # WpMap from map is in lbm/s, convert to kg/s for comparison
        WpMap_target_kg_s = Wp_target / s_Wp
        WpMap_target_lbm_s = WpMap_target_kg_s * KG_S_TO_LBM_S

        pr_min = float(np.min(pr_vals))
        pr_max = float(np.max(pr_vals))

        def wp_residual(prmap: float) -> float:
            if prmap < pr_min or prmap > pr_max:
                return float('inf')
            point = self._map_point(NpMap_solved, prmap)
            try:
                wp_map_lbm_s = self.map.interpolate('WpMap', point)
            except ValueError:
                return float('inf')
            wp_map_kg_s = wp_map_lbm_s * LBM_S_TO_KG_S
            return wp_map_kg_s * s_Wp - Wp_target

        # Evaluate at bounds
        f_lo = wp_residual(pr_min)
        f_hi = wp_residual(pr_max)

        iterations = 0
        converged = False
        PRmap_solved = None

        if f_lo == 0.0:
            PRmap_solved = pr_min
            converged = True
        elif f_hi == 0.0:
            PRmap_solved = pr_max
            converged = True
        elif f_lo * f_hi < 0:
            lo, hi = pr_min, pr_max
            flo = f_lo
            for _ in range(100):
                mid = 0.5 * (lo + hi)
                fmid = wp_residual(mid)
                iterations += 1
                if abs(fmid) < 1e-8:
                    PRmap_solved = mid
                    converged = True
                    break
                if flo * fmid <= 0:
                    hi = mid
                else:
                    lo = mid
                    flo = fmid
            if PRmap_solved is None:
                PRmap_solved = 0.5 * (lo + hi)
                converged = True
        else:
            raise ValueError(
                f"Turbine off-design: cannot match Wp_target={Wp_target:.4f} kg/s "
                f"at NpMap={NpMap_solved:.3f} rpm within map PR domain. "
                f"Residual at PR_min={f_lo:.4e}, at PR_max={f_hi:.4e}."
            )

        if PRmap_solved is None:
            raise ValueError("Turbine off-design: failed to converge on PR-map coordinate.")

        # Interpolate final outputs at solved point
        point = self._map_point(NpMap_solved, PRmap_solved)
        effMap = self.map.interpolate('effMap', point)
        WpMap_lbm_s = self.map.interpolate('WpMap', point)
        WpMap = WpMap_lbm_s * LBM_S_TO_KG_S  # convert to kg/s

        # Scale outputs
        PR = (PRmap_solved - 1.0) * s_PR + 1.0
        eff = effMap * s_eff

        # Validate outputs
        if PR < 1.0:
            raise ValueError(f"Turbine off-design: computed PR={PR:.4f} < 1.0 (unphysical).")
        if eff <= 0 or eff > 1.0:
            raise ValueError(
                f"Turbine off-design: computed eff={eff:.4f} outside [0, 1]."
            )

        result = TurbineOffDesignResult(
            Np_target=Np_target,
            Wp_target=Wp_target,
            NpMap=NpMap_solved,
            PRmap=PRmap_solved,
            PR=PR,
            eff=eff,
            effMap=effMap,
            WpMap=WpMap,
            s_Np=s_Np,
            s_PR=s_PR,
            s_eff=s_eff,
            s_Wp=s_Wp,
            converged=converged,
            iterations=iterations,
        )
        return result

    def get_scalars(self) -> Optional[Dict[str, float]]:
        """Return the frozen design scalars, or None if design not run."""
        return self._scalars

    def get_eff_at(self, NpMap: float, PRmap: float) -> float:
        """Look up turbine efficiency at given (NpMap, PRmap) without solving.

        Parameters
        ----------
        NpMap : float
            Map corrected speed coordinate [rpm].
        PRmap : float
            Map pressure ratio coordinate [-].

        Returns
        -------
        float
            Turbine adiabatic efficiency [-].

        Raises
        ------
        ValueError
            If the point is outside the map domain.
        """
        np_vals = self.map.axis_values[self._axis_index['NpMap']]
        pr_vals = self.map.axis_values[self._axis_index['PRmap']]
        if NpMap < float(np.min(np_vals)) or NpMap > float(np.max(np_vals)):
            raise ValueError(
                f"NpMap={NpMap:.3f} outside map domain [{float(np.min(np_vals)):.3f}, "
                f"{float(np.max(np_vals)):.3f}]"
            )
        if PRmap < float(np.min(pr_vals)) or PRmap > float(np.max(pr_vals)):
            raise ValueError(
                f"PRmap={PRmap:.3f} outside map domain [{float(np.min(pr_vals)):.3f}, "
                f"{float(np.max(pr_vals)):.3f}]"
            )
        point = self._map_point(NpMap, PRmap)
        return self.map.interpolate('effMap', point)

    def get_wp_map_at(self, NpMap: float, PRmap: float) -> float:
        """Look up turbine corrected mass flow at given (NpMap, PRmap).

        Parameters
        ----------
        NpMap : float
            Map corrected speed coordinate [rpm].
        PRmap : float
            Map pressure ratio coordinate [-].

        Returns
        -------
        float
            Turbine corrected mass flow [kg/s].
        """
        np_vals = self.map.axis_values[self._axis_index['NpMap']]
        pr_vals = self.map.axis_values[self._axis_index['PRmap']]
        if NpMap < float(np.min(np_vals)) or NpMap > float(np.max(np_vals)):
            raise ValueError(
                f"NpMap={NpMap:.3f} outside map domain [{float(np.min(np_vals)):.3f}, "
                f"{float(np.max(np_vals)):.3f}]"
            )
        if PRmap < float(np.min(pr_vals)) or PRmap > float(np.max(pr_vals)):
            raise ValueError(
                f"PRmap={PRmap:.3f} outside map domain [{float(np.min(pr_vals)):.3f}, "
                f"{float(np.max(pr_vals)):.3f}]"
            )
        point = self._map_point(NpMap, PRmap)
        wp_map_lbm_s = self.map.interpolate('WpMap', point)
        return wp_map_lbm_s * LBM_S_TO_KG_S