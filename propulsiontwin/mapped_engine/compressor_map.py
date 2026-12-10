"""Compressor performance map model with design and off-design modes.

Implements the pyCycle map scaling convention:

Design mode scalars:
    s_Nc = Nc / NcMap
    s_PR = (PR - 1) / (PRmap - 1)
    s_eff = eff / effMap
    s_Wc = Wc / WcMap

Off-design scaled outputs:
    PR = (PRmap - 1) * s_PR + 1
    eff = effMap * s_eff
    Wc = WcMap * s_Wc
    Nc = NcMap * s_Nc

Uses scipy RegularGridInterpolator for map interpolation with explicit
out-of-domain rejection (no silent extrapolation).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

import numpy as np
from scipy.optimize import brentq

from .map_data import MapDataSource, MapProvenance, KG_S_TO_LBM_S, LBM_S_TO_KG_S
from .corrected_vars import corrected_flow, corrected_speed


@dataclass
class CompressorDesignResult:
    """Result from compressor map design-point calculation."""

    # Design operating point (inputs)
    Nc: float          # Corrected shaft speed [rpm]
    Wc: float          # Corrected mass flow [kg/s]
    PR: float          # Pressure ratio [-]
    eff: float         # Adiabatic efficiency [-]

    # Unscaled map values at design point
    PRmap: float
    effMap: float
    WcMap: float
    NcMap: float

    # Map scalars (frozen for off-design)
    s_Nc: float
    s_PR: float
    s_eff: float
    s_Wc: float

    # Map provenance
    provenance: MapProvenance = field(repr=False)

    def as_dict(self) -> Dict[str, Any]:
        return {
            'Nc': self.Nc,
            'Wc': self.Wc,
            'PR': self.PR,
            'eff': self.eff,
            'PRmap': self.PRmap,
            'effMap': self.effMap,
            'WcMap': self.WcMap,
            'NcMap': self.NcMap,
            's_Nc': self.s_Nc,
            's_PR': self.s_PR,
            's_eff': self.s_eff,
            's_Wc': self.s_Wc,
            'provenance': self.provenance.as_dict(),
        }


@dataclass
class CompressorOffDesignResult:
    """Result from compressor map off-design calculation."""

    # Off-design operating point (inputs)
    Nc_target: float   # Required corrected shaft speed [rpm]
    Wc_target: float   # Required corrected mass flow [kg/s]

    # Solved map coordinates
    NcMap: float       # Map corrected speed coordinate [rpm]
    RlineMap: float    # Map R-line coordinate [-]

    # Scaled map outputs
    PR: float          # Pressure ratio [-]
    eff: float         # Adiabatic efficiency [-]

    # Unscaled map values at solved point
    PRmap: float
    effMap: float
    WcMap: float

    # Scalars used (from design)
    s_Nc: float
    s_PR: float
    s_eff: float
    s_Wc: float

    converged: bool
    iterations: int

    def as_dict(self) -> Dict[str, Any]:
        return {
            'Nc_target': self.Nc_target,
            'Wc_target': self.Wc_target,
            'NcMap': self.NcMap,
            'RlineMap': self.RlineMap,
            'PR': self.PR,
            'eff': self.eff,
            'PRmap': self.PRmap,
            'effMap': self.effMap,
            'WcMap': self.WcMap,
            's_Nc': self.s_Nc,
            's_PR': self.s_PR,
            's_eff': self.s_eff,
            's_Wc': self.s_Wc,
            'converged': self.converged,
            'iterations': self.iterations,
        }


class CompressorMapModel:
    """Compressor map model supporting design and off-design modes.

    Parameters
    ----------
    map_source : MapDataSource
        Loaded compressor map data source (e.g., NCP01).
    """

    def __init__(self, map_source: MapDataSource):
        if map_source.provenance.map_type != 'compressor':
            raise ValueError(
                f"Map '{map_source.provenance.map_identifier}' is not a compressor map "
                f"(type={map_source.provenance.map_type})"
            )
        self.map = map_source
        self.provenance = map_source.provenance

        # Identify axis indices
        self._axis_index = {name: i for i, name in enumerate(map_source.axis_names)}
        self._output_index = {name: i for i, name in enumerate(map_source.output_names)}

        # Default map operating point (middle of NcMap range)
        nc_vals = map_source.axis_values[self._axis_index['NcMap']]
        self._default_ncmap = float(np.mean(nc_vals))

        # Default RlineMap (middle of range)
        rline_vals = map_source.axis_values[self._axis_index['RlineMap']]
        self._default_rline = float(np.mean(rline_vals))

        # Default alphaMap (first value)
        alpha_vals = map_source.axis_values[self._axis_index['alphaMap']]
        self._default_alpha = float(alpha_vals[0])

        # Design scalars (set in design mode)
        self._scalars: Optional[Dict[str, float]] = None

    def _map_point(self, NcMap: float, RlineMap: float) -> Tuple[float, ...]:
        """Build a full map interpolation point (alphaMap, NcMap, RlineMap)."""
        return (self._default_alpha, NcMap, RlineMap)

    # ------------------------------------------------------------------
    # Design mode
    # ------------------------------------------------------------------

    def design(
        self,
        Nc: float,
        Wc: float,
        PR: float,
        eff: float,
    ) -> CompressorDesignResult:
        """Compute compressor map design-point scalars.

        In design mode, the operating point is specified directly
        (Nc, Wc, PR, eff). The unscaled map is interpolated at the
        default NcMap and RlineMap to get PRmap, effMap, WcMap,
        then scalars are computed.

        Parameters
        ----------
        Nc : float
            Design corrected shaft speed [rpm].
        Wc : float
            Design corrected mass flow [kg/s].
        PR : float
            Design pressure ratio [-].
        eff : float
            Design adiabatic efficiency [-].

        Returns
        -------
        CompressorDesignResult
            Design result with frozen scalars.
        """
        # Interpolate unscaled map at default operating point
        point = self._map_point(self._default_ncmap, self._default_rline)
        PRmap = self.map.interpolate('PRmap', point)
        effMap = self.map.interpolate('effMap', point)
        WcMap_lbm_s = self.map.interpolate('WcMap', point)
        WcMap = WcMap_lbm_s * LBM_S_TO_KG_S  # convert to kg/s

        # Compute scalars (pyCycle convention)
        # Wc is in kg/s, WcMap is now in kg/s
        s_Nc = Nc / self._default_ncmap
        s_PR = (PR - 1.0) / (PRmap - 1.0)
        s_eff = eff / effMap
        s_Wc = Wc / WcMap

        self._scalars = {
            's_Nc': s_Nc,
            's_PR': s_PR,
            's_eff': s_eff,
            's_Wc': s_Wc,
        }

        result = CompressorDesignResult(
            Nc=Nc,
            Wc=Wc,
            PR=PR,
            eff=eff,
            PRmap=PRmap,
            effMap=effMap,
            WcMap=WcMap,
            NcMap=self._default_ncmap,
            s_Nc=s_Nc,
            s_PR=s_PR,
            s_eff=s_eff,
            s_Wc=s_Wc,
            provenance=self.provenance,
        )
        return result

    # ------------------------------------------------------------------
    # Off-design mode
    # ------------------------------------------------------------------

    def off_design(
        self,
        Nc_target: float,
        Wc_target: float,
        scalars: Dict[str, float],
    ) -> CompressorOffDesignResult:
        """Solve compressor map off-design operating point.

        Given frozen design scalars and target corrected flow/speed,
        solves for the map coordinates (NcMap, RlineMap) and scaled
        outputs (PR, eff).

        Parameters
        ----------
        Nc_target : float
            Required corrected shaft speed [rpm].
        Wc_target : float
            Required corrected mass flow [kg/s].
        scalars : dict
            Design scalars from CompressorDesignResult.as_dict() or
            design() result.

        Returns
        -------
        CompressorOffDesignResult
            Off-design result with solved operating point.

        Raises
        ------
        ValueError
            If the operating point is outside the map domain.
        """
        s_Nc = scalars['s_Nc']
        s_PR = scalars['s_PR']
        s_eff = scalars['s_eff']
        s_Wc = scalars['s_Wc']

        ncmap_vals = self.map.axis_values[self._axis_index['NcMap']]
        rline_vals = self.map.axis_values[self._axis_index['RlineMap']]

        # From speed constraint: NcMap * s_Nc = Nc_target
        NcMap_solved = Nc_target / s_Nc

        # Check NcMap is within map domain
        nc_min = float(np.min(ncmap_vals))
        nc_max = float(np.max(ncmap_vals))
        if NcMap_solved < nc_min or NcMap_solved > nc_max:
            raise ValueError(
                f"Compressor off-design: required NcMap={NcMap_solved:.3f} rpm is outside "
                f"map domain [{nc_min:.3f}, {nc_max:.3f}] rpm."
            )

        # Solve for RlineMap such that WcMap(NcMap_solved, RlineMap) * s_Wc = Wc_target
        # WcMap from map is in lbm/s, convert to kg/s for comparison with Wc_target (kg/s)
        WcMap_target_kg_s = Wc_target / s_Wc
        WcMap_target_lbm_s = WcMap_target_kg_s * KG_S_TO_LBM_S

        rline_min = float(np.min(rline_vals))
        rline_max = float(np.max(rline_vals))

        def wc_residual(rline: float) -> float:
            if rline < rline_min or rline > rline_max:
                return float('inf')
            point = self._map_point(NcMap_solved, rline)
            try:
                wc_map_lbm_s = self.map.interpolate('WcMap', point)
            except ValueError:
                return float('inf')
            wc_map_kg_s = wc_map_lbm_s * LBM_S_TO_KG_S
            return wc_map_kg_s * s_Wc - Wc_target

        # Evaluate at bounds
        f_lo = wc_residual(rline_min)
        f_hi = wc_residual(rline_max)

        iterations = 0
        converged = False
        RlineMap_solved = None

        if f_lo == 0.0:
            RlineMap_solved = rline_min
            converged = True
        elif f_hi == 0.0:
            RlineMap_solved = rline_max
            converged = True
        elif f_lo * f_hi < 0:
            # Bisection
            lo, hi = rline_min, rline_max
            flo = f_lo
            for _ in range(100):
                mid = 0.5 * (lo + hi)
                fmid = wc_residual(mid)
                iterations += 1
                if abs(fmid) < 1e-8:
                    RlineMap_solved = mid
                    converged = True
                    break
                if flo * fmid <= 0:
                    hi = mid
                else:
                    lo = mid
                    flo = fmid
            if RlineMap_solved is None:
                RlineMap_solved = 0.5 * (lo + hi)
                converged = True
        else:
            raise ValueError(
                f"Compressor off-design: cannot match Wc_target={Wc_target:.4f} kg/s "
                f"at NcMap={NcMap_solved:.3f} rpm within map R-line domain. "
                f"Residual at Rline_min={f_lo:.4e}, at Rline_max={f_hi:.4e}."
            )

        if RlineMap_solved is None:
            raise ValueError("Compressor off-design: failed to converge on R-line coordinate.")

        # Interpolate final outputs at solved point
        point = self._map_point(NcMap_solved, RlineMap_solved)
        PRmap = self.map.interpolate('PRmap', point)
        effMap = self.map.interpolate('effMap', point)
        WcMap_lbm_s = self.map.interpolate('WcMap', point)
        WcMap = WcMap_lbm_s * LBM_S_TO_KG_S  # convert to kg/s

        # Scale outputs
        PR = (PRmap - 1.0) * s_PR + 1.0
        eff = effMap * s_eff

        # Validate outputs
        if PR < 1.0:
            raise ValueError(f"Compressor off-design: computed PR={PR:.4f} < 1.0 (unphysical).")
        if eff <= 0 or eff > 1.0:
            raise ValueError(
                f"Compressor off-design: computed eff={eff:.4f} outside [0, 1]."
            )

        result = CompressorOffDesignResult(
            Nc_target=Nc_target,
            Wc_target=Wc_target,
            NcMap=NcMap_solved,
            RlineMap=RlineMap_solved,
            PR=PR,
            eff=eff,
            PRmap=PRmap,
            effMap=effMap,
            WcMap=WcMap,
            s_Nc=s_Nc,
            s_PR=s_PR,
            s_eff=s_eff,
            s_Wc=s_Wc,
            converged=converged,
            iterations=iterations,
        )
        return result

    def get_scalars(self) -> Optional[Dict[str, float]]:
        """Return the frozen design scalars, or None if design not run."""
        return self._scalars