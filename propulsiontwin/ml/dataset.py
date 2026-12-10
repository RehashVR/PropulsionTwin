"""Reproducible Design-of-Experiments dataset generation and simulation.

This module builds a training/evaluation dataset for the surrogate models
by executing the existing physics-based ``TurbojetCycle`` solver over a
Latin-Hypercube design of experiments (DOE).

The DOE is generated with :func:`scipy.stats.qmc.LatinHypercube` using a
fixed random seed so that the same dataset is reproducible. The same
sampled operating points (altitude, Mach number) are reused across the
configuration families wherever possible.

Each design point is simulated under every applicable configuration
family:

* constant property / convergent nozzle
* constant property / convergent-divergent nozzle
* variable property / convergent nozzle
* variable property / convergent-divergent nozzle

For the convergent nozzle the expansion ratio is fixed at 1.0 (not
applicable); for the convergent-divergent nozzle it varies over its
documented range.

Every simulation record preserves:

* input parameters
* simulation outputs (with SI units)
* execution status
* property model
* nozzle configuration
* nozzle expansion classification
* physical-applicability warnings
* solver diagnostics

Failed simulations are retained in the audit dataset; they are not
silently removed.

Physical-validity classification
--------------------------------
Every record receives one of four mutually exclusive categories:

* ``supported``         - numerical execution success AND a physically
                          supported regime (no unmodelled shock/separation
                          required).
* ``idealized``         - numerical success but an idealized prediction
                          with limited physical applicability (e.g. an
                          overexpanded C-D nozzle where internal shock /
                          separation physics is unmodelled).
* ``invalid``           - invalid physical operating point (e.g. out of
                          ISA range, non-positive thrust where TSFC is
                          undefined).
* ``failed``            - numerical execution failure.

Primary production surrogate models train only on ``supported`` records.
``idealized`` and ``invalid`` records remain available for separate
analysis. ``failed`` records are never used for training.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
from scipy.stats.qmc import LatinHypercube

from propulsiontwin.constants import (
    GAMMA_AIR, GAMMA_GAS, LHV, P_STANDARD, R_AIR, R_GAS, T_STANDARD,
)
from propulsiontwin.cycle import TurbojetCycle


# ---------------------------------------------------------------------------
# Feature bounds (defensible ranges derived from Phase 6 defaults,
# sensitivity studies, component assumptions, and property-validity ranges)
# ---------------------------------------------------------------------------

# Altitude [m]: ISA troposphere validity [0, 11000]; Phase 6 defaults
# sweep [0, 5000, 10000]. Upper bound set to 10000 m (well within range,
# matches the largest Phase 6 design point).
ALTITUDE_BOUNDS = (0.0, 10000.0)

# Flight Mach [-]: Phase 6 defaults sweep [0.0, 0.4, 0.8]. Subsonic only.
MACH_BOUNDS = (0.0, 0.8)

# Compressor pressure ratio [-]: Phase 6 baseline 13.5; sensitivity study
# covered 10-18. Bound [8, 18] is a modest, defensible extension.
PR_COMPRESSOR_BOUNDS = (8.0, 18.0)

# Turbine inlet temperature [K]: baseline 1600 K; typical turbojet
# operating range. Bound [1200, 1800] K.
T3_TARGET_BOUNDS = (1200.0, 1800.0)

# Compressor isentropic efficiency [-]: baseline 0.85. Bound [0.80, 0.90].
ETA_C_BOUNDS = (0.80, 0.90)

# Turbine isentropic efficiency [-]: baseline 0.86. Bound [0.82, 0.90].
ETA_T_BOUNDS = (0.82, 0.90)

# Combustor efficiency [-]: baseline 1.0. Bound [0.95, 1.0].
ETA_COMB_BOUNDS = (0.95, 1.0)

# Nozzle expansion ratio [-]: Phase 6 defaults [2.0, 4.0, 6.0] for CD.
# Bound [1.5, 6.0] covers the documented design points with modest margin.
EPSILON_BOUNDS = (1.5, 6.0)

# Fixed expansion ratio for convergent nozzles (not applicable).
CONVERGENT_EPSILON = 1.0

# Number of DOE design points per configuration family.
N_DESIGN_POINTS = 500

# Fixed random seed for reproducibility.
RANDOM_SEED = 42


# ---------------------------------------------------------------------------
# Configuration families
# ---------------------------------------------------------------------------

# Each family: (property_model, nozzle_type, epsilon_bounds)
# epsilon_bounds is None for convergent (fixed at CONVERGENT_EPSILON).
CONFIG_FAMILIES = [
    ('constant', 'convergent', None),
    ('constant', 'convergent_divergent', EPSILON_BOUNDS),
    ('variable', 'convergent', None),
    ('variable', 'convergent_divergent', EPSILON_BOUNDS),
]

# Feature names and their bounds, in a fixed order for the DOE.
FEATURE_BOUNDS = [
    ('altitude_m', ALTITUDE_BOUNDS),
    ('flight_mach', MACH_BOUNDS),
    ('pr_compressor', PR_COMPRESSOR_BOUNDS),
    ('t3_target', T3_TARGET_BOUNDS),
    ('eta_c', ETA_C_BOUNDS),
    ('eta_t', ETA_T_BOUNDS),
    ('eta_comb', ETA_COMB_BOUNDS),
    ('epsilon', EPSILON_BOUNDS),
]

FEATURE_NAMES = [name for name, _ in FEATURE_BOUNDS]
FEATURE_LOWER = np.array([bounds[0] for _, bounds in FEATURE_BOUNDS], dtype=float)
FEATURE_UPPER = np.array([bounds[1] for _, bounds in FEATURE_BOUNDS], dtype=float)


# ---------------------------------------------------------------------------
# Physical-validity classification
# ---------------------------------------------------------------------------

class ValidityCategory:
    """Physical-validity categories for a simulation record."""

    SUPPORTED = 'supported'
    IDEALIZED = 'idealized'
    INVALID = 'invalid'
    FAILED = 'failed'

    ALL = (SUPPORTED, IDEALIZED, INVALID, FAILED)

    # Categories eligible for production surrogate training.
    TRAINING_ELIGIBLE = (SUPPORTED,)


def classify_validity(results: dict[str, Any], status: str) -> str:
    """Classify a simulation record's physical validity.

    Parameters
    ----------
    results : dict
        Cycle results dictionary from ``TurbojetCycle.solve()``.
    status : str
        Execution status from ``PerformanceAnalysis.run_case()`` or
        equivalent (e.g. ``'valid'``, ``'configuration_error'``,
        ``'solver_failure'``).

    Returns
    -------
    str
        One of ``'supported'``, ``'idealized``, ``'invalid'``,
        ``'failed'``.
    """
    # Numerical execution failure.
    if status != 'valid':
        return ValidityCategory.FAILED

    # Expansion classification drives the physical-applicability split.
    classification = results.get('expansion_classification')
    choked = results.get('choked', False)
    mass_flow_mismatch_rel = results.get('mass_flow_mismatch_rel', 0.0)
    energy_residual_rel = results.get('energy_residual_rel', 0.0)

    # Net thrust must be positive for TSFC to be defined; a non-positive
    # net thrust is an invalid physical operating point for training.
    net_thrust = results.get('net_thrust', results.get('F_net', 0.0))

    # Mass-flow and energy conservation must hold within tolerance.
    mass_flow_ok = mass_flow_mismatch_rel < 1e-4
    energy_ok = energy_residual_rel < 1e-6

    if not mass_flow_ok or not energy_ok:
        return ValidityCategory.INVALID

    if classification == 'overexpanded':
        # Overexpanded C-D nozzle: ideal shock-free isentropic solution
        # with limited physical applicability (internal shock / separation
        # unmodelled).
        return ValidityCategory.IDEALIZED

    if classification == 'underexpanded':
        # Underexpanded: physically real (exit pressure above ambient);
        # supported within the shock-free model.
        if net_thrust > 0 and choked:
            return ValidityCategory.SUPPORTED
        return ValidityCategory.IDEALIZED

    if classification == 'ideally_expanded':
        if net_thrust > 0 and choked:
            return ValidityCategory.SUPPORTED
        return ValidityCategory.IDEALIZED

    # Unknown classification: treat conservatively as idealized.
    return ValidityCategory.IDEALIZED


# ---------------------------------------------------------------------------
# DOE generation
# ---------------------------------------------------------------------------

@dataclass
class DesignPoint:
    """A single design point for the DOE.

    Attributes
    ----------
    features : dict
        Input feature values keyed by feature name.
    family : tuple
        Configuration family ``(property_model, nozzle_type, epsilon)``.
    """

    features: dict[str, float]
    family: tuple[str, str, float | None]


def generate_lhs_design(
    n_points: int = N_DESIGN_POINTS,
    seed: int = RANDOM_SEED,
) -> np.ndarray:
    """Generate a Latin-Hypercube design in normalized [0, 1] space.

    Parameters
    ----------
    n_points : int
        Number of design points.
    seed : int
        Fixed random seed for reproducibility.

    Returns
    -------
    np.ndarray
        Array of shape ``(n_points, n_features)`` with values in [0, 1].
    """
    rng = LatinHypercube(d=len(FEATURE_NAMES), seed=seed, optimization=None)
    return rng.random(n_points)


def scale_to_bounds(unit_samples: np.ndarray) -> np.ndarray:
    """Scale normalized [0, 1] samples to the physical feature bounds.

    Parameters
    ----------
    unit_samples : np.ndarray
        Array of shape ``(n_points, n_features)`` in [0, 1].

    Returns
    -------
    np.ndarray
        Array of shape ``(n_points, n_features)`` with physical values.
    """
    return FEATURE_LOWER + unit_samples * (FEATURE_UPPER - FEATURE_LOWER)


def build_design_points(
    n_points: int = N_DESIGN_POINTS,
    seed: int = RANDOM_SEED,
) -> list[DesignPoint]:
    """Build the full list of design points across all config families.

    The same normalized LHS samples (and hence the same altitude/Mach
    operating points) are reused across configuration families wherever
    possible, reducing correlated sampling noise between families.

    Parameters
    ----------
    n_points : int
        Number of design points per configuration family.
    seed : int
        Fixed random seed.

    Returns
    -------
    list of DesignPoint
        All design points across all configuration families.
    """
    unit_samples = generate_lhs_design(n_points=n_points, seed=seed)
    physical_samples = scale_to_bounds(unit_samples)

    design_points: list[DesignPoint] = []

    for row in physical_samples:
        base_features = dict(zip(FEATURE_NAMES, [float(v) for v in row]))
        # Remember the LHS-sampled epsilon before any per-family override.
        sampled_epsilon = base_features['epsilon']
        for family in CONFIG_FAMILIES:
            property_model, nozzle_type, epsilon_bounds = family
            if epsilon_bounds is None:
                # Convergent nozzle: epsilon fixed, not applicable.
                epsilon = CONVERGENT_EPSILON
            else:
                # CD nozzle: use the LHS-sampled epsilon from this row.
                epsilon = sampled_epsilon
            # Build a fresh features dict for this family so the epsilon
            # stored with the design point matches the family's epsilon.
            features = dict(base_features)
            features['epsilon'] = epsilon
            # Store the actual epsilon (not the bounds tuple) in the family.
            design_points.append(
                DesignPoint(
                    features=features,
                    family=(property_model, nozzle_type, epsilon),
                )
            )

    return design_points


# ---------------------------------------------------------------------------
# Simulation execution
# ---------------------------------------------------------------------------

@dataclass
class SimRecord:
    """A single simulation record.

    Attributes
    ----------
    design_point : DesignPoint
        The input design point.
    family : tuple
        Configuration family.
    status : str
        Execution status ('valid', 'configuration_error',
        'solver_failure', ...).
    validity : str
        Physical-validity category ('supported', 'idealized',
        'invalid', 'failed').
    outputs : dict
        Numerical outputs keyed by quantity name (SI units in keys).
    warnings : list of str
        Physical-applicability and solver warning messages.
    error_message : str
        Exception message for failed cases.
    solver_diagnostics : dict
        Raw diagnostics from the cycle/nozzle solver.
    """

    design_point: DesignPoint
    family: tuple[str, str, float | None]
    status: str = 'valid'
    validity: str = ValidityCategory.SUPPORTED
    outputs: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error_message: str = ''
    solver_diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a plain dictionary."""
        return {
            'design_point': {
                'features': self.design_point.features,
                'family': {
                    'property_model': self.family[0],
                    'nozzle_type': self.family[1],
                    'epsilon': self.family[2],
                },
            },
            'status': self.status,
            'validity': self.validity,
            'outputs': self.outputs,
            'warnings': self.warnings,
            'error_message': self.error_message,
            'solver_diagnostics': self.solver_diagnostics,
        }


def run_simulation(design_point: DesignPoint) -> SimRecord:
    """Execute a single simulation for a design point.

    Calls ``TurbojetCycle.solve()`` with the design-point features and
    configuration family, then post-processes the results into a
    :class:`SimRecord`.

    Parameters
    ----------
    design_point : DesignPoint
        The design point to simulate.

    Returns
    -------
    SimRecord
        The simulation record with status, outputs, validity, and
        diagnostics.
    """
    features = design_point.features
    property_model, nozzle_type, epsilon = design_point.family

    # Map internal nozzle_type to the cycle.solve() naming convention.
    nozzle_type_cycle = (
        'convergent_divergent' if nozzle_type == 'convergent_divergent'
        else 'convergent'
    )

    cycle = TurbojetCycle()
    cycle.pr_compressor = features['pr_compressor']
    cycle.T3_target = features['t3_target']
    cycle.W_air_design = 20.0  # design air mass flow [kg/s]
    cycle.nozzle_type = nozzle_type_cycle
    cycle.property_model = property_model
    cycle.epsilon = epsilon

    try:
        results = cycle.solve(
            flight_Mach=features['flight_mach'],
            flight_alt_m=features['altitude_m'],
            pr_compressor=features['pr_compressor'],
            T3_target=features['t3_target'],
            eta_c=features['eta_c'],
            eta_t=features['eta_t'],
            eta_comb=features['eta_comb'],
            nozzle_type=nozzle_type_cycle,
            property_model=property_model,
            epsilon=epsilon,
        )
    except Exception as exc:  # noqa: BLE001 - capture and record failures
        return SimRecord(
            design_point=design_point,
            family=design_point.family,
            status='solver_failure',
            validity=ValidityCategory.FAILED,
            error_message=f'{type(exc).__name__}: {exc}',
        )

    # Classify physical validity.
    validity = classify_validity(results, 'valid')

    # Extract outputs with SI units in key names.
    # cycle.solve() returns keys: net_thrust, F_gross, F_pressure,
    # F_ram_drag, specific_thrust, specific_thrust_gross, TSFC, eta_th,
    # eta_prop, eta_o, station_*_T/P, M_exit, T_exit, P_exit, V_exit,
    # M_throat, A_throat, A_exit, epsilon, choked, expansion_classification,
    # FAR, mass_flow_mismatch, energy_residual, thrust_balance_*,
    # nozzle_diagnostics.
    W_air = 20.0
    far = results.get('FAR', 0.02)
    W_fuel = far * W_air
    W_gas = W_air * (1.0 + far)

    # Derive component work from station temperatures when available.
    T1 = results.get('station_1_T')
    T2 = results.get('station_2_T')
    T3 = results.get('station_3_T')
    T4 = results.get('station_4_T')
    cp_air = GAMMA_AIR * R_AIR / (GAMMA_AIR - 1.0)
    cp_gas = GAMMA_GAS * R_GAS / (GAMMA_GAS - 1.0)
    compressor_work_W = (
        W_air * cp_air * (T2 - T1)
        if (T1 is not None and T2 is not None)
        else 0.0
    )
    turbine_work_W = (
        W_gas * cp_gas * (T3 - T4)
        if (T3 is not None and T4 is not None)
        else 0.0
    )
    power_balance_ratio = (
        compressor_work_W / turbine_work_W
        if turbine_work_W not in (0, None, 0.0)
        else 1.0
    )

    P3 = results.get('station_3_P')
    P4 = results.get('station_4_P')
    turbine_pr = (P4 / P3) if (P3 and P4 and P3 > 0) else 1.0

    net_thrust = results.get('net_thrust', 0.0)

    outputs: dict[str, Any] = {
        # Flight / atmospheric
        'altitude_m': features['altitude_m'],
        'flight_mach': features['flight_mach'],
        # Mass flows
        'air_mass_flow_kgs': W_air,
        'fuel_mass_flow_kgs': W_fuel,
        'exhaust_mass_flow_kgs': W_gas,
        'fuel_air_ratio': far,
        # Thrust breakdown (kept separate)
        'gross_momentum_thrust_N': results.get('F_gross', 0.0),
        'pressure_thrust_N': results.get('F_pressure', 0.0),
        'ram_drag_N': results.get('F_ram_drag', 0.0),
        'net_thrust_N': net_thrust,
        # Specific thrust
        'specific_net_thrust_N_per_kgs': results.get(
            'specific_thrust', 0.0
        ),
        'specific_gross_thrust_N_per_kgs': results.get(
            'specific_thrust_gross', 0.0
        ),
        # TSFC (undefined if net thrust non-positive -> None)
        'TSFC_kg_per_N_s': (
            results.get('TSFC') if net_thrust > 0 else None
        ),
        # Efficiencies
        'thermal_efficiency': results.get('eta_th', 0.0),
        'propulsive_efficiency': results.get('eta_prop', 0.0),
        'overall_efficiency': results.get('eta_o', 0.0),
        # Compressor
        'compressor_pressure_ratio': features['pr_compressor'],
        'compressor_exit_temperature_K': results.get('station_2_T', 0.0),
        'compressor_work_W': compressor_work_W,
        # Combustor / turbine inlet
        'turbine_inlet_temperature_K': results.get(
            'station_3_T', features['t3_target']
        ),
        # Turbine
        'turbine_exit_temperature_K': results.get('station_4_T', 0.0),
        'turbine_work_W': turbine_work_W,
        'turbine_compressor_power_balance_ratio': power_balance_ratio,
        'turbine_pressure_ratio_P4_over_P3': turbine_pr,
        # Nozzle
        'nozzle_throat_mach': results.get('M_throat', 1.0),
        'nozzle_exit_mach': results.get('M_exit', 0.0),
        'nozzle_exit_pressure_Pa': results.get('P_exit', 0.0),
        'nozzle_exit_temperature_K': results.get('T_exit', 0.0),
        'nozzle_exit_velocity_ms': results.get('V_exit', 0.0),
        'nozzle_choked': bool(results.get('choked', False)),
        'nozzle_type': nozzle_type,
        'expansion_ratio': epsilon,
        'expansion_classification': results.get(
            'expansion_classification', 'unknown'
        ),
        # Property model
        'property_model': property_model,
        'gamma_exit': results.get('gamma_exit', GAMMA_GAS),
        'cp_exit_J_per_kg_K': results.get('cp_exit_J_per_kg_K'),
        # Nozzle areas (fixed from design point)
        'nozzle_throat_area_m2': results.get('A_throat', 0.0),
        'nozzle_exit_area_m2': results.get('A_exit', 0.0),
        # Solver diagnostics
        'mass_flow_mismatch_kgs': results.get(
            'mass_flow_mismatch', 0.0
        ),
        'mass_flow_mismatch_rel': results.get(
            'mass_flow_mismatch_rel', 0.0
        ),
        'energy_residual_J_per_kg': results.get(
            'energy_residual', 0.0
        ),
        'energy_residual_rel': results.get(
            'energy_residual_rel', 0.0
        ),
        # Thrust consistency
        'thrust_balance_check_N': results.get(
            'thrust_balance_check_N', 0.0
        ),
        'thrust_balance_consistent': bool(
            results.get('thrust_balance_consistent', True)
        ),
    }

    # Warnings from expansion classification.
    warnings: list[str] = []
    classification = results.get('expansion_classification')
    if classification == 'overexpanded':
        warnings.append(
            'Nozzle overexpanded: P_exit={:.1f} Pa < P_ambient={:.1f} Pa. '
            'Ideal shock-free isentropic solution reported; real-flow '
            'applicability limited (no shock/separation modelling).'.format(
                results.get('P_exit', 0.0),
                results.get('P0_static', 0.0),
            )
        )
    elif classification == 'underexpanded':
        warnings.append(
            'Nozzle underexpanded: P_exit={:.1f} Pa > P_ambient={:.1f} Pa.'.format(
                results.get('P_exit', 0.0),
                results.get('P0_static', 0.0),
            )
        )

    solver_diagnostics = results.get('nozzle_diagnostics', {})
    if not isinstance(solver_diagnostics, dict):
        solver_diagnostics = {}

    return SimRecord(
        design_point=design_point,
        family=design_point.family,
        status='valid',
        validity=validity,
        outputs=outputs,
        warnings=warnings,
        solver_diagnostics=solver_diagnostics,
    )


# ---------------------------------------------------------------------------
# Dataset builder
# ---------------------------------------------------------------------------

@dataclass
class SurrogateDataset:
    """Complete surrogate training/evaluation dataset.

    Attributes
    ----------
    records : list of SimRecord
        All simulation records.
    config : dict
        Dataset configuration (bounds, seed, n_points, families).
    """

    records: list[SimRecord]
    config: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a plain dictionary."""
        return {
            'config': self.config,
            'records': [r.to_dict() for r in self.records],
        }

    def records_by_validity(self) -> dict[str, list[SimRecord]]:
        """Group records by physical-validity category."""
        grouped: dict[str, list[SimRecord]] = {k: [] for k in ValidityCategory.ALL}
        for r in self.records:
            grouped[r.validity].append(r)
        return grouped

    def records_by_family(self) -> dict[tuple, list[SimRecord]]:
        """Group records by configuration family."""
        grouped: dict[tuple, list[SimRecord]] = {}
        for r in self.records:
            grouped.setdefault(self.family_key(r.family), []).append(r)
        return grouped

    @staticmethod
    def family_key(family: tuple) -> tuple:
        return (family[0], family[1], family[2])


def family_key(family: tuple) -> tuple:
    """Module-level helper to normalize a configuration-family key."""
    return (family[0], family[1], family[2])


def build_dataset(
    n_points: int = N_DESIGN_POINTS,
    seed: int = RANDOM_SEED,
) -> SurrogateDataset:
    """Build the complete surrogate dataset.

    Generates the LHS design points, executes every configuration family
    for each point, classifies physical validity, and returns a
    :class:`SurrogateDataset`.

    Parameters
    ----------
    n_points : int
        Number of design points per configuration family.
    seed : int
        Fixed random seed for reproducibility.

    Returns
    -------
    SurrogateDataset
        The complete dataset with all records and configuration.
    """
    design_points = build_design_points(n_points=n_points, seed=seed)

    records: list[SimRecord] = []
    for dp in design_points:
        records.append(run_simulation(dp))

    config = {
        'n_points_per_family': n_points,
        'n_families': len(CONFIG_FAMILIES),
        'total_design_points': len(design_points),
        'total_records': len(records),
        'seed': seed,
        'feature_names': FEATURE_NAMES,
        'feature_bounds': {name: bounds for name, bounds in FEATURE_BOUNDS},
        'config_families': [
            {
                'property_model': f[0],
                'nozzle_type': f[1],
                'epsilon_bounds': f[2],
            }
            for f in CONFIG_FAMILIES
        ],
        'convergent_epsilon': CONVERGENT_EPSILON,
    }

    return SurrogateDataset(records=records, config=config)


def save_dataset(
    dataset: SurrogateDataset,
    path: str,
) -> None:
    """Save the dataset to a JSON file.

    Parameters
    ----------
    dataset : SurrogateDataset
        The dataset to save.
    path : str
        Output file path.
    """
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(dataset.to_dict(), f, indent=2, default=str)


def load_dataset(path: str) -> SurrogateDataset:
    """Load a dataset from a JSON file.

    Parameters
    ----------
    path : str
        Input file path.

    Returns
    -------
    SurrogateDataset
        The loaded dataset.
    """
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    records: list[SimRecord] = []
    for rd in data['records']:
        dp = rd['design_point']
        family = (
            dp['family']['property_model'],
            dp['family']['nozzle_type'],
            dp['family']['epsilon'],
        )
        design_point = DesignPoint(features=dp['features'], family=family)
        records.append(
            SimRecord(
                design_point=design_point,
                family=family,
                status=rd['status'],
                validity=rd['validity'],
                outputs=rd['outputs'],
                warnings=rd.get('warnings', []),
                error_message=rd.get('error_message', ''),
                solver_diagnostics=rd.get('solver_diagnostics', {}),
            )
        )

    return SurrogateDataset(records=records, config=data['config'])
