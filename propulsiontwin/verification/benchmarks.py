"""Benchmark case definitions for Phase 10 verification.

Defines standard benchmark cases for PropulsionTwin turbojet verification
against independent reference implementations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from pathlib import Path


@dataclass
class BenchmarkCase:
    """Definition of a verification benchmark case.

    Attributes
    ----------
    name : str
        Unique identifier for the benchmark case.
    description : str
        Human-readable description of the case.
    family : tuple[str, str, float]
        Configuration family: (property_model, nozzle_type, epsilon).
    mission : dict[str, float]
        Mission operating conditions (altitude_m, flight_mach).
    design_variables : dict[str, float]
        Design variables for the engine cycle.
    reference_outputs : dict[str, float] | None
        Expected reference outputs if available (for regression testing).
    tolerances : dict[str, float]
        Acceptable relative tolerances for each output.
    metadata : dict[str, Any]
        Additional metadata (e.g., reference source, validation status).
    """
    name: str
    description: str
    family: tuple[str, str, float]
    mission: dict[str, float]
    design_variables: dict[str, float]
    reference_outputs: dict[str, float] | None = None
    tolerances: dict[str, float] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        # Set default tolerances if not provided
        default_tolerances = {
            'net_thrust_N': 1e-3,      # 0.1%
            'TSFC_kg_per_N_s': 1e-3,   # 0.1%
            'station_pressure': 1e-3,  # 0.1%
            'station_temperature': 1e-3,  # 0.1%
            'mass_flow': 1e-3,         # 0.1%
            'efficiency': 1e-3,        # 0.1%
        }
        for key, default_val in default_tolerances.items():
            if key not in self.tolerances:
                self.tolerances[key] = default_val

        # Set default mission if not provided
        if not self.mission:
            self.mission = {
                'altitude_m': 10000.0,
                'flight_mach': 0.8,
            }
        
        # Set default family if not provided
        if not self.family:
            self.family = ('constant', 'convergent', 1.0)


# ============================================================
# Standard Benchmark Cases
# ============================================================

# Baseline Phase 9 configuration - constant_convergent, sea-level static
CASE_SLS_BASELINE = BenchmarkCase(
    name='sls_baseline',
    description='Sea-level static baseline - constant_convergent, epsilon=1.0',
    family=('constant', 'convergent', 1.0),
    mission={
        'altitude_m': 0.0,
        'flight_mach': 0.0,
    },
    design_variables={
        'pr_compressor': 13.5,
        't3_target': 1600.0,
        'eta_c': 0.85,
        'eta_t': 0.86,
        'eta_comb': 1.0,
    },
    reference_outputs={
        'net_thrust_N': 22904.0,  # from Phase 9 baseline
        'TSFC_kg_per_N_s': 3.96e-5,
        'specific_net_thrust_N_per_kgs': 1145.2,
        'fuel_air_ratio': 0.0288,
    },
    tolerances={
        'net_thrust_N': 5e-3,  # 0.5%
        'TSFC_kg_per_N_s': 5e-3,  # 0.5%
    },
    metadata={
        'source': 'Phase 9 baseline',
        'validation_status': 'verified',
    }
)

# Phase 9 baseline - Mach 0.8 at 10km
CASE_CRUISE_BASELINE = BenchmarkCase(
    name='cruise_baseline',
    description='Cruise baseline - Mach 0.8 at 10km altitude',
    family=('constant', 'convergent', 1.0),
    mission={
        'altitude_m': 10000.0,
        'flight_mach': 0.8,
    },
    design_variables={
        'pr_compressor': 13.5,
        't3_target': 1600.0,
        'eta_c': 0.85,
        'eta_t': 0.86,
        'eta_comb': 1.0,
    },
    reference_outputs={
        'net_thrust_N': 18406.0,
        'TSFC_kg_per_N_s': 3.96e-5,
    },
    tolerances={
        'net_thrust_N': 5e-3,
        'TSFC_kg_per_N_s': 5e-3,
    },
    metadata={
        'source': 'Phase 9 baseline',
        'validation_status': 'verified',
    }
)

# Phase 9 best thrust configuration
CASE_OPT_MAX_THRUST = BenchmarkCase(
    name='opt_max_thrust',
    description='Phase 9 optimized for maximum net thrust',
    family=('constant', 'convergent', 1.0),
    mission={
        'altitude_m': 10000.0,
        'flight_mach': 0.8,
    },
    design_variables={
        'pr_compressor': 16.08,
        't3_target': 1382.5,
        'eta_c': 0.8915,
        'eta_t': 0.8850,
        'eta_comb': 1.0,
    },
    reference_outputs={
        'net_thrust_N': 15171.0,
        'TSFC_kg_per_N_s': 3.92e-5,
    },
    tolerances={
        'net_thrust_N': 5e-3,
        'TSFC_kg_per_N_s': 5e-3,
    },
    metadata={
        'source': 'Phase 9 optimization',
        'validation_status': 'physics_verified',
    }
)

# Phase 9 best TSFC configuration
CASE_OPT_MIN_TSFC = BenchmarkCase(
    name='opt_min_tsfc',
    description='Phase 9 optimized for minimum TSFC',
    family=('constant', 'convergent', 1.0),
    mission={
        'altitude_m': 10000.0,
        'flight_mach': 0.8,
    },
    design_variables={
        'pr_compressor': 17.91,
        't3_target': 1665.1,
        'eta_c': 0.819,
        'eta_t': 0.895,
        'eta_comb': 0.952,
    },
    reference_outputs={
        'net_thrust_N': 15135.5,
        'TSFC_kg_per_N_s': 3.86e-5,
    },
    tolerances={
        'net_thrust_N': 5e-3,
        'TSFC_kg_per_N_s': 5e-3,
    },
    metadata={
        'source': 'Phase 9 optimization',
        'validation_status': 'physics_verified',
    }
)

# Variable convergent nozzle - sea level static
CASE_VAR_CONV_SLS = BenchmarkCase(
    name='var_conv_sls',
    description='Variable specific heats, convergent nozzle, sea-level static',
    family=('variable', 'convergent', 1.0),
    mission={
        'altitude_m': 0.0,
        'flight_mach': 0.0,
    },
    design_variables={
        'pr_compressor': 13.5,
        't3_target': 1600.0,
        'eta_c': 0.85,
        'eta_t': 0.86,
        'eta_comb': 1.0,
    },
    tolerances={
        'net_thrust_N': 5e-3,
        'TSFC_kg_per_N_s': 5e-3,
    },
    metadata={
        'source': 'Phase 7 dataset',
        'validation_status': 'limited_data',
    }
)

# Constant properties, convergent-divergent nozzle
CASE_CONST_CD_CRUISE = BenchmarkCase(
    name='const_cd_cruise',
    description='Constant properties, C-D nozzle, cruise',
    family=('constant', 'convergent_divergent', 4.0),
    mission={
        'altitude_m': 10000.0,
        'flight_mach': 0.8,
    },
    design_variables={
        'pr_compressor': 13.5,
        't3_target': 1600.0,
        'eta_c': 0.85,
        'eta_t': 0.86,
        'eta_comb': 1.0,
    },
    tolerances={
        'net_thrust_N': 5e-3,
        'TSFC_kg_per_N_s': 5e-3,
    },
    metadata={
        'source': 'Phase 7 dataset',
        'validation_status': 'limited_data',
    }
)


# ============================================================
# Benchmark Registry
# ============================================================

BENCHMARK_CASES: list[BenchmarkCase] = [
    CASE_SLS_BASELINE,
    CASE_CRUISE_BASELINE,
    CASE_OPT_MAX_THRUST,
    CASE_OPT_MIN_TSFC,
    CASE_VAR_CONV_SLS,
    CASE_CONST_CD_CRUISE,
]


def get_benchmark_case(name: str) -> BenchmarkCase:
    """Retrieve a benchmark case by name.

    Parameters
    ----------
    name : str
        Name of the benchmark case.

    Returns
    -------
    BenchmarkCase
        The requested benchmark case.

    Raises
    ------
    ValueError
        If no benchmark case with the given name exists.
    """
    for case in BENCHMARK_CASES:
        if case.name == name:
            return case
    raise ValueError(f"Unknown benchmark case: {name}")


def run_verification_suite(
    cases: list[str] | None = None,
    output_dir: str | Path = "results/verification",
    n_verification: int = 30,
) -> dict[str, Any]:
    """Run a suite of verification benchmarks.

    Parameters
    ----------
    cases : list[str] | None
        Names of benchmark cases to run. If None, runs all cases.
    output_dir : str | Path
        Output directory for results.
    n_verification : int
        Number of physics verifications to run (from Pareto frontier).

    Returns
    -------
    dict
        Summary of verification results for each case.
    """
    from pathlib import Path
    from ..cycle import TurbojetCycle
    from ..config import CycleConfig
    from .pycycle_adapter import create_pycycle_adapter
    from .conservation_verification import ConservationVerifier
    from .component_verification import ComponentVerifier
    import json

    if cases is None:
        cases_to_run = [c.name for c in BENCHMARK_CASES]
    else:
        cases_to_run = cases

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    # Initialize verifiers
    conservation_verifier = ConservationVerifier()
    component_verifier = ComponentVerifier()
    pycycle_adapter = create_pycycle_adapter()

    results = {}

    for case_name in cases_to_run:
        case = get_benchmark_case(case_name)
        print(f"\n{'='*60}")
        print(f"Running benchmark: {case.name}")
        print(f"Description: {case.description}")
        print(f"Family: {case.family}")
        print(f"Mission: {case.mission}")

        case_results = {
            'case': case.name,
            'family': case.family,
            'mission': case.mission,
            'design_variables': case.design_variables,
        }

        # 1. Run PropulsionTwin simulation
        try:
            cycle_config = CycleConfig(
                flight_mach=case.mission['flight_mach'],
                altitude_m=case.mission['altitude_m'],
                pr_compressor=case.design_variables['pr_compressor'],
                t3_target=case.design_variables['t3_target'],
                eta_c=case.design_variables['eta_c'],
                eta_t=case.design_variables['eta_t'],
                eta_comb=case.design_variables['eta_comb'],
                epsilon=case.family[2],
            )
            cycle = TurbojetCycle(cycle_config)
            pt_result = cycle.run()
            case_results['propulsiontwin'] = {
                'success': True,
                'outputs': pt_result,
            }
        except Exception as e:
            case_results['propulsiontwin'] = {
                'success': False,
                'error': str(e),
            }

        # 2. Run pyCycle simulation
        pycycle_config = {
            'flight_Mach': case.mission['flight_mach'],
            'flight_alt_m': case.mission['altitude_m'],
            'pr_compressor': case.design_variables['pr_compressor'],
            'eta_c': case.design_variables['eta_c'],
            'eta_t': case.design_variables['eta_t'],
            'eta_comb': case.design_variables['eta_comb'],
            'mass_flow': 20.0,
            'FAR': 0.02,
        }
        try:
            pycycle_result = pycycle_adapter.evaluate(pycycle_config)
            case_results['pycycle'] = pycycle_result
        except Exception as e:
            case_results['pycycle'] = {
                'success': False,
                'error': str(e),
            }

        # 3. Conservation verification (if both succeeded)
        if case_results.get('propulsiontwin', {}).get('success'):
            pt_out = case_results['propulsiontwin']['outputs']
            # Extract cycle data for conservation checks
            cycle_data = {
                'mdot_air': pt_out.get('mdot_air', 20.0 * 0.453592),
                'mdot_fuel': pt_out.get('mdot_fuel', 0.0),
                'mdot_gas': pt_out.get('mdot_gas', 0.0),
                'T1': pt_out.get('T1', 288.15),
                'T2': pt_out.get('T2', 0.0),
                'T2s': pt_out.get('T2s', 0.0),
                'T3': pt_out.get('T3', 0.0),
                'T4': pt_out.get('T4', 0.0),
                'T4s': pt_out.get('T4s', 0.0),
                'W_air': pt_out.get('mdot_air', 20.0 * 0.453592),
                'W_gas': pt_out.get('mdot_gas', 0.0),
                'Cp_air': 1004.5,
                'Cp_gas': 1148.0,
                'Ve': pt_out.get('Ve', 0.0),
                'Pe': pt_out.get('Pe', 101325.0),
                'Pa': pt_out.get('Pa', 101325.0),
                'Ae': pt_out.get('Ae', 1.0),
                'V0': pt_out.get('V0', 0.0),
                'F_net': pt_out.get('net_thrust', 0.0),
            }
            conservation_results = conservation_verifier.check_all_from_cycle(cycle_data)
            case_results['conservation'] = conservation_results

        # 4. Component verification
        if case_results.get('propulsiontwin', {}).get('success'):
            pt_out = case_results['propulsiontwin']['outputs']
            # Call each component separately to avoid duplicate gamma parameter
            comp = component_verifier.verify_compressor(
                pr_compressor=case.design_variables['pr_compressor'],
                eta_c=case.design_variables['eta_c'],
                T1=pt_out.get('T1', 288.15),
                P1=pt_out.get('P1', 101325.0),
                gamma=1.4,
            )
            turb = component_verifier.verify_turbine(
                pr_turbine=pt_out.get('pr_turbine', 4.0),
                eta_t=case.design_variables['eta_t'],
                T3=pt_out.get('T3', 1600.0),
                P3=pt_out.get('P3', 101325.0),
                W_gas=pt_out.get('mdot_gas', 20.0 * 0.453592),
                gamma=1.33,
                Cp=1148.0,
            )
            comb = component_verifier.verify_combustor(
                T2=pt_out.get('T2', 0.0),
                T3_target=case.design_variables['t3_target'],
                P2=pt_out.get('P2', 101325.0),
                Cp_air=1004.5,
                Cp_gas=1148.0,
            )
            noz = component_verifier.verify_nozzle(
                nozzle_type='convergent',
                Pt=pt_out.get('Pt', 101325.0),
                Tt=pt_out.get('Tt', 0.0),
                Pa=pt_out.get('Pa', 101325.0),
            )
            comp_results = {'compressor': comp, 'turbine': turb, 'combustor': comb, 'nozzle': noz}
            case_results['component'] = comp_results

        # 5. Compare with reference outputs
        if case.reference_outputs and case_results.get('propulsiontwin', {}).get('success'):
            pt_out = case_results['propulsiontwin']['outputs']
            comparison = {}
            for key, ref_val in case.reference_outputs.items():
                actual_val = pt_out.get(key, 0.0)
                if ref_val != 0:
                    rel_diff = abs(actual_val - ref_val) / abs(ref_val)
                else:
                    rel_diff = float('inf') if actual_val != 0 else 0.0
                tol = case.tolerances.get(key, 1e-3)
                comparison[key] = {
                    'reference': ref_val,
                    'actual': actual_val,
                    'relative_diff': rel_diff,
                    'tolerance': tol,
                    'passed': rel_diff <= tol,
                }
            case_results['reference_comparison'] = comparison

        results[case.name] = case_results

    # Save summary
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    with open(output_path / 'verification_suite_summary.json', 'w') as f:
        json.dump(results, f, indent=2, default=str)

    return results