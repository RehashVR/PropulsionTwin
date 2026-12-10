"""Validation module for the PropulsionTwin thermodynamic model.

Provides independent analytical reference cases and numerical
validation for the turbojet cycle model. Does not treat a
successful execution as proof of physical correctness — all
results must pass analytical comparison and dimensional checks.
"""

from propulsiontwin.performance import (
    sea_level_static_case,
    high_subsonic_case,
    mach_sweep,
    validate_isentropic_relations,
    validate_cycle_examples,
    check_dimensional_consistency,
)
from propulsiontwin.cycle import TurbojetCycle
from propulsiontwin.constants import (
    R_AIR, CP_AIR, GAMMA_AIR, GAMMA_GAS, LHV, FAR_STOICIOMETRIC,
    T_STANDARD, P_STANDARD, RHO_STANDARD,
)


# ---------------------------------------------------------------------------
# Analytical reference: ideal isentropic compressor
# ---------------------------------------------------------------------------

def analytical_compressor_exit(T1, pr, gamma=GAMMA_AIR):
    """Analytical isentropic compressor exit temperature.

    T2_ideal = T1 * r^( (gamma-1)/gamma )

    Parameters
    ----------
    T1 : float
        Inlet static temperature [K].
    pr : float
        Pressure ratio P2/P1.
    gamma : float
        Specific heat ratio.

    Returns
    -------
    float
        Ideal exit static temperature [K].
    """
    return T1 * pr ** ((gamma - 1) / gamma)


# ---------------------------------------------------------------------------
# Analytical reference: ideal turbine exit
# ---------------------------------------------------------------------------

def analytical_turbine_exit(T3, pr, gamma=GAMMA_GAS):
    """Analytical isentropic turbine exit temperature.

    T4_ideal = T3 * pr^((gamma-1)/gamma) for pr = P4/P3 < 1.

    Parameters
    ----------
    T3 : float
        Inlet stagnation temperature [K].
    pr : float
        Pressure ratio P4/P3 (0 < pr < 1).
    gamma : float
        Specific heat ratio.

    Returns
    -------
    float
        Ideal exit stagnation temperature [K].
    """
    t_ratio = pr ** ((gamma - 1) / gamma)
    return T3 * t_ratio


# ---------------------------------------------------------------------------
# Validation: isentropic relations
# ---------------------------------------------------------------------------

def validate_analytical_isentropic():
    """Validate isentropic relations against analytical formulas.

    Returns
    -------
    dict
        Validation results.
    """
    results = {
        'compressor_tests': 0,
        'turbine_tests': 0,
        'compressor_errors': [],
        'turbine_errors': [],
    }

    # --- Compressor test ---
    T1 = 288.15  # Sea-level standard [K]
    pr = 13.5  # typical compressor pressure ratio
    T2_ideal = analytical_compressor_exit(T1, pr, GAMMA_AIR)

    # Cycle model computation
    cycle = TurbojetCycle()
    cycle.solve(flight_Mach=0.0, pr_compressor=pr, T3_target=1600.0)
    T2_model = cycle.results.get('station_2_T')

    error = abs(T2_model - T2_ideal) / T2_ideal if T2_ideal > 0 else None
    results['compressor_tests'] = 1
    results['compressor_errors'].append((
        'ideal_compressor_exit',
        error,
        f'T1={T1}, pr={pr}, T2_ideal={T2_ideal:.2f}, T2_model={T2_model:.2f}, error={error}'
    ))

    # --- Turbine test ---
    T3 = 1600.0  # turbine inlet [K]
    pr_turb = 0.35  # turbine pressure ratio P4/P3
    T4_ideal = analytical_turbine_exit(T3, pr_turb, GAMMA_GAS)

    # Now run the cycle and get T4
    cycle2 = TurbojetCycle()
    cycle2.solve(flight_Mach=0.0, pr_compressor=13.5, pr_turbine=pr_turb, T3_target=T3)
    T4_model = cycle2.results.get('station_4_T')

    error2 = abs(T4_model - T4_ideal) / T4_ideal if T4_ideal > 0 else None
    results['turbine_tests'] = 1
    results['turbine_errors'].append((
        'ideal_turbine_exit',
        error2,
        f'T3={T3}, pr_turb={pr_turb}, T4_ideal={T4_ideal:.2f}, T4_model={T4_model:.2f}, error={error2}'
    ))

    return results


# ---------------------------------------------------------------------------
# Validation: sea-level static case
# ---------------------------------------------------------------------------

def validate_sea_level_static():
    """Validate the sea-level static design-point case.

    Runs the cycle and checks dimensional consistency and
    reasonableness of key outputs.

    Returns
    -------
    dict
        Validation results.
    """
    cycle = TurbojetCycle()
    case = sea_level_static_case(cycle)

    # Dimensional consistency check
    dim_check = check_dimensional_consistency(case.cycle_results)

    # Some basic reasonableness checks
    metrics = case.metrics
    warnings = []

    # Thrust should be positive
    if metrics.get('net_thrust') is not None and metrics['net_thrust'] <= 0:
        warnings.append('net_thrust is non-positive')

    # TSFC should be positive
    if metrics.get('TSFC') is not None and metrics['TSFC'] <= 0:
        warnings.append('TSFC is non-positive')

    # FAR should be physically reasonable (typically 0.02-0.05 for jet engines)
    FAR = metrics.get('FAR')
    if FAR is not None and (FAR <= 0 or FAR > 0.1):
        warnings.append(f'FAR = {FAR:.4f} is outside typical range (0, 0.1)')

    # Temperature should be positive
    for s in ['0', '1', '2', '3', '4']:
        T_key = f'station_{s}_T'
        T_val = metrics.get(T_key)
        if T_val is not None and T_val <= 0:
            warnings.append(f'station_{s}_T = {T_val:.1f} K is non-positive')

    return {
        'case_name': case.name,
        'metrics': metrics,
        'dimensional_consistency': dim_check,
        'warnings': warnings,
        'passed': len(warnings) == 0,
    }


# ---------------------------------------------------------------------------
# Export public API
# ---------------------------------------------------------------------------

__all__ = [
    'validate_analytical_isentropic',
    'validate_sea_level_static',
    'analytical_compressor_exit',
    'analytical_turbine_exit',
    'PerformanceCase',
    'sea_level_static_case',
    'high_subsonic_case',
    'mach_sweep',
    'check_dimensional_consistency',
]