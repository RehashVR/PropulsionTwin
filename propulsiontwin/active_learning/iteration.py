"""Active learning campaign iteration control.

Manages the iterative active learning loop: candidate generation → acquisition
→ batch selection → simulation → retrain → evaluate.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .candidate_generation import CandidateConfig, CandidatePoolGenerator, build_family_feature_bounds
from .acquisition import (
    AcquisitionConfig,
    MaxPredictiveUncertainty,
    QueryByCommittee,
    DiversityAwareUncertainty,
    RandomBaseline,
)
from .oracle import SimulationOracle, OracleConfig, OracleResult, OracleStatus
from .evaluation import ActiveLearningEvaluator, EvaluationConfig
from .persistence import (
    ActiveLearningPersistence,
    ActiveLearningConfig,
    CandidateRecord,
    IterationMetrics,
    create_campaign_id,
)

from propulsiontwin.ml.dataset import SurrogateDataset, SimRecord, DesignPoint, family_key
from propulsiontwin.ml.preprocessing import (
    FeatureSchema,
    PreprocessedData,
    preprocess,
    ALL_TARGETS,
    PRIMARY_TARGETS,
    SECONDARY_TARGETS,
)
from propulsiontwin.ml.training import (
    train_all_models,
    select_best_models,
    ModelResult,
    _regression_metrics,
)
from propulsiontwin.ml.persistence import SurrogateArtifact, save_artifact, compute_dataset_hash


@dataclass
class IterationResult:
    """Result of a single active learning iteration."""
    iteration: int
    strategy_name: str
    n_candidates_generated: int
    batch_indices: np.ndarray
    oracle_results: list[OracleResult]
    n_successful: int
    training_metrics: dict[str, float] | None = None
    evaluation_metrics: dict[str, float] | None = None


@dataclass
class CampaignConfig:
    """Configuration for an active learning campaign."""
    family: tuple[str, str, float | None]  # (property_model, nozzle_type, epsilon)
    max_iterations: int = 6
    max_oracle_calls: int = 30
    batch_size: int = 5
    n_candidates: int = 2000
    sampling_method: str = 'lhs'
    seed: int = 42
    # Strategy to use (single strategy for this campaign)
    strategy: str = 'max_uncertainty'
    # Oracle config
    oracle_config: OracleConfig | None = None
    # Evaluation config
    evaluation_config: EvaluationConfig | None = None
    # Output directory
    output_dir: Path | None = None


class ActiveLearningCampaign:
    """Runs an active learning campaign for a model family.

    Coordinates the iterative loop of candidate generation, acquisition,
    oracle evaluation, and model retraining.
    """

    def __init__(self, config: CampaignConfig):
        self.config = config
        self.oracle = SimulationOracle(config.oracle_config or OracleConfig())
        self.evaluator = ActiveLearningEvaluator(config.evaluation_config or EvaluationConfig())
        self.iteration_results: list[IterationResult] = []
        self.persistence = ActiveLearningPersistence(config.output_dir) if config.output_dir else None

    def run(
        self,
        initial_dataset: SurrogateDataset,
        initial_preprocessed: PreprocessedData,
        initial_models: dict[str, dict[str, ModelResult]],
    ) -> list[IterationResult]:
        """Run the active learning campaign.

        Parameters
        ----------
        initial_dataset : SurrogateDataset
            Initial Phase 7 dataset (supported records used for training).
        initial_preprocessed : PreprocessedData
            Preprocessed train/val/test partitions.
        initial_models : dict
            Initial trained model results per model_name/target.

        Returns
        -------
        list[IterationResult]
            Results from each iteration.
        """
        # Use the strategy specified in config
        strategy_name = self.config.strategy
        strategy = self._create_strategy(strategy_name)

        if self.persistence:
            self._save_initial_state(initial_dataset, initial_preprocessed, initial_models)

        # Track evaluated candidates to avoid duplicates
        evaluated_configs = set()
        for record in initial_dataset.records:
            if record.validity == 'supported':
                key = self._config_key(record)
                evaluated_configs.add(key)

        current_dataset = initial_dataset
        current_preprocessed = initial_preprocessed
        current_models = initial_models

        cumulative_oracle_calls = 0

        for iteration in range(1, self.config.max_iterations + 1):
            if cumulative_oracle_calls >= self.config.max_oracle_calls:
                break

            # Generate candidate pool
            schema = current_preprocessed.feature_schema
            bounds = build_family_feature_bounds(schema, self.config.family)
            fixed = {}
            if self.config.family[1] == 'convergent':
                fixed['epsilon'] = 1.0

            cand_config = CandidateConfig(
                n_candidates=self.config.n_candidates,
                seed=self.config.seed + iteration,  # Different seed per iteration
                sampling_method=self.config.sampling_method,
                feature_bounds=bounds,
                fixed_features=fixed,
            )
            generator = CandidatePoolGenerator(cand_config)
            candidates = generator.generate()

            # Store for persistence
            self._last_candidates = candidates

            # Filter out already evaluated candidates
            new_candidates = []
            for i in range(candidates.shape[0]):
                feat_dict = {name: candidates[i, j] for j, name in enumerate(bounds.keys())}
                key = self._config_key_from_features(feat_dict, self.config.family)
                if key not in evaluated_configs:
                    new_candidates.append(candidates[i])
                    evaluated_configs.add(key)

            if not new_candidates:
                print(f"No new candidates available at iteration {iteration}")
                break

            new_candidates = np.array(new_candidates)

            # Acquire batch
            batch = strategy.acquire(new_candidates, None, self.config.batch_size)

            # Execute oracle evaluations
            oracle_results = []
            n_successful = 0
            n_eligible = 0

            for cand in batch:
                feat = {name: cand[j] for j, name in enumerate(bounds.keys())}
                eps = feat['epsilon']
                if self.config.family[1] == 'convergent':
                    eps = 1.0
                feat['epsilon'] = eps

                ocfg = OracleConfig(
                    property_model=self.config.family[0],
                    nozzle_type=self.config.family[1],
                    epsilon=eps,
                    flight_Mach=feat['flight_mach'],
                    flight_alt_m=feat['altitude_m'],
                    pr_compressor=feat['pr_compressor'],
                    t3_target=feat['t3_target'],
                    eta_c=feat['eta_c'],
                    eta_t=feat['eta_t'],
                    eta_comb=feat['eta_comb'],
                )
                result = self.oracle.evaluate(ocfg)
                oracle_results.append(result)
                cumulative_oracle_calls += 1

                if result.status == OracleStatus.SUCCESS and result.physical_applicability == 'supported':
                    n_successful += 1
                    n_eligible += 1
                    # Add to dataset
                    family = self.config.family
                    dp = DesignPoint(features=feat, family=family)
                    record = SimRecord(
                        design_point=dp,
                        family=family,
                        status='valid',
                        validity='supported',
                        outputs=result.outputs,
                        warnings=list(result.warnings),
                        solver_diagnostics=result.solver_diagnostics or {},
                    )
                    current_dataset.records.append(record)

            # Retrain models on expanded dataset
            try:
                expanded_preprocessed = preprocess(current_dataset, seed=self.config.seed)
            except ValueError as e:
                print(f"Preprocessing failed at iteration {iteration}: {e}")
                break

            expanded_models = train_all_models(
                expanded_preprocessed,
                targets=PRIMARY_TARGETS,
                models=['GaussianProcessRegressor', 'RandomForestRegressor', 'ExtraTreesRegressor', 'DummyRegressor'],
                train_family=family_key(self.config.family),
            )

            # Evaluate on validation set
            val_metrics = self.evaluator.evaluate_predictor(
                expanded_models['GaussianProcessRegressor']['net_thrust_N'].pipeline,
                expanded_preprocessed.X_val,
                expanded_preprocessed.y_val,
            )

            iter_result = IterationResult(
                iteration=iteration,
                strategy_name=strategy_name,
                n_candidates_generated=len(candidates),
                batch_indices=np.array([]),  # Would need mapping
                oracle_results=oracle_results,
                n_successful=n_successful,
                training_metrics={},
                evaluation_metrics=val_metrics,
            )
            self.iteration_results.append(iter_result)

            # Update for next iteration
            current_preprocessed = expanded_preprocessed
            current_models = expanded_models

            # Persist iteration
            if self.persistence:
                self._persist_iteration(iteration, strategy_name, oracle_results, n_successful, n_eligible, val_metrics, bounds)

            print(f"Iteration {iteration}: {n_successful}/{len(batch)} successful, "
                  f"cumulative oracle calls: {cumulative_oracle_calls}")

        return self.iteration_results

    def _create_strategy(self, name: str):
        config = AcquisitionConfig(batch_size=self.config.batch_size, random_seed=self.config.seed)
        if name == 'max_uncertainty':
            return MaxPredictiveUncertainty(config)
        elif name == 'qbc':
            return QueryByCommittee(config)
        elif name == 'diversity':
            return DiversityAwareUncertainty(config)
        elif name == 'random':
            return RandomBaseline(config)
        else:
            raise ValueError(f"Unknown strategy: {name}")

    def _config_key(self, record: SimRecord) -> tuple:
        """Create a unique key for a simulation configuration."""
        feat = record.design_point.features
        return (
            record.family[0],
            record.family[1],
            record.family[2],
            round(feat['altitude_m'], 2),
            round(feat['flight_mach'], 4),
            round(feat['pr_compressor'], 4),
            round(feat['t3_target'], 2),
            round(feat['eta_c'], 4),
            round(feat['eta_t'], 4),
            round(feat['eta_comb'], 4),
        )

    def _config_key_from_features(self, feat: dict, family: tuple) -> tuple:
        return (
            family[0],
            family[1],
            family[2],
            round(feat['altitude_m'], 2),
            round(feat['flight_mach'], 4),
            round(feat['pr_compressor'], 4),
            round(feat['t3_target'], 2),
            round(feat['eta_c'], 4),
            round(feat['eta_t'], 4),
            round(feat['eta_comb'], 4),
        )

    def _save_initial_state(self, dataset, preprocessed, models):
        """Save initial campaign state."""
        if not self.persistence:
            return
        config = ActiveLearningConfig(
            family=self.config.family,
            strategy=self.config.strategy,
            max_iterations=self.config.max_iterations,
            batch_size=self.config.batch_size,
            n_candidates=self.config.n_candidates,
            seed=self.config.seed,
            sampling_method=self.config.sampling_method,
            oracle_config={
                'property_model': self.config.family[0],
                'nozzle_type': self.config.family[1],
                'epsilon': self.config.family[2] if self.config.family[2] else 1.0,
            },
        )
        campaign_id = create_campaign_id(config)
        self.persistence.save_config(config, campaign_id)
        self.persistence.save_candidates(np.array([]), campaign_id)  # Placeholder

    def _persist_iteration(self, iteration, strategy, oracle_results, n_successful, n_eligible, val_metrics, bounds: dict):
        """Persist iteration results."""
        if not self.persistence:
            return
        config = ActiveLearningConfig(
            family=self.config.family,
            strategy=strategy,
            max_iterations=self.config.max_iterations,
            batch_size=self.config.batch_size,
            n_candidates=self.config.n_candidates,
            seed=self.config.seed,
            sampling_method=self.config.sampling_method,
            oracle_config={},
        )
        campaign_id = create_campaign_id(config)

        metrics = IterationMetrics(
            iteration=iteration,
            strategy=strategy,
            n_candidates_generated=len(oracle_results),
            batch_size=len(oracle_results),
            n_oracle_calls=len(oracle_results),
            n_successful=n_successful,
            n_eligible=n_eligible,
            validation_metrics=val_metrics or {},
        )
        self.persistence.save_iteration_metrics([metrics], campaign_id)

        records = []
        for i, result in enumerate(oracle_results):
            # Extract features from bounds for this candidate
            # Note: we need to track which candidate was selected; for now store empty
            records.append(CandidateRecord(
                iteration=iteration,
                candidate_id=f"{campaign_id}_iter{iteration}_cand{i}",
                features={},
                acquisition_score=0.0,
                oracle_status=result.status.value,
                outputs=result.outputs,
                physical_applicability=result.physical_applicability,
                warnings=result.warnings,
                training_eligible=result.status == OracleStatus.SUCCESS and result.physical_applicability == 'supported',
            ))
        self.persistence.save_acquisition_history(records, campaign_id)
        
        # Save candidate pool for this iteration
        if hasattr(self, '_last_candidates') and self._last_candidates is not None:
            self.persistence.save_candidates(self._last_candidates, campaign_id)