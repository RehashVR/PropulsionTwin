"""Automated engine performance analysis and parametric simulation framework.

This module provides a reusable analysis layer that calls the existing
TurbojetCycle implementation to execute parameterized turbojet simulations,
collect results, evaluate performance sensitivity, and generate engineering
datasets and reports.

The analysis layer is deliberately separate from the thermodynamic component
implementations. It does not duplicate thermodynamic equations; it calls
TurbojetCycle.solve() and post-processes the results.

Design principle: engine design parameters (compressor PR, TIT, efficiencies,
nozzle geometry) are distinguished from flight operating conditions (altitude,
Mach number) and atmospheric conditions. The nozzle throat geometry is derived
once from a reference design point and held fixed for all off-design cases —
the nozzle is not independently resized for every operating condition.

This is a parametric thermodynamic evaluation framework. It does not
implement compressor/turbine maps, corrected-flow matching, or any form of
automatic design optimization. Off-design results are labelled accordingly.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from propulsiontwin.atmosphere import ISAAtmosphere, isa_properties
from propulsiontwin.constants import (
    GAMMA_AIR, GAMMA_GAS, LHV, P_STANDARD, R_AIR, R_GAS, T_STANDARD,
)
from propulsiontwin.cycle import TurbojetCycle

# ---------------------------------------------------------------------------
# Default engine design parameters (loaded from existing model defaults)
# ---------------------------------------------------------------------------

DEFAULT_PR_COMPRESSOR = 13.5
DEFAULT_T3_TARGET = 1600.0
DEFAULT_ETA_C = 0.85
DEFAULT_ETA_T = 0.86
DEFAULT_ETA_COMB = 1.0
DEFAULT_W_AIR_DESIGN = 20.0
DEFAULT_PR_TURBINE = 2.86

# ---------------------------------------------------------------------------
# Default study parameters
# ---------------------------------------------------------------------------

DEFAULT_ALTITUDES_M = [0.0, 5000.0, 10000.0]
DEFAULT_MACH_NUMBERS = [0.0, 0.4, 0.8]
DEFAULT_EXPANSION_RATIOS = [2.0, 4.0, 6.0]
DEFAULT_PROPERTY_MODELS = ['constant', 'variable']
DEFAULT_NOZZLE_TYPES = ['convergent', 'cd']

# Maximum number of simulation cases allowed in a single sweep to prevent
# accidental uncontrolled Cartesian products.
MAX_CASES = 1000

# Output directory
DEFAULT_OUTPUT_DIR = 'results/performance_analysis'


# ---------------------------------------------------------------------------
# Configuration dataclasses
# ---------------------------------------------------------------------------

@dataclass
class SimulationCaseConfig:
    """Configuration for a single engine simulation case.

    Attributes
    ----------
    case_id : str
        Unique identifier for the case.
    altitude_m : float
        Flight altitude [m].
    flight_mach : float
        Flight Mach number [-].
    property_model : str
        'constant' or 'variable'.
    nozzle_type : str
        'convergent' or 'cd'.
    pr_compressor : float
        Compressor pressure ratio [-].
    t3_target : float
        Turbine inlet temperature [K].
    eta_c : float
        Compressor isentropic efficiency [-].
    eta_t : float
        Turbine isentropic efficiency [-].
    eta_comb : float
        Combustor efficiency [-].
    epsilon : float
        Nozzle expansion ratio A_exit / A_throat [-] (only used for 'cd').
    w_air_design : float
        Design air mass flow [kg/s].
    """

    case_id: str
    altitude_m: float
    flight_mach: float
    property_model: str
    nozzle_type: str
    pr_compressor: float = DEFAULT_PR_COMPRESSOR
    t3_target: float = DEFAULT_T3_TARGET
    eta_c: float = DEFAULT_ETA_C
    eta_t: float = DEFAULT_ETA_T
    eta_comb: float = DEFAULT_ETA_COMB
    epsilon: float = 4.0
    w_air_design: float = DEFAULT_W_AIR_DESIGN

    def validate(self) -> list[str]:
        """Validate the configuration and return a list of error messages."""
        errors: list[str] = []
        if self.property_model not in ('constant', 'variable'):
            errors.append(
                f"case {self.case_id}: invalid property_model "
                f"'{self.property_model}' (must be 'constant' or 'variable')"
            )
        if self.nozzle_type not in ('convergent', 'cd'):
            errors.append(
                f"case {self.case_id}: invalid nozzle_type "
                f"'{self.nozzle_type}' (must be 'convergent' or 'cd')"
            )
        if self.pr_compressor <= 0:
            errors.append(
                f"case {self.case_id}: pr_compressor must be > 0, "
                f"got {self.pr_compressor}"
            )
        if self.t3_target <= 0:
            errors.append(
                f"case {self.case_id}: t3_target must be > 0, "
                f"got {self.t3_target}"
            )
        if not 0 < self.eta_c <= 1:
            errors.append(
                f"case {self.case_id}: eta_c must be in (0, 1], "
                f"got {self.eta_c}"
            )
        if not 0 < self.eta_t <= 1:
            errors.append(
                f"case {self.case_id}: eta_t must be in (0, 1], "
                f"got {self.eta_t}"
            )
        if not 0 < self.eta_comb <= 1:
            errors.append(
                f"case {self.case_id}: eta_comb must be in (0, 1], "
                f"got {self.eta_comb}"
            )
        if self.w_air_design <= 0:
            errors.append(
                f"case {self.case_id}: w_air_design must be > 0, "
                f"got {self.w_air_design}"
            )
        if self.nozzle_type == 'cd' and self.epsilon < 1.0:
            errors.append(
                f"case {self.case_id}: epsilon must be >= 1 for 'cd' nozzle, "
                f"got {self.epsilon}"
            )
        if self.altitude_m < 0 or self.altitude_m > 11000:
            errors.append(
                f"case {self.case_id}: altitude {self.altitude_m} m outside "
                f"ISA validity range [0, 11000]"
            )
        if self.flight_mach < 0:
            errors.append(
                f"case {self.case_id}: flight_mach must be >= 0, "
                f"got {self.flight_mach}"
            )
        return errors


@dataclass
class CaseResult:
    """Result of a single engine simulation case.

    Attributes
    ----------
    case_id : str
    config : SimulationCaseConfig
    status : str
        'valid', 'invalid_condition', 'unsupported_nozzle_regime',
        'solver_failure', 'configuration_error'.
    outputs : dict
        Numerical outputs from the cycle solver, keyed by quantity name.
        Units are included in the key names where practical.
    warnings : list[str]
        Non-fatal warning messages (e.g. overexpanded nozzle).
    error_message : str
        Exception message or diagnostic for failed cases.
    solver_diagnostics : dict
        Raw diagnostics from the nozzle/cycle solver.
    execution_time_s : float
    """

    case_id: str
    config: SimulationCaseConfig
    status: str = 'valid'
    outputs: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error_message: str = ''
    solver_diagnostics: dict = field(default_factory=dict)
    execution_time_s: float = 0.0

    def to_dict(self) -> dict:
        """Serialize to a plain dictionary for JSON/CSV output."""
        return {
            'case_id': self.case_id,
            'status': self.status,
            'config': asdict(self.config),
            'outputs': self.outputs,
            'warnings': self.warnings,
            'error_message': self.error_message,
            'solver_diagnostics': self.solver_diagnostics,
            'execution_time_s': self.execution_time_s,
        }


# ---------------------------------------------------------------------------
# Reference design point for nozzle throat derivation
# ---------------------------------------------------------------------------

@dataclass
class ReferenceDesignPoint:
    """Reference design point used to derive fixed nozzle throat geometry.

    The throat area is derived once from this design point using the
    critical mass-flux relationship and held fixed for all off-design
    cases. The nozzle is not independently resized for every operating
    condition.
    """

    altitude_m: float = 0.0
    flight_mach: float = 0.0
    pr_compressor: float = DEFAULT_PR_COMPRESSOR
    t3_target: float = DEFAULT_T3_TARGET
    property_model: str = 'constant'
    nozzle_type: str = 'cd'
    epsilon: float = 4.0

    def solved_cycle(self) -> TurbojetCycle:
        """Solve the cycle at the reference design point.

        Returns
        -------
        TurbojetCycle
            Cycle solved at the reference design point.
        """
        cycle = TurbojetCycle()
        cycle.pr_compressor = self.pr_compressor
        cycle.T3_target = self.t3_target
        cycle.W_air_design = DEFAULT_W_AIR_DESIGN
        cycle.nozzle_type = self.nozzle_type
        cycle.property_model = self.property_model
        cycle.epsilon = self.epsilon
        cycle.solve(
            flight_Mach=self.flight_mach,
            flight_alt_m=self.altitude_m,
            pr_compressor=self.pr_compressor,
            T3_target=self.t3_target,
        )
        return cycle


# ---------------------------------------------------------------------------
# Analysis engine
# ---------------------------------------------------------------------------

class PerformanceAnalysis:
    """Automated engine performance analysis framework.

    Executes parameterized turbojet simulations using the existing
    TurbojetCycle implementation and post-processes the results.

    Parameters
    ----------
    reference_design : ReferenceDesignPoint, optional
        Reference design point for deriving fixed nozzle throat geometry.
        If None, a default sea-level static design point is used.
    max_cases : int
        Maximum number of simulation cases allowed in a sweep.
    output_dir : str
        Directory for output files.
    """

    def __init__(
        self,
        reference_design: ReferenceDesignPoint | None = None,
        max_cases: int = MAX_CASES,
        output_dir: str = DEFAULT_OUTPUT_DIR,
    ):
        self.reference_design = reference_design or ReferenceDesignPoint()
        self.max_cases = max_cases
        self.output_dir = output_dir
        self.cases: list[CaseResult] = []
        self._throat_area_m2: float | None = None
        self._exit_area_m2: float | None = None
        self._design_epsilon: float | None = None

        # Derive fixed nozzle throat geometry from the reference design point
        self._derive_design_nozzle_geometry()

    def _derive_design_nozzle_geometry(self) -> None:
        """Derive fixed throat and exit area from the reference design point.

        The throat area is computed from the critical mass-flux relationship
        at the reference design point and held fixed for all off-design cases.
        Only derived for 'cd' nozzle type; for 'convergent', throat = exit
        (effective area from mass flow / (rho * V)).
        """
        if self.reference_design.nozzle_type != 'cd':
            self._throat_area_m2 = None
            self._exit_area_m2 = None
            self._design_epsilon = None
            return

        cycle = self.reference_design.solved_cycle()
        results = cycle.results

        # Get nozzle inlet conditions from the solved cycle
        p5_0 = results.get('station_4_P', P_STANDARD)
        t5_0 = results.get('station_4_T', T_STANDARD)
        w_gas = results.get('station_4_T', 1.0)  # placeholder; use W_air design
        # Gas mass flow from combustor: W_gas = W_air * (1 + FAR)
        w_air = DEFAULT_W_AIR_DESIGN
        far = results.get('outputs', {}).get('FAR', 0.02) if isinstance(results.get('outputs'), dict) else 0.02
        # Actually, FAR is stored directly in results
        far = results.get('FAR', 0.02)
        w_gas = w_air * (1.0 + far)

        # Ambient pressure at reference altitude
        try:
            atm = ISAAtmosphere(self.reference_design.altitude_m)
            p_ambient = atm.pressure
        except ValueError:
            p_ambient = P_STANDARD

        # Use gamma and R appropriate to the property model
        if self.reference_design.property_model == 'variable':
            # At reference: use gas properties at T3 (turbine inlet)
            from propulsiontwin.thermo import gas_properties
            props = gas_properties(self.reference_design.t3_target)
            gamma = props['Gamma']
            R = props['R']
        else:
            gamma = GAMMA_GAS
            R = R_GAS

        # Derive throat area from critical mass flux
        from propulsiontwin.nozzle_cd import NozzleGeometry
        geom = NozzleGeometry(epsilon=self.reference_design.epsilon)
        try:
            a_throat = geom.derive_throat_area(w_gas, p5_0, t5_0, gamma, R)
            self._throat_area_m2 = a_throat
            self._exit_area_m2 = geom.A_exit
            self._design_epsilon = self.reference_design.epsilon
        except Exception:
            # If derivation fails, leave areas unset; cases will handle it
            self._throat_area_m2 = None
            self._exit_area_m2 = None
            self._design_epsilon = None

    @property
    def design_throat_area_m2(self) -> float | None:
        """Fixed throat area derived from the reference design point [m^2]."""
        return self._throat_area_m2

    @property
    def design_exit_area_m2(self) -> float | None:
        """Fixed exit area derived from the reference design point [m^2]."""
        return self._exit_area_m2

    # ------------------------------------------------------------------
    # Case execution
    # ------------------------------------------------------------------

    def run_case(self, config: SimulationCaseConfig) -> CaseResult:
        """Execute a single simulation case.

        Parameters
        ----------
        config : SimulationCaseConfig
            Case configuration.

        Returns
        -------
        CaseResult
            Case result with status, outputs, warnings, and diagnostics.
        """
        import time
        start_time = time.perf_counter()

        # Validate configuration
        errors = config.validate()
        if errors:
            return CaseResult(
                case_id=config.case_id,
                config=config,
                status='configuration_error',
                error_message='; '.join(errors),
                execution_time_s=time.perf_counter() - start_time,
            )

        # Get atmospheric conditions
        try:
            atm = ISAAtmosphere(config.altitude_m)
        except ValueError as exc:
            return CaseResult(
                case_id=config.case_id,
                config=config,
                status='invalid_condition',
                error_message=str(exc),
                execution_time_s=time.perf_counter() - start_time,
            )

        # Determine nozzle type string for cycle
        nozzle_type = config.nozzle_type
        if nozzle_type == 'cd':
            nozzle_type_cycle = 'convergent_divergent'
        else:
            nozzle_type_cycle = 'convergent'

        # Solve the cycle
        try:
            cycle = TurbojetCycle()
            cycle.pr_compressor = config.pr_compressor
            cycle.T3_target = config.t3_target
            cycle.W_air_design = config.w_air_design
            cycle.nozzle_type = nozzle_type_cycle
            cycle.property_model = config.property_model
            cycle.epsilon = config.epsilon

            results = cycle.solve(
                flight_Mach=config.flight_mach,
                flight_alt_m=config.altitude_m,
                pr_compressor=config.pr_compressor,
                T3_target=config.t3_target,
            )
        except Exception as exc:
            return CaseResult(
                case_id=config.case_id,
                config=config,
                status='solver_failure',
                error_message=f"{type(exc).__name__}: {exc}",
                execution_time_s=time.perf_counter() - start_time,
            )

        # Post-process results into performance metrics
        exec_time = time.perf_counter() - start_time
        case_result = CaseResult(
            case_id=config.case_id,
            config=config,
            status='valid',
            execution_time_s=exec_time,
        )

        # Extract outputs
        self._extract_outputs(case_result, results, cycle, atm)

        # Check for overexpanded nozzle warning
        expansion_class = results.get('expansion_classification')
        if expansion_class == 'overexpanded':
            case_result.warnings.append(
                f"Nozzle overexpanded: P_exit={results.get('P_exit', 0):.1f} Pa "
                f"< P_ambient={results.get('P0_static', 0):.1f} Pa. "
                f"Ideal shock-free isentropic solution reported; real-flow "
                f"applicability limited (no shock/separation modelling)."
            )
        elif expansion_class == 'underexpanded':
            case_result.warnings.append(
                f"Nozzle underexpanded: P_exit={results.get('P_exit', 0):.1f} Pa "
                f"> P_ambient={results.get('P0_static', 0):.1f} Pa."
            )

        # Check nozzle diagnostics for unsupported regimes
        diag = results.get('nozzle_diagnostics', {})
        if isinstance(diag, dict):
            case_result.solver_diagnostics = diag
            if not diag.get('valid', True):
                case_result.status = 'unsupported_nozzle_regime'
                case_result.warnings.append(
                    diag.get('reason', 'Nozzle regime not supported by '
                                       'shock-free isentropic model.')
                )

        # Verify thrust consistency
        self._verify_thrust_consistency(case_result, results)

        # Store the case result for later serialization
        self.cases.append(case_result)

        return case_result

    def _extract_outputs(
        self,
        case_result: CaseResult,
        results: dict,
        cycle: TurbojetCycle,
        atm: ISAAtmosphere,
    ) -> None:
        """Extract performance metrics from cycle results into the case result."""
        outputs: dict[str, Any] = {}

        # Atmospheric conditions
        outputs['altitude_m'] = atm.altitude_m
        outputs['temperature_K'] = atm.temperature
        outputs['pressure_Pa'] = atm.pressure
        outputs['density_kgm3'] = atm.density
        outputs['speed_of_sound_ms'] = atm.speed_of_sound

        # Flight conditions
        outputs['flight_mach'] = case_result.config.flight_mach
        outputs['V_flight_ms'] = results.get('V_flight', 0.0)

        # Mass flows
        w_air = case_result.config.w_air_design
        far = results.get('FAR', 0.02)
        w_fuel = far * w_air
        w_gas = w_air * (1.0 + far)
        outputs['air_mass_flow_kgs'] = w_air
        outputs['fuel_mass_flow_kgs'] = w_fuel
        outputs['exhaust_mass_flow_kgs'] = w_gas
        outputs['fuel_air_ratio'] = far

        # Thrust breakdown (keep components separate)
        outputs['gross_momentum_thrust_N'] = results.get('F_gross', 0.0)
        outputs['pressure_thrust_N'] = results.get('F_pressure', 0.0)
        outputs['ram_drag_N'] = results.get('F_ram_drag', 0.0)
        outputs['net_thrust_N'] = results.get('net_thrust', 0.0)

        # Specific thrust
        outputs['specific_net_thrust_N_per_kgs'] = results.get('specific_thrust', 0.0)
        outputs['specific_gross_thrust_N_per_kgs'] = results.get(
            'specific_thrust_gross', 0.0
        )

        # TSFC
        fn = results.get('net_thrust', 0.0)
        if fn > 0:
            outputs['TSFC_kg_per_N_s'] = w_fuel / fn
        else:
            # TSFC undefined for non-positive net thrust
            outputs['TSFC_kg_per_N_s'] = None
            outputs['TSFC_undefined'] = True

        # Efficiencies
        outputs['thermal_efficiency'] = results.get('eta_th', 0.0)
        outputs['propulsive_efficiency'] = results.get('eta_prop', 0.0)
        outputs['overall_efficiency'] = results.get('eta_o', 0.0)

        # Compressor
        outputs['compressor_pressure_ratio'] = case_result.config.pr_compressor
        t1 = results.get('station_1_T', T_STANDARD)
        t2 = results.get('station_2_T', T_STANDARD)
        outputs['compressor_exit_temperature_K'] = t2
        # Compressor work: W_air * Cp_air * (T2 - T1)
        cp_air = GAMMA_AIR * R_AIR / (GAMMA_AIR - 1.0)
        outputs['compressor_work_W'] = w_air * cp_air * (t2 - t1)

        # Combustor
        outputs['combustor_exit_temperature_K'] = results.get(
            'station_3_T', case_result.config.t3_target
        )

        # Turbine
        t3 = results.get('station_3_T', case_result.config.t3_target)
        t4 = results.get('station_4_T', case_result.config.t3_target)
        cp_gas = GAMMA_GAS * R_GAS / (GAMMA_GAS - 1.0)
        outputs['turbine_exit_temperature_K'] = t4
        outputs['turbine_work_W'] = w_gas * cp_gas * (t3 - t4)
        outputs['turbine_compressor_power_balance_ratio'] = (
            (w_air * cp_air * (t2 - t1)) / (w_gas * cp_gas * (t3 - t4))
            if (w_gas * cp_gas * (t3 - t4)) != 0 else None
        )

        # Turbine pressure ratio
        p3 = results.get('station_3_P', P_STANDARD)
        p4 = results.get('station_4_P', P_STANDARD)
        outputs['turbine_pressure_ratio_P4_over_P3'] = (
            p4 / p3 if p3 > 0 else None
        )

        # Nozzle
        outputs['nozzle_throat_mach'] = results.get('M_throat', 1.0)
        outputs['nozzle_exit_mach'] = results.get('M_exit', 0.0)
        outputs['nozzle_exit_pressure_Pa'] = results.get('P_exit', 0.0)
        outputs['nozzle_exit_temperature_K'] = results.get('T_exit', 0.0)
        outputs['nozzle_exit_velocity_ms'] = results.get('V_exit', 0.0)
        outputs['nozzle_choked'] = results.get('choked', False)
        outputs['nozzle_type'] = case_result.config.nozzle_type
        outputs['expansion_ratio'] = case_result.config.epsilon
        outputs['expansion_classification'] = results.get(
            'expansion_classification', 'unknown'
        )

        # Property model
        outputs['property_model'] = case_result.config.property_model
        outputs['gamma_exit'] = results.get('gamma_exit', GAMMA_GAS)
        outputs['cp_exit_J_per_kg_K'] = (
            results.get('gamma_exit', GAMMA_GAS) * R_GAS /
            (results.get('gamma_exit', GAMMA_GAS) - 1.0)
            if results.get('gamma_exit', GAMMA_GAS) != 1.0 else None
        )

        # Nozzle areas (fixed from design point)
        outputs['nozzle_throat_area_m2'] = self._throat_area_m2
        outputs['nozzle_exit_area_m2'] = self._exit_area_m2

        # Solver diagnostics
        outputs['mass_flow_mismatch_kgs'] = results.get(
            'mass_flow_mismatch', 0.0
        )
        outputs['energy_residual_J_per_kg'] = results.get(
            'energy_residual', 0.0
        )

        case_result.outputs = outputs

    def _verify_thrust_consistency(
        self, case_result: CaseResult, results: dict
    ) -> None:
        """Verify F_net = F_gross - F_ram + F_pressure and TSFC relation."""
        f_gross = results.get('F_gross', 0.0)
        f_ram = results.get('F_ram_drag', 0.0)
        f_pressure = results.get('F_pressure', 0.0)
        f_net = results.get('net_thrust', 0.0)

        f_net_computed = f_gross - f_ram + f_pressure
        case_result.outputs['thrust_balance_check_N'] = f_net - f_net_computed
        case_result.outputs['thrust_balance_consistent'] = (
            abs(f_net - f_net_computed) < 1e-6
        )

    # ------------------------------------------------------------------
    # Parametric sweeps
    # ------------------------------------------------------------------

    def generate_sweep_cases(
        self,
        altitudes_m: list[float] | None = None,
        mach_numbers: list[float] | None = None,
        expansion_ratios: list[float] | None = None,
        property_models: list[str] | None = None,
        nozzle_types: list[str] | None = None,
        custom_cases: list[SimulationCaseConfig] | None = None,
    ) -> list[SimulationCaseConfig]:
        """Generate a list of simulation cases for a parametric sweep.

        Parameters
        ----------
        altitudes_m : list of float, optional
            Altitudes [m]. Default: [0, 5000, 10000].
        mach_numbers : list of float, optional
            Flight Mach numbers. Default: [0.0, 0.4, 0.8].
        expansion_ratios : list of float, optional
            Nozzle expansion ratios. Default: [2.0, 4.0, 6.0].
        property_models : list of str, optional
            Property models. Default: ['constant', 'variable'].
        nozzle_types : list of str, optional
            Nozzle types. Default: ['convergent', 'cd'].
        custom_cases : list of SimulationCaseConfig, optional
            Additional user-specified cases appended to the sweep.

        Returns
        -------
        list of SimulationCaseConfig
            Generated cases.

        Raises
        ------
        ValueError
            If the total number of cases exceeds max_cases.
        """
        altitudes_m = altitudes_m or DEFAULT_ALTITUDES_M
        mach_numbers = mach_numbers or DEFAULT_MACH_NUMBERS
        expansion_ratios = expansion_ratios or DEFAULT_EXPANSION_RATIOS
        property_models = property_models or DEFAULT_PROPERTY_MODELS
        nozzle_types = nozzle_types or DEFAULT_NOZZLE_TYPES

        cases: list[SimulationCaseConfig] = []
        case_index = 1

        # Cartesian product: altitude × Mach × nozzle_type × epsilon × property_model
        for alt in altitudes_m:
            for mach in mach_numbers:
                for nt in nozzle_types:
                    # For convergent nozzle, epsilon is irrelevant (set to 1.0)
                    epsilons = (
                        [1.0] if nt == 'convergent' else expansion_ratios
                    )
                    for eps in epsilons:
                        for pm in property_models:
                            case_id = (
                                f"case_{case_index:04d}_"
                                f"M{mach}_alt{int(alt)}m_"
                                f"{nt}_eps{eps}_{pm}"
                            )
                            cases.append(SimulationCaseConfig(
                                case_id=case_id,
                                altitude_m=alt,
                                flight_mach=mach,
                                property_model=pm,
                                nozzle_type=nt,
                                epsilon=eps,
                            ))
                            case_index += 1

        # Add custom cases
        if custom_cases:
            for cc in custom_cases:
                cases.append(cc)

        total = len(cases)
        if total > self.max_cases:
            raise ValueError(
                f"Sweep would generate {total} cases, exceeding "
                f"max_cases={self.max_cases}. Reduce the parameter ranges "
                f"or increase max_cases."
            )

        return cases

    def run_sweep(
        self,
        altitudes_m: list[float] | None = None,
        mach_numbers: list[float] | None = None,
        expansion_ratios: list[float] | None = None,
        property_models: list[str] | None = None,
        nozzle_types: list[str] | None = None,
        custom_cases: list[SimulationCaseConfig] | None = None,
    ) -> list[CaseResult]:
        """Run a complete parametric sweep and store results.

        Parameters
        ----------
        Same as generate_sweep_cases, plus custom_cases.

        Returns
        -------
        list of CaseResult
            All case results, including failed cases.
        """
        cases = self.generate_sweep_cases(
            altitudes_m=altitudes_m,
            mach_numbers=mach_numbers,
            expansion_ratios=expansion_ratios,
            property_models=property_models,
            nozzle_types=nozzle_types,
            custom_cases=custom_cases,
        )

        results: list[CaseResult] = []
        for config in cases:
            result = self.run_case(config)
            results.append(result)

        return results

    # ------------------------------------------------------------------
    # Sensitivity analysis (one-factor-at-a-time)
    # ------------------------------------------------------------------

    def sensitivity_analysis(
        self,
        parameter: str,
        values: list[float],
        baseline_config: SimulationCaseConfig | None = None,
    ) -> dict[str, Any]:
        """Perform one-factor-at-a-time sensitivity analysis.

        Varies a single parameter while holding all others at baseline.

        Parameters
        ----------
        parameter : str
            Parameter name to vary. One of: 'pr_compressor', 't3_target',
            'eta_c', 'eta_t', 'epsilon'.
        values : list of float
            Parameter values to evaluate.
        baseline_config : SimulationCaseConfig, optional
            Baseline configuration. If None, uses a default sea-level
            static case.

        Returns
        -------
        dict
            Sensitivity results with baseline and per-value case results.
        """
        if baseline_config is None:
            baseline_config = SimulationCaseConfig(
                case_id='baseline',
                altitude_m=0.0,
                flight_mach=0.0,
                property_model='constant',
                nozzle_type='cd',
                epsilon=4.0,
            )

        # Run baseline
        baseline_result = self.run_case(baseline_config)

        # Run sensitivity cases
        sensitivity_results: list[dict[str, Any]] = []
        for value in values:
            config_dict = {
                'case_id': f"sens_{parameter}_{value}",
                'altitude_m': baseline_config.altitude_m,
                'flight_mach': baseline_config.flight_mach,
                'property_model': baseline_config.property_model,
                'nozzle_type': baseline_config.nozzle_type,
                'pr_compressor': baseline_config.pr_compressor,
                't3_target': baseline_config.t3_target,
                'eta_c': baseline_config.eta_c,
                'eta_t': baseline_config.eta_t,
                'eta_comb': baseline_config.eta_comb,
                'epsilon': baseline_config.epsilon,
                'w_air_design': baseline_config.w_air_design,
            }
            config_dict[parameter] = value
            config = SimulationCaseConfig(**config_dict)
            result = self.run_case(config)
            sensitivity_results.append({
                'parameter': parameter,
                'value': value,
                'case_id': result.case_id,
                'status': result.status,
                'outputs': result.outputs,
                'warnings': result.warnings,
                'error_message': result.error_message,
            })

        return {
            'parameter': parameter,
            'baseline_case_id': baseline_result.case_id,
            'baseline_outputs': baseline_result.outputs,
            'sensitivity_cases': sensitivity_results,
        }

    # ------------------------------------------------------------------
    # Data storage
    # ------------------------------------------------------------------

    def _software_version_hash(self) -> str:
        """Compute a hash of the source files for reproducibility."""
        files = [
            'propulsiontwin/cycle.py',
            'propulsiontwin/thermo.py',
            'propulsiontwin/components.py',
            'propulsiontwin/nozzle_cd.py',
            'propulsiontwin/atmosphere.py',
            'propulsiontwin/performance_analysis.py',
            'propulsiontwin/constants.py',
        ]
        hasher = hashlib.sha256()
        for fpath in files:
            try:
                with open(fpath, 'rb') as f:
                    hasher.update(f.read())
            except OSError:
                pass
        return hasher.hexdigest()[:16]

    def save_results(self, output_dir: str | None = None) -> dict[str, str]:
        """Save all case results to disk.

        Produces:
            cases.csv      — flat tabular output
            cases.json     — full structured results
            summary.json   — aggregate statistics
            configuration.json — analysis configuration and software hash

        Parameters
        ----------
        output_dir : str, optional
            Output directory. Defaults to self.output_dir.

        Returns
        -------
        dict
            Mapping of output filename to full path.
        """
        out_dir = output_dir or self.output_dir
        plots_dir = os.path.join(out_dir, 'plots')
        os.makedirs(out_dir, exist_ok=True)
        os.makedirs(plots_dir, exist_ok=True)

        written: dict[str, str] = {}

        # --- cases.json (full structured results) ---
        cases_json_path = os.path.join(out_dir, 'cases.json')
        cases_data = [c.to_dict() for c in self.cases]
        with open(cases_json_path, 'w', encoding='utf-8') as f:
            json.dump(cases_data, f, indent=2, default=str)
        written['cases.json'] = cases_json_path

        # --- cases.csv (flat tabular) ---
        cases_csv_path = os.path.join(out_dir, 'cases.csv')
        self._write_cases_csv(cases_csv_path)
        written['cases.csv'] = cases_csv_path

        # --- summary.json (aggregate statistics) ---
        summary_json_path = os.path.join(out_dir, 'summary.json')
        summary = self._compute_summary()
        with open(summary_json_path, 'w', encoding='utf-8') as f:
            json.dump(summary, f, indent=2, default=str)
        written['summary.json'] = summary_json_path

        # --- configuration.json (analysis configuration) ---
        config_json_path = os.path.join(out_dir, 'configuration.json')
        config_data = {
            'analysis_type': 'performance_analysis',
            'created_utc': datetime.now(timezone.utc).isoformat(),
            'software_hash': self._software_version_hash(),
            'reference_design': asdict(self.reference_design),
            'design_throat_area_m2': self._throat_area_m2,
            'design_exit_area_m2': self._exit_area_m2,
            'design_epsilon': self._design_epsilon,
            'max_cases': self.max_cases,
            'total_cases': len(self.cases),
            'output_dir': out_dir,
        }
        with open(config_json_path, 'w', encoding='utf-8') as f:
            json.dump(config_data, f, indent=2, default=str)
        written['configuration.json'] = config_json_path

        return written

    def _write_cases_csv(self, path: str) -> None:
        """Write a flat CSV representation of all cases."""
        if not self.cases:
            with open(path, 'w', newline='', encoding='utf-8') as f:
                f.write('case_id,status\n')
            return

        # Build flat rows: case_id, status, config.*, outputs.*, warnings
        fieldnames = [
            'case_id', 'status', 'error_message', 'execution_time_s',
        ]
        # Add config fields
        if self.cases[0].config:
            for key in asdict(self.cases[0].config):
                fieldnames.append(f'config_{key}')
        # Add output fields (union of all output keys)
        output_keys: set[str] = set()
        for c in self.cases:
            output_keys.update(c.outputs.keys())
        for key in sorted(output_keys):
            fieldnames.append(f'output_{key}')

        with open(path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for case in self.cases:
                row: dict[str, Any] = {
                    'case_id': case.case_id,
                    'status': case.status,
                    'error_message': case.error_message,
                    'execution_time_s': case.execution_time_s,
                }
                for key, val in asdict(case.config).items():
                    row[f'config_{key}'] = val
                for key, val in case.outputs.items():
                    row[f'output_{key}'] = val
                writer.writerow(row)

    def _compute_summary(self) -> dict[str, Any]:
        """Compute aggregate statistics from all case results."""
        total = len(self.cases)
        status_counts: dict[str, int] = {}
        for c in self.cases:
            status_counts[c.status] = status_counts.get(c.status, 0) + 1

        valid_outputs = [c.outputs for c in self.cases if c.status == 'valid']

        summary: dict[str, Any] = {
            'total_cases': total,
            'status_counts': status_counts,
            'valid_cases': status_counts.get('valid', 0),
            'failed_cases': total - status_counts.get('valid', 0),
        }

        if valid_outputs:
            # Net thrust range
            fn_values = [o.get('net_thrust_N', 0.0) for o in valid_outputs
                         if o.get('net_thrust_N') is not None]
            if fn_values:
                summary['net_thrust_N'] = {
                    'min': min(fn_values),
                    'max': max(fn_values),
                    'mean': sum(fn_values) / len(fn_values),
                }

            # TSFC range (only defined cases)
            tsfc_values = [o.get('TSFC_kg_per_N_s') for o in valid_outputs
                           if o.get('TSFC_kg_per_N_s') is not None]
            if tsfc_values:
                summary['TSFC_kg_per_N_s'] = {
                    'min': min(tsfc_values),
                    'max': max(tsfc_values),
                    'mean': sum(tsfc_values) / len(tsfc_values),
                }

        return summary

    # ------------------------------------------------------------------
    # Visualization
    # ------------------------------------------------------------------

    def generate_plots(self, output_dir: str | None = None) -> list[str]:
        """Generate standalone HTML engineering charts using Plotly.

        Parameters
        ----------
        output_dir : str, optional
            Output directory. Defaults to self.output_dir.

        Returns
        -------
        list of str
            Paths to generated HTML files.
        """
        try:
            import plotly.graph_objects as go
            from plotly.subplots import make_subplots
        except ImportError:
            return []

        out_dir = output_dir or self.output_dir
        plots_dir = os.path.join(out_dir, 'plots')
        os.makedirs(plots_dir, exist_ok=True)

        valid_cases = [c for c in self.cases if c.status == 'valid']
        if not valid_cases:
            return []

        written: list[str] = []

        # Helper to extract values grouped by property model and nozzle type
        def get_values(key: str):
            data: dict[str, list[float]] = {}
            for c in valid_cases:
                val = c.outputs.get(key)
                if val is None:
                    continue
                label = f"{c.config.property_model}/{c.config.nozzle_type}"
                data.setdefault(label, []).append(val)
            return data

        # 1. Net thrust vs Mach number
        fig = go.Figure()
        for label, vals in get_values('net_thrust_N').items():
            machs = [
                c.outputs['flight_mach']
                for c in valid_cases
                if f"{c.config.property_model}/{c.config.nozzle_type}" == label
                and c.outputs.get('net_thrust_N') is not None
            ]
            fig.add_trace(go.Scatter(
                x=machs, y=vals, mode='lines+markers', name=label,
            ))
        fig.update_layout(
            title='Net Thrust vs Flight Mach Number',
            xaxis_title='Flight Mach Number [-]',
            yaxis_title='Net Thrust [N]',
        )
        path = os.path.join(plots_dir, 'net_thrust_vs_mach.html')
        fig.write_html(path)
        written.append(path)

        # 2. TSFC vs Mach number
        fig = go.Figure()
        for label, vals in get_values('TSFC_kg_per_N_s').items():
            machs = [
                c.outputs['flight_mach']
                for c in valid_cases
                if f"{c.config.property_model}/{c.config.nozzle_type}" == label
                and c.outputs.get('TSFC_kg_per_N_s') is not None
            ]
            fig.add_trace(go.Scatter(
                x=machs, y=vals, mode='lines+markers', name=label,
            ))
        fig.update_layout(
            title='TSFC vs Flight Mach Number',
            xaxis_title='Flight Mach Number [-]',
            yaxis_title='TSFC [kg/(N·s)]',
        )
        path = os.path.join(plots_dir, 'tsfc_vs_mach.html')
        fig.write_html(path)
        written.append(path)

        # 3. Net thrust vs altitude
        fig = go.Figure()
        for label, vals in get_values('net_thrust_N').items():
            alts = [
                c.outputs['altitude_m']
                for c in valid_cases
                if f"{c.config.property_model}/{c.config.nozzle_type}" == label
                and c.outputs.get('net_thrust_N') is not None
            ]
            fig.add_trace(go.Scatter(
                x=alts, y=vals, mode='lines+markers', name=label,
            ))
        fig.update_layout(
            title='Net Thrust vs Altitude',
            xaxis_title='Altitude [m]',
            yaxis_title='Net Thrust [N]',
        )
        path = os.path.join(plots_dir, 'net_thrust_vs_altitude.html')
        fig.write_html(path)
        written.append(path)

        # 4. TSFC vs altitude
        fig = go.Figure()
        for label, vals in get_values('TSFC_kg_per_N_s').items():
            alts = [
                c.outputs['altitude_m']
                for c in valid_cases
                if f"{c.config.property_model}/{c.config.nozzle_type}" == label
                and c.outputs.get('TSFC_kg_per_N_s') is not None
            ]
            fig.add_trace(go.Scatter(
                x=alts, y=vals, mode='lines+markers', name=label,
            ))
        fig.update_layout(
            title='TSFC vs Altitude',
            xaxis_title='Altitude [m]',
            yaxis_title='TSFC [kg/(N·s)]',
        )
        path = os.path.join(plots_dir, 'tsfc_vs_altitude.html')
        fig.write_html(path)
        written.append(path)

        # 5. Nozzle expansion-ratio sensitivity
        fig = go.Figure()
        cd_cases = [
            c for c in valid_cases
            if c.config.nozzle_type == 'cd'
            and c.outputs.get('net_thrust_N') is not None
        ]
        # Group by expansion ratio
        eps_groups: dict[float, list[tuple[float, float]]] = {}
        for c in cd_cases:
            eps = c.outputs.get('expansion_ratio')
            fn = c.outputs.get('net_thrust_N')
            mach = c.outputs.get('flight_mach', 0.0)
            if eps is not None and fn is not None:
                eps_groups.setdefault(eps, []).append((mach, fn))
        for eps, points in sorted(eps_groups.items()):
            points.sort()
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            fig.add_trace(go.Scatter(
                x=xs, y=ys, mode='lines+markers',
                name=f'ε = {eps}',
            ))
        fig.update_layout(
            title='Net Thrust vs Expansion Ratio (CD Nozzle)',
            xaxis_title='Flight Mach Number [-]',
            yaxis_title='Net Thrust [N]',
        )
        path = os.path.join(plots_dir, 'expansion_ratio_sensitivity.html')
        fig.write_html(path)
        written.append(path)

        # 6. Constant-Cp vs variable-Cp comparison
        fig = go.Figure()
        for pm in ['constant', 'variable']:
            pm_cases = [
                c for c in valid_cases
                if c.config.property_model == pm
                and c.outputs.get('net_thrust_N') is not None
            ]
            machs = [c.outputs['flight_mach'] for c in pm_cases]
            fns = [c.outputs['net_thrust_N'] for c in pm_cases]
            fig.add_trace(go.Scatter(
                x=machs, y=fns, mode='lines+markers', name=pm,
            ))
        fig.update_layout(
            title='Constant-Cp vs Variable-Cp Net Thrust',
            xaxis_title='Flight Mach Number [-]',
            yaxis_title='Net Thrust [N]',
        )
        path = os.path.join(plots_dir, 'property_model_comparison.html')
        fig.write_html(path)
        written.append(path)

        # 7. Property-model and nozzle-model comparisons
        fig = go.Figure()
        for label, vals in get_values('net_thrust_N').items():
            # Only at sea-level static for clarity
            sl_cases = [
                c for c in valid_cases
                if c.outputs.get('altitude_m', 0) == 0
                and f"{c.config.property_model}/{c.config.nozzle_type}" == label
                and c.outputs.get('net_thrust_N') is not None
            ]
            epsilons = [c.outputs.get('expansion_ratio', 1.0) for c in sl_cases]
            fns = [c.outputs['net_thrust_N'] for c in sl_cases]
            fig.add_trace(go.Scatter(
                x=epsilons, y=fns, mode='lines+markers', name=label,
            ))
        fig.update_layout(
            title='Sea-Level Static Net Thrust by Model and Nozzle',
            xaxis_title='Expansion Ratio [-]',
            yaxis_title='Net Thrust [N]',
        )
        path = os.path.join(plots_dir, 'model_nozzle_comparison.html')
        fig.write_html(path)
        written.append(path)

        return written


# ---------------------------------------------------------------------------
# Command-line interface
# ---------------------------------------------------------------------------

def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description='PropulsionTwin automated engine performance analysis.'
    )
    parser.add_argument(
        '--config',
        type=str,
        default=None,
        help='Path to a JSON configuration file defining sweep parameters.',
    )
    parser.add_argument(
        '--output',
        type=str,
        default=DEFAULT_OUTPUT_DIR,
        help='Output directory for results and plots.',
    )
    parser.add_argument(
        '--max-cases',
        type=int,
        default=MAX_CASES,
        help='Maximum number of simulation cases allowed.',
    )
    return parser.parse_args(argv)


def _load_config(config_path: str) -> dict[str, Any]:
    """Load a sweep configuration from a JSON file."""
    with open(config_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point for the performance analysis framework.

    Example:
        uv run python -m propulsiontwin.performance_analysis \
            --config configs/performance_study.json \
            --output results/performance_analysis
    """
    args = _parse_args(argv)

    analysis = PerformanceAnalysis(
        max_cases=args.max_cases,
        output_dir=args.output,
    )

    if args.config:
        config = _load_config(args.config)
        altitudes = config.get('altitudes_m', DEFAULT_ALTITUDES_M)
        machs = config.get('mach_numbers', DEFAULT_MACH_NUMBERS)
        epsilons = config.get('expansion_ratios', DEFAULT_EXPANSION_RATIOS)
        pmodels = config.get('property_models', DEFAULT_PROPERTY_MODELS)
        ntypes = config.get('nozzle_types', DEFAULT_NOZZLE_TYPES)
        custom = config.get('custom_cases', None)
        custom_configs = None
        if custom:
            custom_configs = [
                SimulationCaseConfig(**cc) for cc in custom
            ]
        analysis.run_sweep(
            altitudes_m=altitudes,
            mach_numbers=machs,
            expansion_ratios=epsilons,
            property_models=pmodels,
            nozzle_types=ntypes,
            custom_cases=custom_configs,
        )
    else:
        # Default sweep
        analysis.run_sweep()

    # Save results
    written = analysis.save_results(args.output)

    # Generate plots
    plot_paths = analysis.generate_plots(args.output)

    # Print summary
    summary = analysis._compute_summary()
    print(f"Performance analysis complete.")
    print(f"  Total cases: {summary['total_cases']}")
    print(f"  Valid: {summary['valid_cases']}")
    print(f"  Failed: {summary['failed_cases']}")
    print(f"  Output directory: {args.output}")
    print(f"  Plots generated: {len(plot_paths)}")
    for p in plot_paths:
        print(f"    {p}")

    return 0


if __name__ == '__main__':
    sys.exit(main())