"""Multi-objective optimization using Optuna NSGA-II."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from pathlib import Path
import json
import time

import optuna
from optuna.samplers import NSGAIISampler
import numpy as np

from propulsiontwin.optimization.config import (
    OptimizationConfig,
    DesignVariable,
)
from propulsiontwin.optimization.objectives import (
    SurrogateObjectiveEvaluator,
    ObjectiveValues,
    create_objective_evaluator,
)
from propulsiontwin.optimization.constraints import (
    OutOfDistributionChecker,
    ConstraintResult,
    OODResult,
)
from propulsiontwin.optimization.pareto import pareto_frontier


@dataclass
class Candidate:
    """A candidate design evaluated during optimization.

    Attributes
    ----------
    trial_number : int
        Optuna trial number.
    design_values : dict[str, float]
        Design variable values.
    objectives : ObjectiveValues
        Predicted objective values and metadata.
    constraints : ConstraintResult
        Constraint check results.
    ood : OODResult
        Out-of-distribution check results.
    timestamp : float
        Unix timestamp of evaluation.
    """
    trial_number: int
    design_values: dict[str, float]
    objectives: ObjectiveValues
    constraints: ConstraintResult
    ood: OODResult
    timestamp: float = field(default_factory=time.time)

    def is_feasible(self) -> bool:
        """Check if candidate is feasible (constraints + objectives)."""
        return (
            self.constraints.is_feasible
            and self.objectives.is_feasible()
            and not self.ood.is_ood
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            'trial_number': self.trial_number,
            'design_values': self.design_values,
            'objectives': self.objectives.to_dict(),
            'constraints': {
                'is_feasible': self.constraints.is_feasible,
                'violations': self.constraints.violations,
                'warnings': self.constraints.warnings,
            },
            'ood': {
                'is_ood': self.ood.is_ood,
                'distance': self.ood.distance,
                'threshold': self.ood.threshold,
                'method': self.ood.method,
            },
            'timestamp': self.timestamp,
        }


@dataclass
class OptimizationResult:
    """Complete optimization result.

    Attributes
    ----------
    config : OptimizationConfig
        Configuration used.
    candidates : list[Candidate]
        All evaluated candidates.
    pareto_candidates : list[Candidate]
        Feasible candidates on the Pareto frontier.
    best_thrust : Candidate | None
        Candidate with maximum thrust (among feasible).
    best_tsfc : Candidate | None
        Candidate with minimum TSFC (among feasible).
    n_trials : int
        Total trials attempted.
    n_feasible : int
        Number of feasible candidates.
    n_ood : int
        Number of OOD candidates.
    n_infeasible : int
        Number of infeasible (constraint violation) candidates.
    seed : int
        Random seed used.
    """
    config: OptimizationConfig
    candidates: list[Candidate]
    pareto_candidates: list[Candidate]
    best_thrust: Candidate | None
    best_tsfc: Candidate | None
    n_trials: int
    n_feasible: int
    n_ood: int
    n_infeasible: int
    seed: int

    def to_dict(self) -> dict[str, Any]:
        return {
            'config': self.config.to_dict(),
            'candidates': [c.to_dict() for c in self.candidates],
            'pareto_candidates': [c.to_dict() for c in self.pareto_candidates],
            'best_thrust': self.best_thrust.to_dict() if self.best_thrust else None,
            'best_tsfc': self.best_tsfc.to_dict() if self.best_tsfc else None,
            'n_trials': self.n_trials,
            'n_feasible': self.n_feasible,
            'n_ood': self.n_ood,
            'n_infeasible': self.n_infeasible,
            'seed': self.seed,
        }


class MultiObjectiveOptimizer:
    """Multi-objective optimizer using Optuna NSGA-II sampler."""

    def __init__(
        self,
        config: OptimizationConfig,
        evaluator: SurrogateObjectiveEvaluator,
        ood_checker: OutOfDistributionChecker,
    ):
        self.config = config
        self.evaluator = evaluator
        self.ood_checker = ood_checker
        self.study = None
        self.candidates: list[Candidate] = []

    def _create_study(self):
        """Create Optuna study with NSGA-II sampler."""
        sampler = NSGAIISampler(
            population_size=50,
            mutation_prob=1.0 / len(self.config.design_variables),
            crossover_prob=0.9,
            swapping_prob=0.5,
            seed=self.config.seed,
        )

        self.study = optuna.create_study(
            directions=['maximize', 'minimize'],  # thrust max, TSFC min
            sampler=sampler,
            study_name='propulsiontwin_optimization',
        )

    def _objective(self, trial: optuna.Trial) -> tuple[float, float]:
        """Optuna objective function: returns (thrust, TSFC).

        Returns negative infinity for infeasible candidates so they
        are dominated by any feasible solution.
        """
        # Sample design variables
        design_values = {}
        for var in self.config.design_variables:
            design_values[var.name] = trial.suggest_float(
                var.name,
                var.lower_bound,
                var.upper_bound,
            )

        # Build complete feature vector
        features = self.evaluator._build_features(design_values)

        # Check constraints and OOD
        constraints, ood = self.ood_checker.check_candidate(features)

        # Evaluate objectives
        objectives = self.evaluator.evaluate(design_values)

        # Create candidate record
        candidate = Candidate(
            trial_number=trial.number,
            design_values=design_values,
            objectives=objectives,
            constraints=constraints,
            ood=ood,
        )
        self.candidates.append(candidate)

        # Store in trial for later retrieval
        trial.set_user_attr('candidate', candidate)

        # Return objective values
        # For infeasible candidates, return values that will be dominated
        if not candidate.is_feasible():
            # Return dominated values: very low thrust, very high TSFC
            return -1e9, 1e9

        return objectives.thrust, objectives.tsfc

    def optimize(self) -> OptimizationResult:
        """Run the optimization.

        Returns
        -------
        OptimizationResult
            Complete optimization results.
        """
        self._create_study()

        # Run optimization
        self.study.optimize(
            self._objective,
            n_trials=self.config.n_trials,
            show_progress_bar=True,
        )

        # Process results
        return self._process_results()

    def _process_results(self) -> OptimizationResult:
        """Process optimization results into structured output."""
        feasible = [c for c in self.candidates if c.is_feasible()]
        ood = [c for c in self.candidates if c.ood.is_ood]
        infeasible = [c for c in self.candidates
                      if not c.constraints.is_feasible and not c.ood.is_ood]

        # Compute Pareto frontier among feasible candidates
        pareto_candidates = pareto_frontier(feasible)

        # Find best thrust and best TSFC among feasible
        best_thrust = max(feasible, key=lambda c: c.objectives.thrust) if feasible else None
        best_tsfc = min(feasible, key=lambda c: c.objectives.tsfc) if feasible else None

        return OptimizationResult(
            config=self.config,
            candidates=self.candidates,
            pareto_candidates=pareto_candidates,
            best_thrust=best_thrust,
            best_tsfc=best_tsfc,
            n_trials=len(self.candidates),
            n_feasible=len(feasible),
            n_ood=len(ood),
            n_infeasible=len(infeasible),
            seed=self.config.seed,
        )


def run_optimization(
    config: OptimizationConfig,
    model_dir: str,
) -> OptimizationResult:
    """Convenience function to run complete optimization.

    Parameters
    ----------
    config : OptimizationConfig
        Optimization configuration.
    model_dir : str
        Directory containing Phase 8 model artifacts.

    Returns
    -------
    OptimizationResult
        Complete optimization results.
    """
    evaluator = create_objective_evaluator(config, model_dir)
    ood_checker = OutOfDistributionChecker(config, model_dir)

    optimizer = MultiObjectiveOptimizer(config, evaluator, ood_checker)
    return optimizer.optimize()