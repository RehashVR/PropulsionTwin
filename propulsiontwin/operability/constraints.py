"""Constraint evaluation against off-design solver outputs.

Compares a computed operating point against the documented operating limits
and produces a ConstraintReport listing every active/violated constraint.
Does NOT duplicate thermodynamic calculations - it reuses OffDesignResult
fields and the compressor/turbine map models only for boundary checks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ..mapped_engine import OffDesignResult
from .limits import (
    OperatingLimits, CompressorLimits, TurbineLimits, EngineLimits,
    LimitSource, LimitType,
)
from ..mapped_engine.corrected_vars import corrected_flow, corrected_speed


@dataclass
class ConstraintEvaluation:
    """Result of evaluating a single constraint."""

    name: str
    kind: str              # 'compressor' | 'turbine' | 'engine'
    source: str            # LimitSource.*
    limit_type: str        # LimitType.MINIMUM / MAXIMUM
    limit_value: Optional[float]
    actual_value: Optional[float]
    units: str
    margin: Optional[float]  # actual - limit (positive = inside for max, etc.)
    status: str            # 'ok' | 'violated' | 'unavailable' | 'not_applicable'
    explanation: str

    def as_dict(self) -> Dict[str, Any]:
        return {
            'name': self.name,
            'kind': self.kind,
            'source': self.source,
            'limit_type': self.limit_type,
            'limit_value': self.limit_value,
            'actual_value': self.actual_value,
            'units': self.units,
            'margin': self.margin,
            'status': self.status,
            'explanation': self.explanation,
        }


@dataclass
class ConstraintReport:
    """Complete constraint report for one operating point."""

    evaluations: List[ConstraintEvaluation] = field(default_factory=list)
    violated: List[str] = field(default_factory=list)
    active: List[str] = field(default_factory=list)
    margin_available: Dict[str, bool] = field(default_factory=dict)
    all_ok: bool = False

    def as_dict(self) -> Dict[str, Any]:
        return {
            'evaluations': [e.as_dict() for e in self.evaluations],
            'violated': self.violated,
            'active': self.active,
            'margin_available': self.margin_available,
            'all_ok': self.all_ok,
        }


def _margin(actual: Optional[float], limit: Optional[float], limit_type: str):
    if actual is None or limit is None:
        return None
    if limit_type == LimitType.MAXIMUM:
        return limit - actual          # positive = inside
    return actual - limit              # positive = inside (minimum)


def evaluate_constraints(
    result: OffDesignResult,
    limits: OperatingLimits,
    t4_K: float,
    comp_scalars: Optional[Dict[str, float]] = None,
    turb_scalars: Optional[Dict[str, float]] = None,
) -> ConstraintReport:
    """Evaluate all documented limits against an off-design result.

    Map-domain limits are evaluated in *unscaled map coordinates*:
      NcMap = Nc / s_Nc,  WcMap = Wc / s_Wc,  PRmap = (PR-1)/s_PR + 1.
    This keeps actual and limit values in the same units.

    Parameters
    ----------
    result : OffDesignResult
        Converged off-design operating point.
    limits : OperatingLimits
        Documented limit set (from limits.default_limits).
    t4_K : float
        Turbine-inlet-temperature used for this condition [K].
    comp_scalars, turb_scalars : dict, optional
        Map scalars (s_Nc, s_Wc, s_PR, s_eff / s_Np, s_Wp, ...). Required to
        convert engine units to unscaled map coordinates.

    Returns
    -------
    ConstraintReport
        Per-constraint status, margins, and the set of violated/active limits.
    """
    evals: List[ConstraintEvaluation] = []
    violated: List[str] = []
    active: List[str] = []
    margin_available: Dict[str, bool] = {}

    comp = limits.compressor
    turb = limits.turbine
    eng = limits.engine

    c_s = comp_scalars or {}
    t_s = turb_scalars or {}
    s_Nc = c_s.get('s_Nc')
    s_Wc = c_s.get('s_Wc')
    s_PR_c = c_s.get('s_PR')
    s_Np = t_s.get('s_Np')
    s_PR_t = t_s.get('s_PR')

    def to_map(val, scalar):
        return val / scalar if (val is not None and scalar) else None

    def pr_to_map(pr, scalar):
        return (pr - 1.0) / scalar + 1.0 if (pr is not None and scalar) else None

    # ---- Compressor map-domain limits (unscaled map coordinates) ----
    nc_rpm = corrected_speed(result.N_rpm, result.T1_K)
    wc_kg_s = corrected_flow(result.W_air_kg_s, result.T1_K, result.P1_Pa)
    pr_c = result.compressor_off_design.PR

    nc_map = to_map(nc_rpm, s_Nc)
    wc_map = to_map(wc_kg_s, s_Wc)
    pr_c_map = pr_to_map(pr_c, s_PR_c)

    def add(
        name, kind, source, limit_type, limit_value, actual_value, units,
        explanation, margin_available_key=None,
    ):
        margin = _margin(actual_value, limit_value, limit_type)
        status = _status(limit_value, actual_value, limit_type)
        ev = ConstraintEvaluation(
            name=name, kind=kind, source=source,
            limit_type=limit_type, limit_value=limit_value,
            actual_value=actual_value, units=units, margin=margin,
            status=status, explanation=explanation,
        )
        evals.append(ev)
        if status == 'violated':
            violated.append(name)
        if status == 'ok':
            active.append(name)
        if margin_available_key is not None:
            margin_available[margin_available_key] = (
                limit_value is not None and actual_value is not None
            )

    add(
        'compressor corrected speed within map domain', 'compressor',
        LimitSource.MAP_DATA, None, None, nc_map, 'rpm (map coord.)',
        'NcMap = Nc/s_Nc; must lie within NcMap domain.',
    )
    if comp.nc_map_min_rpm is not None:
        add(
            'compressor corrected speed minimum', 'compressor',
            LimitSource.MAP_DATA, LimitType.MINIMUM,
            comp.nc_map_min_rpm, nc_map, 'rpm (map coord.)',
            'Below NcMap minimum: map extrapolation.',
        )
    if comp.nc_map_max_rpm is not None:
        add(
            'compressor corrected speed maximum', 'compressor',
            LimitSource.MAP_DATA, LimitType.MAXIMUM,
            comp.nc_map_max_rpm, nc_map, 'rpm (map coord.)',
            'Above NcMap maximum: map extrapolation.',
        )

    add(
        'compressor corrected flow within map domain', 'compressor',
        LimitSource.MAP_DATA, None, None, wc_map, 'kg/s (map coord.)',
        'WcMap = Wc/s_Wc; must lie within WcMap range.',
    )
    if comp.wc_map_min_kg_s is not None:
        add(
            'compressor corrected mass flow minimum', 'compressor',
            LimitSource.MAP_DATA, LimitType.MINIMUM,
            comp.wc_map_min_kg_s, wc_map, 'kg/s (map coord.)',
            'Below WcMap minimum: map extrapolation.',
        )
    if comp.wc_map_max_kg_s is not None:
        add(
            'compressor corrected mass flow maximum', 'compressor',
            LimitSource.MAP_DATA, LimitType.MAXIMUM,
            comp.wc_map_max_kg_s, wc_map, 'kg/s (map coord.)',
            'Above WcMap maximum: map extrapolation.',
        )

    add(
        'compressor pressure ratio within map domain', 'compressor',
        LimitSource.MAP_DATA, None, None, pr_c_map, '-',
        'PRmap = (PR-1)/s_PR + 1; must lie within PRmap range.',
    )
    if comp.pr_map_min is not None:
        add(
            'compressor pressure-ratio minimum', 'compressor',
            LimitSource.MAP_DATA, LimitType.MINIMUM,
            comp.pr_map_min, pr_c_map, '-',
            'Below PRmap minimum: map extrapolation.',
        )
    if comp.pr_map_max is not None:
        add(
            'compressor pressure-ratio maximum', 'compressor',
            LimitSource.MAP_DATA, LimitType.MAXIMUM,
            comp.pr_map_max, pr_c_map, '-',
            'Above PRmap maximum: map extrapolation.',
        )

    # ---- Turbine map-domain limits (unscaled map coordinates) ----
    # Turbine corrected speed Np = N/sqrt(theta_t4) uses turbine-inlet total
    # temperature T3 (= t4_K), not compressor inlet T1. Nc and Np are the same
    # physical shaft speed corrected to different reference temperatures, so
    # they map to different map coordinates via different scalars.
    np_rpm = corrected_speed(result.N_rpm, result.T3_K)
    wp_target_kg_s = corrected_flow(
        result.W_gas_kg_s, result.T3_K, result.P3_Pa,
    )
    pr_t = result.pr_turbine

    s_Wp = t_s.get('s_Wp')
    np_map = to_map(np_rpm, s_Np)
    wp_map = to_map(wp_target_kg_s, s_Wp)
    pr_t_map = pr_to_map(pr_t, s_PR_t)

    add(
        'turbine corrected speed within map domain', 'turbine',
        LimitSource.MAP_DATA, None, None, np_map, 'rpm (map coord.)',
        'NpMap = Np/s_Np; must lie within NpMap domain.',
    )
    if turb.np_map_min_rpm is not None:
        add(
            'turbine corrected speed minimum', 'turbine',
            LimitSource.MAP_DATA, LimitType.MINIMUM,
            turb.np_map_min_rpm, np_map, 'rpm (map coord.)',
            'Below NpMap minimum.',
        )
    if turb.np_map_max_rpm is not None:
        add(
            'turbine corrected speed maximum', 'turbine',
            LimitSource.MAP_DATA, LimitType.MAXIMUM,
            turb.np_map_max_rpm, np_map, 'rpm (map coord.)',
            'Above NpMap maximum.',
        )

    add(
        'turbine corrected flow within map domain', 'turbine',
        LimitSource.MAP_DATA, None, None, wp_map, 'kg/s (map coord.)',
        'WpMap = Wp/s_Wp; within WpMap range.',
    )
    if turb.wp_map_min_kg_s is not None:
        add(
            'turbine corrected mass flow minimum', 'turbine',
            LimitSource.MAP_DATA, LimitType.MINIMUM,
            turb.wp_map_min_kg_s, wp_map, 'kg/s (map coord.)',
            'Below WpMap minimum.',
        )
    if turb.wp_map_max_kg_s is not None:
        add(
            'turbine corrected mass flow maximum', 'turbine',
            LimitSource.MAP_DATA, LimitType.MAXIMUM,
            turb.wp_map_max_kg_s, wp_map, 'kg/s (map coord.)',
            'Above WpMap maximum.',
        )

    add(
        'turbine pressure ratio within map domain', 'turbine',
        LimitSource.MAP_DATA, None, None, pr_t_map, '-',
        'PRmap_t = (PR_t-1)/s_PR + 1; within PRmap range.',
    )
    if turb.pr_map_min is not None:
        add(
            'turbine pressure-ratio minimum', 'turbine',
            LimitSource.MAP_DATA, LimitType.MINIMUM,
            turb.pr_map_min, pr_t_map, '-',
            'Below PRmap minimum.',
        )
    if turb.pr_map_max is not None:
        add(
            'turbine pressure-ratio maximum', 'turbine',
            LimitSource.MAP_DATA, LimitType.MAXIMUM,
            turb.pr_map_max, pr_t_map, '-',
            'Above PRmap maximum.',
        )

    # ---- Engine-level limits ----
    add(
        'turbine inlet temperature (T4) at or below design limit', 'engine',
        LimitSource.PHYSICAL, LimitType.MAXIMUM,
        eng.t4_max_K, t4_K, 'K',
        'Throttle schedule must not exceed the calibrated design T4.',
    )
    add(
        'corrected shaft speed at or below map maximum', 'engine',
        LimitSource.MAP_DATA, LimitType.MAXIMUM,
        eng.n_corrected_max_rpm, nc_map, 'rpm (map coord.)',
        'Derived from compressor NcMap maximum; compared in unscaled map coords.',
    )
    add(
        'fuel-air ratio within numerical clamp', 'engine',
        LimitSource.PROVISIONAL, None, None, result.FAR, '-',
        'FAR clamp (0, 0.1] is for solver robustness only; not a certified '
        'combustion limit.',
    )
    add(
        'shaft-power balance satisfied', 'engine',
        LimitSource.PHYSICAL, None, None,
        abs(result.shaft_power_residual_W), 'W',
        'Residual should be ~0 W for a converged solution.',
        margin_available_key='shaft_power',
    )
    nozzle_residual = getattr(result, 'nozzle_mass_flow_residual', None)
    add(
        'mass-flow compatibility satisfied', 'engine',
        LimitSource.PHYSICAL, None, None,
        (abs(nozzle_residual) if nozzle_residual is not None else None), 'kg/s',
        'Nozzle residual should be ~0 kg/s for a converged solution.',
        margin_available_key='mass_flow',
    )

    # ---- Surge / choke margin availability (NOT values) ----
    # No explicit surge line exists in NCP01/LPT2269; margins are unavailable.
    margin_available['surge'] = comp.surge_margin_available
    margin_available['choke'] = comp.choke_available

    all_ok = len(violated) == 0

    return ConstraintReport(
        evaluations=evals,
        violated=violated,
        active=active,
        margin_available=margin_available,
        all_ok=all_ok,
    )


def _status(
    limit_value: Optional[float],
    actual_value: Optional[float],
    limit_type: Optional[str],
) -> str:
    if limit_value is None or actual_value is None or limit_type is None:
        return 'unavailable'
    m = _margin(actual_value, limit_value, limit_type)
    if m >= 0:
        return 'ok'
    return 'violated'
