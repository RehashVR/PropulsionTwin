"""Documented operating limits with provenance.

Every limit carries:
  source  - 'map-data' (read from the component map domain), 'physical'
            (engine design/thermodynamic limit), or 'provisional'
            (engineering assumption, clearly flagged).
  units   - SI units of the value.
  value   - configured limit.
  valid_range - (min, max) over which the limit is meaningful.
  explanation - human-readable derivation.
  kind    - 'compressor', 'turbine', or 'engine'.

Limits are NOT invented: where no defensible data exist, the value is None
and the limit is reported as unavailable rather than assumed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


class LimitSource:
    MAP_DATA = 'map-data'
    PHYSICAL = 'physical'
    PROVISIONAL = 'provisional'


class LimitType:
    MINIMUM = 'minimum'
    MAXIMUM = 'maximum'


@dataclass
class Limit:
    """A single documented operating limit."""

    name: str
    source: str            # LimitSource.*
    kind: str              # 'compressor' | 'turbine' | 'engine'
    value: Optional[float] # SI units; None = unavailable
    units: str
    limit_type: str        # LimitType.MINIMUM / MAXIMUM
    valid_range: Tuple[Optional[float], Optional[float]]
    explanation: str

    def as_dict(self) -> Dict[str, Any]:
        return {
            'name': self.name,
            'source': self.source,
            'kind': self.kind,
            'value': self.value,
            'units': self.units,
            'limit_type': self.limit_type,
            'valid_range': list(self.valid_range),
            'explanation': self.explanation,
            'available': self.value is not None,
        }


@dataclass
class CompressorLimits:
    """Compressor operating limits read from the map domain."""

    # Corrected speed domain [rpm] from NcMap axis
    nc_map_min_rpm: Optional[float] = None
    nc_map_max_rpm: Optional[float] = None
    # Corrected mass flow domain [kg/s] from WcMap min/max across all speed lines
    wc_map_min_kg_s: Optional[float] = None
    wc_map_max_kg_s: Optional[float] = None
    # Pressure-ratio domain [-] from PRmap axis
    pr_map_min: Optional[float] = None
    pr_map_max: Optional[float] = None
    # Surge line: None unless an explicit, defensible surge line exists in the map
    surge_line_available: bool = False
    surge_margin_available: bool = False
    # Choke boundary: None unless explicitly identified in the map
    choke_available: bool = False

    def as_dict(self) -> Dict[str, Any]:
        return {
            'nc_map_min_rpm': self.nc_map_min_rpm,
            'nc_map_max_rpm': self.nc_map_max_rpm,
            'wc_map_min_kg_s': self.wc_map_min_kg_s,
            'wc_map_max_kg_s': self.wc_map_max_kg_s,
            'pr_map_min': self.pr_map_min,
            'pr_map_max': self.pr_map_max,
            'surge_line_available': self.surge_line_available,
            'surge_margin_available': self.surge_margin_available,
            'choke_available': self.choke_available,
        }


@dataclass
class TurbineLimits:
    """Turbine operating limits read from the map domain."""

    np_map_min_rpm: Optional[float] = None
    np_map_max_rpm: Optional[float] = None
    wp_map_min_kg_s: Optional[float] = None
    wp_map_max_kg_s: Optional[float] = None
    pr_map_min: Optional[float] = None
    pr_map_max: Optional[float] = None

    def as_dict(self) -> Dict[str, Any]:
        return {
            'np_map_min_rpm': self.np_map_min_rpm,
            'np_map_max_rpm': self.np_map_max_rpm,
            'wp_map_min_kg_s': self.wp_map_min_kg_s,
            'wp_map_max_kg_s': self.wp_map_max_kg_s,
            'pr_map_min': self.pr_map_min,
            'pr_map_max': self.pr_map_max,
        }


@dataclass
class EngineLimits:
    """Engine-level limits."""

    # Maximum turbine inlet temperature [K] - physical design limit
    t4_max_K: Optional[float] = None
    # Maximum corrected shaft speed [rpm] - map-data limit
    n_corrected_max_rpm: Optional[float] = None
    # Maximum compressor discharge pressure [Pa] - provisional
    p2_max_Pa: Optional[float] = None
    # Fuel-air ratio limits - provisional unless a validated physical limit exists
    far_min: Optional[float] = None
    far_max: Optional[float] = None

    def as_dict(self) -> Dict[str, Any]:
        return {
            't4_max_K': self.t4_max_K,
            'n_corrected_max_rpm': self.n_corrected_max_rpm,
            'p2_max_Pa': self.p2_max_Pa,
            'far_min': self.far_min,
            'far_max': self.far_max,
        }


@dataclass
class OperatingLimits:
    """Complete documented operating-limit set."""

    compressor: CompressorLimits = field(default_factory=CompressorLimits)
    turbine: TurbineLimits = field(default_factory=TurbineLimits)
    engine: EngineLimits = field(default_factory=EngineLimits)
    limits: List[Limit] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {
            'compressor': self.compressor.as_dict(),
            'turbine': self.turbine.as_dict(),
            'engine': self.engine.as_dict(),
            'limits': [l.as_dict() for l in self.limits],
        }


# ---------------------------------------------------------------------------
# Default limit set for the calibrated Phase 11 engine
# ---------------------------------------------------------------------------

def default_limits(
    comp_map,
    turb_map,
    comp_scalars: dict,
    turb_scalars: dict,
    t4_design_K: float,
) -> OperatingLimits:
    """Build the documented operating-limit set from the calibrated maps.

    Limits come from map domains (map-data) and the design T4 limit
    (physical). Nothing is invented.
    """
    limits: List[Limit] = []

    # ---- Compressor limits (map-data) ----
    nc_vals = comp_map.axis_values[comp_map.axis_names.index('NcMap')]
    wc_arr = comp_map.output_arrays['WcMap']  # lbm/s
    pr_arr = comp_map.output_arrays['PRmap']  # pressure ratio [-]

    nc_min = float(np_min(nc_vals))
    nc_max = float(np_max(nc_vals))
    pr_min = float(np_min(pr_arr))
    pr_max = float(np_max(pr_arr))
    wc_min_kg_s = float(np_min(wc_arr)) * LBM_S_TO_KG_S
    wc_max_kg_s = float(np_max(wc_arr)) * LBM_S_TO_KG_S

    comp = CompressorLimits(
        nc_map_min_rpm=nc_min,
        nc_map_max_rpm=nc_max,
        wc_map_min_kg_s=wc_min_kg_s,
        wc_map_max_kg_s=wc_max_kg_s,
        pr_map_min=pr_min,
        pr_map_max=pr_max,
        # NCP01/LPT2269 expose no explicit surge line or choke boundary.
        surge_line_available=False,
        surge_margin_available=False,
        choke_available=False,
    )

    limits.extend([
        Limit(
            name='compressor corrected speed minimum',
            source=LimitSource.MAP_DATA,
            kind='compressor',
            value=nc_min,
            units='rpm',
            limit_type=LimitType.MINIMUM,
            valid_range=(None, None),
            explanation='Minimum NcMap axis value of the compressor map '
                        '(NCP01). Domain limit, not a stability boundary.',
        ),
        Limit(
            name='compressor corrected speed maximum',
            source=LimitSource.MAP_DATA,
            kind='compressor',
            value=nc_max,
            units='rpm',
            limit_type=LimitType.MAXIMUM,
            valid_range=(None, None),
            explanation='Maximum NcMap axis value of the compressor map '
                        '(NCP01). Domain limit, not a stability boundary.',
        ),
        Limit(
            name='compressor corrected mass flow minimum',
            source=LimitSource.MAP_DATA,
            kind='compressor',
            value=wc_min_kg_s,
            units='kg/s',
            limit_type=LimitType.MINIMUM,
            valid_range=(None, None),
            explanation='Minimum WcMap value across the compressor map '
                        '(NCP01, lbm/s converted to kg/s). Domain limit.',
        ),
        Limit(
            name='compressor corrected mass flow maximum',
            source=LimitSource.MAP_DATA,
            kind='compressor',
            value=wc_max_kg_s,
            units='kg/s',
            limit_type=LimitType.MAXIMUM,
            valid_range=(None, None),
            explanation='Maximum WcMap value across the compressor map '
                        '(NCP01, lbm/s converted to kg/s). Domain limit.',
        ),
        Limit(
            name='compressor pressure-ratio map minimum',
            source=LimitSource.MAP_DATA,
            kind='compressor',
            value=pr_min,
            units='-',
            limit_type=LimitType.MINIMUM,
            valid_range=(None, None),
            explanation='Minimum PRmap axis value of the compressor map.',
        ),
        Limit(
            name='compressor pressure-ratio map maximum',
            source=LimitSource.MAP_DATA,
            kind='compressor',
            value=pr_max,
            units='-',
            limit_type=LimitType.MAXIMUM,
            valid_range=(None, None),
            explanation='Maximum PRmap axis value of the compressor map.',
        ),
        Limit(
            name='compressor surge margin',
            source=LimitSource.PROVISIONAL,
            kind='compressor',
            value=None,
            units='-',
            limit_type=LimitType.MINIMUM,
            valid_range=(0.0, 1.0),
            explanation=(
                'UNAVAILABLE: the NCP01 map exposes no explicit surge line '
                'and no defensible choke boundary. A minimum R-line or map '
                'edge is not a validated stability boundary, so no surge '
                'margin is reported and no artificial surge line is created.'
            ),
        ),
    ])

    # ---- Turbine limits (map-data) ----
    np_vals = turb_map.axis_values[turb_map.axis_names.index('NpMap')]
    turb_pr_vals = turb_map.axis_values[turb_map.axis_names.index('PRmap')]
    wp_arr = turb_map.output_arrays['WpMap']  # lbm/s

    turb = TurbineLimits(
        np_map_min_rpm=float(np_min(np_vals)),
        np_map_max_rpm=float(np_max(np_vals)),
        wp_map_min_kg_s=float(np_min(wp_arr)) * LBM_S_TO_KG_S,
        wp_map_max_kg_s=float(np_max(wp_arr)) * LBM_S_TO_KG_S,
        pr_map_min=float(np_min(turb_pr_vals)),
        pr_map_max=float(np_max(turb_pr_vals)),
    )

    limits.extend([
        Limit(
            name='turbine corrected speed minimum',
            source=LimitSource.MAP_DATA,
            kind='turbine',
            value=turb.np_map_min_rpm,
            units='rpm',
            limit_type=LimitType.MINIMUM,
            valid_range=(None, None),
            explanation='Minimum NpMap axis value of the turbine map (LPT2269).',
        ),
        Limit(
            name='turbine corrected speed maximum',
            source=LimitSource.MAP_DATA,
            kind='turbine',
            value=turb.np_map_max_rpm,
            units='rpm',
            limit_type=LimitType.MAXIMUM,
            valid_range=(None, None),
            explanation='Maximum NpMap axis value of the turbine map (LPT2269).',
        ),
        Limit(
            name='turbine corrected mass flow minimum',
            source=LimitSource.MAP_DATA,
            kind='turbine',
            value=turb.wp_map_min_kg_s,
            units='kg/s',
            limit_type=LimitType.MINIMUM,
            valid_range=(None, None),
            explanation='Minimum WpMap value across the turbine map '
                        '(LPT2269, lbm/s converted to kg/s).',
        ),
        Limit(
            name='turbine corrected mass flow maximum',
            source=LimitSource.MAP_DATA,
            kind='turbine',
            value=turb.wp_map_max_kg_s,
            units='kg/s',
            limit_type=LimitType.MAXIMUM,
            valid_range=(None, None),
            explanation='Maximum WpMap value across the turbine map '
                        '(LPT2269, lbm/s converted to kg/s).',
        ),
        Limit(
            name='turbine pressure-ratio map minimum',
            source=LimitSource.MAP_DATA,
            kind='turbine',
            value=turb.pr_map_min,
            units='-',
            limit_type=LimitType.MINIMUM,
            valid_range=(None, None),
            explanation='Minimum PRmap axis value of the turbine map.',
        ),
        Limit(
            name='turbine pressure-ratio map maximum',
            source=LimitSource.MAP_DATA,
            kind='turbine',
            value=turb.pr_map_max,
            units='-',
            limit_type=LimitType.MAXIMUM,
            valid_range=(None, None),
            explanation='Maximum PRmap axis value of the turbine map.',
        ),
    ])

    # ---- Engine-level limits ----
    # T4 max: physical design limit (the design-point calibration value).
    eng = EngineLimits(
        t4_max_K=t4_design_K,
        n_corrected_max_rpm=nc_max,
        p2_max_Pa=None,
        far_min=None,
        far_max=None,
    )

    limits.extend([
        Limit(
            name='maximum turbine inlet temperature (T4)',
            source=LimitSource.PHYSICAL,
            kind='engine',
            value=t4_design_K,
            units='K',
            limit_type=LimitType.MAXIMUM,
            valid_range=(0.0, None),
            explanation=(
                'Physical design limit: the calibrated design-point T4 '
                '(t3_target_K). The throttle schedule may not exceed this.'
            ),
        ),
        Limit(
            name='maximum corrected shaft speed',
            source=LimitSource.MAP_DATA,
            kind='engine',
            value=nc_max,
            units='rpm',
            limit_type=LimitType.MAXIMUM,
            valid_range=(None, None),
            explanation='Derived from compressor NcMap maximum (map-data limit).',
        ),
        Limit(
            name='compressor discharge pressure (P2) maximum',
            source=LimitSource.PROVISIONAL,
            kind='engine',
            value=None,
            units='Pa',
            limit_type=LimitType.MAXIMUM,
            valid_range=(None, None),
            explanation=(
                'UNAVAILABLE: no mechanical or material discharge-pressure '
                'limit is represented in the model. Not assumed.'
            ),
        ),
        Limit(
            name='fuel-air ratio minimum',
            source=LimitSource.PROVISIONAL,
            kind='engine',
            value=None,
            units='-',
            limit_type=LimitType.MINIMUM,
            valid_range=(0.0, None),
            explanation=(
                'UNAVAILABLE: no combustion-stability / flameout limit is '
                'represented in the model. Low-throttle combustion operability '
                'is not claimed.'
            ),
        ),
        Limit(
            name='fuel-air ratio maximum',
            source=LimitSource.PROVISIONAL,
            kind='engine',
            value=None,
            units='-',
            limit_type=LimitType.MAXIMUM,
            valid_range=(0.0, 0.1),
            explanation=(
                'UNAVAILABLE: no validated physical FAR limit is represented. '
                'The off-design solver clamps FAR to (0, 0.1] for numerical '
                'robustness only; this clamp is not a certified limit.'
            ),
        ),
    ])

    return OperatingLimits(
        compressor=comp,
        turbine=turb,
        engine=eng,
        limits=limits,
    )


# --- small local helpers to avoid a numpy import where not needed ---

def np_min(a) -> float:
    import numpy as np
    return float(np.min(a))


def np_max(a) -> float:
    import numpy as np
    return float(np.max(a))


# Conversion constant (imported lazily to avoid a hard dependency cycle)
LBM_S_TO_KG_S = 0.45359237
