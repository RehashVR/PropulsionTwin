"""Simulation oracle interface for active learning."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import numpy as np

from propulsiontwin.cycle import TurbojetCycle
from propulsiontwin.ml.dataset import (
    SimRecord,
    DesignPoint,
    run_simulation,
    ValidityCategory,
)


class OracleStatus(Enum):
    """Status of an oracle evaluation."""
    SUCCESS = 'success'
    CONFIGURATION_ERROR = 'configuration_error'
    SOLVER_FAILURE = 'solver_failure'
    PHYSICAL_INAPPLICABILITY = 'physical_inapplicability'

@dataclass
class OracleConfig:
    """Configuration for the simulation oracle."""
    property_model: str = 'constant'
    nozzle_type: str = 'convergent'
    epsilon: float = 1.0
    flight_Mach: float = 0.0
    flight_alt_m: float = 0.0
    pr_compressor: float = 13.5
    t3_target: float = 1600.0
    eta_c: float = 0.85
    eta_t: float = 0.86
    eta_comb: float = 1.0


@dataclass
class OracleResult:
    """Result of an oracle evaluation."""
    status: OracleStatus
    outputs: dict[str, float] | None = None
    error_message: str | None = None
    solver_diagnostics: dict | None = None
    physical_applicability: str | None = None
    warnings: list[str] = field(default_factory=list)
    validity: str | None = None

class SimulationOracle:
    """Physics-based simulation oracle for active learning.

    Wraps the existing TurbojetCycle solver via run_simulation() to
    provide a consistent interface for active learning campaigns.
    """

    def __init__(self, config: OracleConfig | None = None):
        self.config = config or OracleConfig()
        self.evaluation_count = 0
        self._evaluation_history: list = []

    def evaluate(self, config: OracleConfig | None = None) -> OracleResult:
        """Execute a physics-based simulation."""
        cfg = config or self.config
        self.evaluation_count += 1

        features = {
            'altitude_m': cfg.flight_alt_m,
            'flight_mach': cfg.flight_Mach,
            'pr_compressor': cfg.pr_compressor,
            't3_target': cfg.t3_target,
            'eta_c': cfg.eta_c,
            'eta_t': cfg.eta_t,
            'eta_comb': cfg.eta_comb,
            'epsilon': cfg.epsilon,
        }
        family = (cfg.property_model, cfg.nozzle_type, cfg.epsilon)
        design_point = DesignPoint(features=features, family=family)

        try:
            record = run_simulation(design_point)
        except Exception as exc:
            result = OracleResult(
                status=OracleStatus.SOLVER_FAILURE,
                outputs=None,
                error_message=f'{type(exc).__name__}: {exc}',
                physical_applicability='unsupported',
                validity=ValidityCategory.FAILED,
            )
            self._evaluation_history.append(result)
            return result

        validity = record.validity
        if validity == ValidityCategory.SUPPORTED:
            physical_applicability = 'supported'
            oracle_status = OracleStatus.SUCCESS
        elif validity == ValidityCategory.IDEALIZED:
            physical_applicability = 'idealized'
            oracle_status = OracleStatus.PHYSICAL_INAPPLICABILITY
        else:
            physical_applicability = 'unsupported'
            oracle_status = OracleStatus.CONFIGURATION_ERROR

        outputs = {
            'net_thrust_N': record.outputs.get('net_thrust_N', 0.0),
            'TSFC_kg_per_N_s': record.outputs.get('TSFC_kg_per_N_s', 0.0),
            'specific_net_thrust_N_per_kgs': record.outputs.get('specific_net_thrust_N_per_kgs', 0.0),
            'fuel_air_ratio': record.outputs.get('fuel_air_ratio', 0.0),
            'nozzle_exit_velocity_ms': record.outputs.get('nozzle_exit_velocity_ms', 0.0),
            'compressor_work_W': record.outputs.get('compressor_work_W', 0.0),
            'turbine_work_W': record.outputs.get('turbine_work_W', 0.0),
            'nozzle_exit_pressure_Pa': record.outputs.get('nozzle_exit_pressure_Pa', 0.0),
            'nozzle_exit_temperature_K': record.outputs.get('nozzle_exit_temperature_K', 0.0),
            'thermal_efficiency': record.outputs.get('thermal_efficiency', 0.0),
            'propulsive_efficiency': record.outputs.get('propulsive_efficiency', 0.0),
            'overall_efficiency': record.outputs.get('overall_efficiency', 0.0),
        }

        result = OracleResult(
            status=oracle_status,
            outputs=outputs,
            physical_applicability=physical_applicability,
            validity=validity,
            warnings=list(record.warnings),
            solver_diagnostics=record.solver_diagnostics or {},
        )
        self._evaluation_history.append(result)
        return result

    def evaluate_config(self, config: OracleConfig) -> OracleResult:
        """Evaluate a single configuration (alias for evaluate)."""
        return self.evaluate(config)

    def reset_count(self) -> None:
        """Reset the evaluation counter."""
        self.evaluation_count = 0
        self._evaluation_history = []

    @property
    def evaluation_history(self) -> list:
        """Return the history of all evaluations."""
        return list(self._evaluation_history)

    def budget_remaining(self, max_calls: int) -> int:
        """Return remaining oracle budget."""
        return max(0, max_calls - self.evaluation_count)
