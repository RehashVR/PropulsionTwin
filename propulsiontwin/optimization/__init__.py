"""Optimization framework for PropulsionTwin turbojet engine design.

Provides multi-objective optimization with physics-based verification.
"""

from __future__ import annotations

from .config import (
    OptimizationConfig,
    DesignVariable,
    MissionCondition,
    DEFAULT_MISSION,
    DEFAULT_DESIGN_VARIABLES,
)
from .objectives import (
    SurrogateObjectiveEvaluator,
    load_surrogate_predictors,
    ObjectiveValues,
)
from .constraints import (
    ConstraintChecker,
    OutOfDistributionChecker,
    FeatureSupportChecker,
)
from .optimizer import (
    MultiObjectiveOptimizer,
    OptimizationResult,
    Candidate,
)
from .pareto import (
    pareto_frontier,
    pareto_rank,
    dominates,
)
from .verification import (
    PhysicsVerifier,
    VerificationResult,
)
from .persistence import (
    OptimizationPersistence,
    save_optimization_results,
)
from .visualization import create_all_visualizations
from .cli import main as cli_main

__all__ = [
    # Config
    'OptimizationConfig',
    'DesignVariable',
    'MissionCondition',
    'DEFAULT_MISSION',
    'DEFAULT_DESIGN_VARIABLES',
    # Objectives
    'SurrogateObjectiveEvaluator',
    'load_surrogate_predictors',
    'ObjectiveValues',
    # Constraints
    'ConstraintChecker',
    'OutOfDistributionChecker',
    'FeatureSupportChecker',
    # Optimizer
    'MultiObjectiveOptimizer',
    'OptimizationResult',
    'Candidate',
    # Pareto
    'pareto_frontier',
    'pareto_rank',
    'dominates',
    # Verification
    'PhysicsVerifier',
    'VerificationResult',
    # Persistence
    'OptimizationPersistence',
    'save_optimization_results',
    # Visualization
    'create_all_visualizations',
    # CLI
    'cli_main',
]