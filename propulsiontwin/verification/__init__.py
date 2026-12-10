"""Phase 10: Independent physics verification and validation framework.

Provides independent reference calculations and cross-validation against
external tools (pyCycle) for the PropulsionTwin turbojet simulation.
"""

from __future__ import annotations

from .benchmarks import BenchmarkCase, BENCHMARK_CASES, get_benchmark_case
from .property_verification import (
    PropertyVerifier,
    verify_gas_properties,
    verify_isentropic_relations,
    verify_nasa_polynomial,
)
from .component_verification import (
    ComponentVerifier,
    verify_compressor,
    verify_turbine,
    verify_combustor,
    verify_nozzle_convergent,
    verify_nozzle_cd,
)
from .conservation_verification import (
    ConservationVerifier,
    verify_mass_conservation,
    verify_energy_balance_compressor,
    verify_energy_balance_turbine,
    verify_combustor_energy_balance,
    verify_overall_energy_balance,
    verify_shaft_power_balance,
    verify_thrust_identity,
    verify_tsfc,
    verify_all_conservation_laws,
)
from .pycycle_adapter import PyCycleAdapter, SimplePyCycleAdapter, create_pycycle_adapter
from .benchmarks import run_verification_suite
from .report import VerificationReport, generate_verification_report

__all__ = [
    # Benchmarks
    'BenchmarkCase',
    'BENCHMARK_CASES',
    'get_benchmark_case',
    'run_verification_suite',
    # Property verification
    'PropertyVerifier',
    'verify_gas_properties',
    'verify_isentropic_relations',
    'verify_nasa_polynomial',
    # Component verification
    'ComponentVerifier',
    'verify_compressor',
    'verify_turbine',
    'verify_combustor',
    'verify_nozzle_convergent',
    'verify_nozzle_cd',
    # Conservation verification
    'ConservationVerifier',
    'verify_mass_conservation',
    'verify_energy_balance_compressor',
    'verify_energy_balance_turbine',
    'verify_combustor_energy_balance',
    'verify_overall_energy_balance',
    'verify_shaft_power_balance',
    'verify_thrust_identity',
    'verify_tsfc',
    'verify_all_conservation_laws',
    # pyCycle adapter
    'PyCycleAdapter',
    'SimplePyCycleAdapter',
    'create_pycycle_adapter',
    # Benchmark runner
    'run_verification_suite',
    # Report
    'VerificationReport',
    'generate_verification_report',
]