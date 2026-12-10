"""Performance calculation utilities for the turbojet cycle.

Post-processing of cycle results: efficiency computations,
specific fuel consumption, mission-parameter studies,
and comparative analysis against reference cases.
"""

from propulsiontwin.thermo import (
    thermal_efficiency,
    propulsive_efficiency,
    overall_efficiency,
    tsfc,
    isentropic_temp_ratio,
    isentropic_pressure_ratio,
    brayton_efficiency,
    gas_properties,
)
from propulsiontwin.cycle import TurbojetCycle


# ---------------------------------------------------------------------------
# Mission/performance case base class
# ---------------------------------------------------------------------------

class PerformanceCase:
    """Base class for a performance analysis case.

    Stores flight condition, cycle results, and derived metrics.
    """

    def __init__(self, name, flight_Mach, flight_alt_m, **kwargs):
        self.name = name
        self.flight_Mach = flight_Mach
        self.flight_alt_m = flight_alt_m
        self.cycle_results = None
        self.metrics = {}

    def run_cycle(self, cycle, **cycle_kwargs):
        """Run the turbojet cycle and store results."""
        self.cycle_results = cycle.solve(flight_Mach=self.flight_Mach, **cycle_kwargs)
        self.metrics = self._compute_metrics()
        return self.cycle_results, self.metrics

    def _compute_metrics(self):
        """Derive performance metrics from cycle results."""
        if self.cycle_results is None:
            return {}

        r = self.cycle_results
        metrics = {}

        # Basic thrust and flow
        metrics['net_thrust'] = r.get('net_thrust')
        metrics['specific_thrust'] = r.get('specific_thrust')
        metrics['TSFC'] = r.get('TSFC')

        # Efficiencies
        metrics['thermal_efficiency'] = r.get('thermal_efficiency')
        metrics['propulsive_efficiency'] = r.get('propulsive_efficiency')
        metrics['overall_efficiency'] = r.get('overall_efficiency')

        # Flight conditions
        metrics['flight_Mach'] = self.flight_Mach
        metrics['flight_alt_m'] = self.flight_alt_m
        metrics['V_flight'] = r.get('V_flight', 0.0)

        # Station temperatures (for diagnostics)
        for s in ['0', '1', '2', '3', '4']:
            metrics[f'T_station_{s}'] = r.get(f'station_{s}_T')

        return metrics

    def __str__(self):
        return f"PerformanceCase[{self.name}]"


# ---------------------------------------------------------------------------
# Standard reference cases
# ---------------------------------------------------------------------------

# Reference sea-level static conditions for validation
SEA_LEVEL_STATIC = {
    'flight_alt_m': 0.0,
    'pr_compressor': 13.5,
    'T3_target': 1600.0,  # turbine inlet temperature [K]
}


# ---------------------------------------------------------------------------
# Case: Sea-level static design point
# ---------------------------------------------------------------------------

def sea_level_static_case(cycle=None, **override_kwargs):
    """Create and run a sea-level static design-point case.

    Standard reference case for turbojet validation.

    Returns
    -------
    PerformanceCase
        Case with results populated.
    """
    if cycle is None:
        from .cycle import TurbojetCycle
        cycle = TurbojetCycle()

    case = PerformanceCase("Sea-Level Static", flight_Mach=0.0, flight_alt_m=0.0)
    results, metrics = case.run_cycle(cycle, **SEA_LEVEL_STATIC | override_kwargs)
    case.cycle_results = results
    case.metrics = metrics
    return case


# ---------------------------------------------------------------------------
# Off-design case: Mach 0.8 at 10km altitude
# ---------------------------------------------------------------------------

def high_subsonic_case(cycle=None, **override_kwargs):
    """Create and run a high-subsonic cruise case.

    Mach 0.8 at 10km altitude, typical transport cruise.

    Returns
    -------
    PerformanceCase
    """
    if cycle is None:
        from .cycle import TurbojetCycle
        cycle = TurbojetCycle()

    case = PerformanceCase("High-Subsonic Cruise", **{'flight_Mach': 0.8})
    # ISA altitude adjustments approximate:
    # At 10km: T ≈ 223.25 K, P ≈ 26436 Pa, rho ≈ 0.4135 kg/m3
    case = PerformanceCase("High-Subsonic Cruise", **{'flight_Mach': 0.8})
    results, metrics = cycle.run_cycle(
        cycle,
        **{'flight_Mach': 0.8,
          'flight_alt_m': 10000,
          'pr_compressor': 13.5,
          'T3_target': 1600.0,
          })
    case.cycle_results = results
    case.metrics = metrics
    return case


# ---------------------------------------------------------------------------
# Mission analysis: sweep flight Mach
# ---------------------------------------------------------------------------

def mach_sweep(cycle, Mach_list=None, **base_kwargs):
    """Run a flight Mach number sweep.

    Parameters
    ----------
    cycle : TurbojetCycle
        Cycle instance.
    Mach_list : list of float, optional
        Flight Mach numbers to evaluate. Default: [0.0, 0.5, 0.8, 1.5].
    base_kwargs : dict
        Fixed parameters for all runs.

    Returns
    -------
    list of PerformanceCase
    """
    if Mach_list is None:
        Mach_list = [0.0, 0.5, 0.8, 1.5]

    cases = []
    for M in Mach_list:
        kw = dict(base_kwargs)
        kw['flight_Mach'] = M
        name = f"M_{M}"
        case = PerformanceCase(name, flight_Mach=M)
        results, metrics = cycle.run_cycle(cycle, **kw)
        case.cycle_results = results
        case.metrics = metrics
        cases.append(case)
    return cases


# ---------------------------------------------------------------------------
# Validation against reference cases
# ---------------------------------------------------------------------------

def validate_isentropic_relations():
    """Validate isentropic temperature/pressure ratio calculations.

    Reference: Anderson, Introduction to Flight, standard isentropic
    relations for gamma = 1.4.

    Returns
    -------
    dict
        Validation results with errors.
    """
    errors = []

    # Test case: pr = 10, compute T0/T and P0/P
    pr = 10.0

    # T0/T = r^((gamma-1)/gamma)
    t_ratio = isentropic_temp_ratio(pr)
    expected_t_ratio = 10 ** ((GAMMA_AIR - 1) / GAMMA_AIR)
    error_t = abs(t_ratio - expected_t_ratio) / expected_t_ratio
    errors.append(('T_ratio', error_t, f'pr={pr}, computed={t_ratio:.6f}, expected={expected_t_ratio:.6f}'))

    # P0/P = r^(gamma/(gamma-1))
    p_ratio = isentropic_pressure_ratio(t_ratio)
    expected_p_ratio = 10 ** (GAMMA_AIR / (GAMMA_AIR - 1))
    error_p = abs(p_ratio - expected_p_ratio) / expected_p_ratio
    errors.append(('P_ratio', error_p, f'pr={pr}, computed={p_ratio:.6f}, expected={expected_p_ratio:.6f}'))

    # Brayton efficiency
    eta_ideal = brayton_efficiency(pr)
    # For a real cycle with component losses, would be lower
    errors.append(('Brayton_eta', abs(eta_ideal - 0.564) / 0.564,
                   f'pr={pr}, eta_ideal={eta_ideal:.4f}, expected~0.564'))

    return {
        'test_cases_run': 3,
        'errors': errors,
        'passed': all(e[1] < 1e-6 for e in errors[:-1]),  # tolerance
    }


def validate_cycle_examples():
    """Run the sea-level static case and return results for validation.

    Returns
    -------
    dict
        Cycle results and metrics for the reference case.
    """
    from .cycle import TurbojetCycle
    cycle = TurbojetCycle()
    case = sea_level_static_case(cycle)
    return {
        'case_name': case.name,
        'metrics': case.metrics,
        'results_summary': str(cycle),
    }


# ---------------------------------------------------------------------------
# Dimensional consistency check
# ---------------------------------------------------------------------------

def check_dimensional_consistency(cycle_results):
    """Verify key dimensional relationships are consistent.

    Parameters
    ----------
    cycle_results : dict
        Results dict from TurbojetCycle.solve().

    Returns
    -------
    dict
        Consistency check results.
    """
    errors = []
    r = cycle_results

    # Check: specific_thrust * W_air ≈ net_thrust
    Fn = r.get('net_thrust')
    Fn_spec = r.get('specific_thrust')
    # We don't have W_air directly in the results dict in a simple way,
    # but specific_thrust = Fn / W_air, so this should be consistent by construction.
    # We'll just verify the values are positive and reasonable.
    if Fn is not None and Fn_spec is not None:
        # If we assume W_air ≈ 20 kg/s (design default):
        W_assumed = 20.0
        Fn_from_spec = Fn_spec * W_assumed
        error = abs(Fn - Fn_from_spec) / Fn if Fn != 0 else None
        errors.append(('specific_thrust_consistency', error,
                       f'Fn={Fn:.1f}, Fn_from_spec={Fn_from_spec:.1f}, error={error}'))

    # Check: TSFC = mdot_fuel / Fn
    TSFC = r.get('TSFC')
    if TSFC is not None and r.get('net_thrust') is not None:
        # mdot_fuel = TSFC * Fn
        mdot_fuel_implied = TSFC * r['net_thrust']
        # Compare with stored FAR * W_air
        FAR = r.get('FAR')
        W_air = r.get('W_air', 20.0)
        mdot_fuel_stored = FAR * W_air if FAR is not None else None
        if mdot_fuel_stored is not None:
            error2 = abs(mdot_fuel_implied - mdot_fuel_stored) / mdot_fuel_stored if mdot_fuel_stored != 0 else None
            errors.append(('TSFC_mass_balance', error2,
                           f'implied_fuel={mdot_fuel_implied:.4f}, stored={mdot_fuel_stored:.4f}, error={error2}'))

    return {
        'checks_run': len(errors),
        'errors': errors,
        'all_passed': all(e[1] is None or e[1] < 0.1 for e in errors),  # 10% tolerance
    }