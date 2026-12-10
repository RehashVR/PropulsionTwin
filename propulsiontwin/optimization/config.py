"""Optimization configuration: design variables, mission conditions, bounds."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from enum import Enum


class VariableCategory(Enum):
    """Category of an optimization variable."""
    DESIGN = "design"           # Engine-cycle design variable
    MISSION = "mission"         # Mission operating condition (fixed)
    GEOMETRIC = "geometric"     # Fixed geometric/engine-sizing parameter
    FIXED = "fixed"             # Fixed by physical constraint (e.g., epsilon=1.0)


@dataclass
class DesignVariable:
    """Definition of an optimization variable.

    Attributes
    ----------
    name : str
        Variable name (must match FeatureSchema continuous feature name).
    category : VariableCategory
        Category of the variable.
    lower_bound : float
        Lower bound for optimization/search.
    upper_bound : float
        Upper bound for optimization/search.
    default : float
        Default/nominal value.
    description : str
        Human-readable description.
    units : str
        Physical units.
    """
    name: str
    category: VariableCategory
    lower_bound: float
    upper_bound: float
    default: float
    description: str
    units: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'category': self.category.value,
            'lower_bound': self.lower_bound,
            'upper_bound': self.upper_bound,
            'default': self.default,
            'description': self.description,
            'units': self.units,
        }


@dataclass
class MissionCondition:
    """Mission operating condition (fixed during optimization)."""
    altitude_m: float = 10000.0
    mach: float = 0.8
    description: str = "Cruise condition"

    def to_dict(self) -> dict[str, Any]:
        return {
            'altitude_m': self.altitude_m,
            'mach': self.mach,
            'description': self.description,
        }


# Default mission condition: 10,000 m altitude, Mach 0.8 cruise
DEFAULT_MISSION = MissionCondition(
    altitude_m=10000.0,
    mach=0.8,
    description="High subsonic cruise at 10 km altitude",
)


# Design variables for constant_convergent family
# Based on FeatureSchema continuous features and supported training bounds
DEFAULT_DESIGN_VARIABLES = [
    DesignVariable(
        name="pr_compressor",
        category=VariableCategory.DESIGN,
        lower_bound=8.0,
        upper_bound=18.0,
        default=13.5,
        description="Compressor pressure ratio",
        units="-",
    ),
    DesignVariable(
        name="t3_target",
        category=VariableCategory.DESIGN,
        lower_bound=1200.0,
        upper_bound=1800.0,
        default=1600.0,
        description="Turbine inlet temperature (combustor exit)",
        units="K",
    ),
    DesignVariable(
        name="eta_c",
        category=VariableCategory.DESIGN,
        lower_bound=0.80,
        upper_bound=0.90,
        default=0.85,
        description="Compressor isentropic efficiency",
        units="-",
    ),
    DesignVariable(
        name="eta_t",
        category=VariableCategory.DESIGN,
        lower_bound=0.82,
        upper_bound=0.90,
        default=0.86,
        description="Turbine isentropic efficiency",
        units="-",
    ),
    DesignVariable(
        name="eta_comb",
        category=VariableCategory.DESIGN,
        lower_bound=0.95,
        upper_bound=1.0,
        default=1.0,
        description="Combustor pressure recovery / efficiency",
        units="-",
    ),
]

# Fixed variables (not optimized, but required for feature vector)
FIXED_VARIABLES = [
    DesignVariable(
        name="altitude_m",
        category=VariableCategory.MISSION,
        lower_bound=10000.0,
        upper_bound=10000.0,
        default=10000.0,
        description="Flight altitude (fixed at cruise)",
        units="m",
    ),
    DesignVariable(
        name="flight_mach",
        category=VariableCategory.MISSION,
        lower_bound=0.8,
        upper_bound=0.8,
        default=0.8,
        description="Flight Mach number (fixed at cruise)",
        units="-",
    ),
    DesignVariable(
        name="epsilon",
        category=VariableCategory.FIXED,
        lower_bound=1.0,
        upper_bound=1.0,
        default=1.0,
        description="Nozzle expansion ratio (fixed for convergent nozzle)",
        units="-",
    ),
]


@dataclass
class OptimizationConfig:
    """Complete configuration for the optimization run.

    Attributes
    ----------
    family : tuple[str, str, float]
        Configuration family: (property_model, nozzle_type, epsilon).
        Must be ('constant', 'convergent', 1.0) for Phase 9.
    mission : MissionCondition
        Fixed mission operating condition.
    design_variables : list[DesignVariable]
        Engine-cycle design variables to optimize.
    fixed_variables : list[DesignVariable]
        Fixed mission/geometric parameters.
    n_trials : int
        Number of surrogate optimization trials.
    n_verification : int
        Maximum number of physics verifications (oracle budget).
    seed : int
        Random seed for reproducibility.
    output_dir : str
        Output directory for results.
    model_dir : str
        Directory containing Phase 8 model artifacts.
    enable_uncertainty : bool
        Whether to request predictive uncertainty from surrogates.
    ood_threshold_percentile : float
        Percentile of validation distances for OOD threshold (e.g., 95).
    """
    family: tuple[str, str, float] = ('constant', 'convergent', 1.0)
    mission: MissionCondition = field(default_factory=lambda: DEFAULT_MISSION)
    design_variables: list[DesignVariable] = field(default_factory=lambda: list(DEFAULT_DESIGN_VARIABLES))
    fixed_variables: list[DesignVariable] = field(default_factory=lambda: list(FIXED_VARIABLES))
    n_trials: int = 500
    n_verification: int = 30
    seed: int = 42
    output_dir: str = "results/optimization"
    model_dir: str = "results/surrogate_models"
    enable_uncertainty: bool = True
    ood_threshold_percentile: float = 95.0

    def __post_init__(self):
        # Validate family
        if self.family != ('constant', 'convergent', 1.0):
            raise ValueError(
                f"Phase 9 only supports constant_convergent family, got {self.family}"
            )

        # Ensure epsilon is fixed at 1.0
        for v in self.fixed_variables:
            if v.name == "epsilon" and v.default != 1.0:
                raise ValueError("epsilon must be 1.0 for convergent nozzle")

    def all_variables(self) -> list[DesignVariable]:
        """Return all variables (design + fixed) in FeatureSchema order."""
        return self.design_variables + self.fixed_variables

    def design_variable_names(self) -> list[str]:
        """Return names of design variables only."""
        return [v.name for v in self.design_variables]

    def to_dict(self) -> dict[str, Any]:
        return {
            'family': self.family,
            'mission': self.mission.to_dict(),
            'design_variables': [v.to_dict() for v in self.design_variables],
            'fixed_variables': [v.to_dict() for v in self.fixed_variables],
            'n_trials': self.n_trials,
            'n_verification': self.n_verification,
            'seed': self.seed,
            'output_dir': self.output_dir,
            'model_dir': self.model_dir,
            'enable_uncertainty': self.enable_uncertainty,
            'ood_threshold_percentile': self.ood_threshold_percentile,
        }