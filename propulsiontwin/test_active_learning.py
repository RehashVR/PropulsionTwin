"""Active Learning framework tests for Phase 8."""

import sys
import json
import tempfile
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from propulsiontwin.active_learning.candidate_generation import (
    CandidateConfig,
    CandidatePoolGenerator,
    build_family_feature_bounds,
)
from propulsiontwin.active_learning.acquisition import (
    MaxPredictiveUncertainty,
    QueryByCommittee,
    DiversityAwareUncertainty,
    RandomBaseline,
    AcquisitionConfig,
)
from propulsiontwin.active_learning.uncertainty import (
    GPUncertaintyExtractor,
    CommitteeDisagreement,
)
from propulsiontwin.active_learning.calibration import (
    UncertaintyCalibrator,
    CalibrationResult,
    validate_coverage,
)
from propulsiontwin.active_learning.oracle import (
    SimulationOracle,
    OracleConfig,
    OracleResult,
    OracleStatus,
)
from propulsiontwin.active_learning.iteration import (
    ActiveLearningCampaign,
    IterationResult,
    CampaignConfig,
)
from propulsiontwin.active_learning.evaluation import (
    ActiveLearningEvaluator,
    LearningCurve,
    StrategyComparison,
    EvaluationConfig,
)
from propulsiontwin.active_learning.persistence import (
    ActiveLearningPersistence,
    ActiveLearningConfig,
    CandidateRecord,
    IterationMetrics,
    create_campaign_id,
)
from propulsiontwin.ml.preprocessing import FeatureSchema

class TestCandidateGeneration:
    """Tests for candidate pool generation."""

    def test_candidate_pool_shape(self):
        config = CandidateConfig(
            n_candidates=100,
            seed=42,
            sampling_method='lhs',
            feature_bounds={
                'altitude_m': (0.0, 10000.0),
                'flight_mach': (0.0, 0.8),
                'pr_compressor': (8.0, 18.0),
                't3_target': (1200.0, 1800.0),
                'eta_c': (0.8, 0.9),
                'eta_t': (0.82, 0.9),
                'eta_comb': (0.95, 1.0),
                'epsilon': (1.5, 6.0),
            },
            fixed_features={'epsilon': 1.0},
        )
        generator = CandidatePoolGenerator(config)
        candidates = generator.generate()
        assert candidates.shape == (100, 8)

    def test_fixed_epsilon_for_convergent(self):
        config = CandidateConfig(
            n_candidates=100,
            seed=42,
            sampling_method='lhs',
            feature_bounds={
                'altitude_m': (0.0, 10000.0),
                'flight_mach': (0.0, 0.8),
                'pr_compressor': (8.0, 18.0),
                't3_target': (1200.0, 1800.0),
                'eta_c': (0.8, 0.9),
                'eta_t': (0.82, 0.9),
                'eta_comb': (0.95, 1.0),
                'epsilon': (1.5, 6.0),
            },
            fixed_features={'epsilon': 1.0},
        )
        generator = CandidatePoolGenerator(config)
        candidates = generator.generate()
        assert np.allclose(candidates[:, -1], 1.0)

    def test_sobol_sampling(self):
        config = CandidateConfig(
            n_candidates=50,
            seed=42,
            sampling_method='sobol',
            feature_bounds={
                'altitude_m': (0.0, 10000.0),
                'flight_mach': (0.0, 0.8),
                'pr_compressor': (8.0, 18.0),
                't3_target': (1200.0, 1800.0),
                'eta_c': (0.8, 0.9),
                'eta_t': (0.82, 0.9),
                'eta_comb': (0.95, 1.0),
                'epsilon': (1.5, 6.0),
            },
            fixed_features={'epsilon': 1.0},
        )
        generator = CandidatePoolGenerator(config)
        candidates = generator.generate()
        # Sobol returns next power of 2 >= n_candidates (50 -> 64)
        assert candidates.shape[0] >= config.n_candidates
        assert candidates.shape[0] & (candidates.shape[0] - 1) == 0  # power of 2
        assert candidates.shape[1] == 8
        assert np.allclose(candidates[:, -1], 1.0)

    def test_family_bounds_constant_convergent(self):
        schema = FeatureSchema()
        family = ('constant', 'convergent', None)
        bounds = build_family_feature_bounds(schema, family)
        assert bounds['epsilon'] == (1.0, 1.0)
        assert len(bounds) == 8

    def test_family_bounds_variable_cd(self):
        schema = FeatureSchema()
        family = ('variable', 'convergent_divergent', None)
        bounds = build_family_feature_bounds(schema, family)
        assert bounds['epsilon'][0] > 1.0
        assert bounds['epsilon'][1] > bounds['epsilon'][0]

class TestAcquisitionStrategies:
    """Tests for acquisition strategies."""

    def test_max_predictive_uncertainty(self):
        config = AcquisitionConfig(batch_size=5)
        strategy = MaxPredictiveUncertainty(config)
        candidates = np.random.rand(100, 8)

        class MockPredictor:
            def predict(self, X, return_std=False):
                if return_std:
                    stds = np.ones(X.shape[0])
                    stds[:5] = 10.0
                    return np.zeros(X.shape[0]), stds
                return np.zeros(X.shape[0])

        selected = strategy.acquire(candidates, MockPredictor(), 5)
        assert selected.shape == (5, 8)

    def test_query_by_committee(self):
        config = AcquisitionConfig(batch_size=5)
        strategy = QueryByCommittee(config)
        candidates = np.random.rand(100, 8)

        class MockModel:
            def __init__(self, bias):
                self.bias = bias
            def predict(self, X):
                return self.bias * np.ones(X.shape[0])

        committee = [MockModel(0.0), MockModel(10.0), MockModel(5.0)]
        selected = strategy.acquire(candidates, committee, 5)
        assert selected.shape == (5, 8)

    def test_diversity_aware_uncertainty(self):
        config = AcquisitionConfig(batch_size=5)
        strategy = DiversityAwareUncertainty(config)
        candidates = np.random.rand(100, 8)

        class MockPredictor:
            def predict(self, X, return_std=False):
                if return_std:
                    return np.zeros(X.shape[0]), np.ones(X.shape[0])
                return np.zeros(X.shape[0])

        selected = strategy.acquire(candidates, MockPredictor(), 5)
        assert selected.shape == (5, 8)

    def test_random_baseline(self):
        config = AcquisitionConfig(batch_size=5)
        strategy = RandomBaseline(config)
        candidates = np.random.rand(100, 8)
        selected = strategy.acquire(candidates, None, 5)
        assert selected.shape == (5, 8)

    def test_acquisition_deterministic_seed(self):
        config = AcquisitionConfig(batch_size=5, random_seed=42)
        strategy = RandomBaseline(config)
        candidates = np.random.rand(100, 8)
        selected1 = strategy.acquire(candidates, None, 5)
        selected2 = strategy.acquire(candidates, None, 5)
        assert np.allclose(selected1, selected2)

class TestUncertaintyCalibration:
    """Tests for uncertainty calibration."""

    def test_validate_coverage(self):
        np.random.seed(42)
        y_true = np.random.randn(100)
        y_pred = y_true + np.random.randn(100) * 0.1
        y_std = np.ones(100) * 0.15

        result = validate_coverage(y_true, y_pred, y_std, confidence=0.95)
        assert isinstance(result, CalibrationResult)
        assert result.nominal_coverage == 0.95
        assert 0.8 <= result.empirical_coverage <= 1.0

    def test_multi_coverage(self):
        np.random.seed(42)
        y_true = np.random.randn(100)
        y_pred = y_true + np.random.randn(100) * 0.1
        y_std = np.ones(100) * 0.15

        calibrator = UncertaintyCalibrator()
        results = calibrator.multi_coverage(
            y_true, y_pred, y_std,
            confidence_levels=[0.50, 0.80, 0.90, 0.95],
        )
        assert len(results) == 4
        for conf in [0.50, 0.80, 0.90, 0.95]:
            assert conf in results
            assert isinstance(results[conf], CalibrationResult)

    def test_committee_disagreement(self):
        disagreement = CommitteeDisagreement(n_models=3)
        predictions = [
            np.array([1.0, 2.0, 3.0]),
            np.array([1.1, 2.1, 2.9]),
            np.array([0.9, 1.9, 3.1]),
        ]
        var = disagreement.disagreement(predictions)
        assert var.shape == (3,)
        assert np.all(var >= 0)


class TestOracle:
    """Tests for simulation oracle."""

    def test_oracle_config(self):
        config = OracleConfig(
            property_model='constant',
            nozzle_type='convergent',
            epsilon=1.0,
            pr_compressor=13.5,
            t3_target=1600.0,
        )
        assert config.property_model == 'constant'
        assert config.epsilon == 1.0

    def test_oracle_status_enum(self):
        assert OracleStatus.SUCCESS.value == 'success'
        assert OracleStatus.CONFIGURATION_ERROR.value == 'configuration_error'
        assert OracleStatus.SOLVER_FAILURE.value == 'solver_failure'
        assert OracleStatus.PHYSICAL_INAPPLICABILITY.value == 'physical_inapplicability'

    def test_oracle_result_dataclass(self):
        result = OracleResult(
            status=OracleStatus.SUCCESS,
            outputs={'net_thrust_N': 1000.0},
            physical_applicability='supported',
        )
        assert result.status == OracleStatus.SUCCESS
        assert result.outputs['net_thrust_N'] == 1000.0

    def test_oracle_executes_real_simulation(self):
        oracle = SimulationOracle()
        config = OracleConfig(
            property_model='constant',
            nozzle_type='convergent',
            epsilon=1.0,
            flight_Mach=0.0,
            flight_alt_m=0.0,
            pr_compressor=13.5,
            t3_target=1600.0,
            eta_c=0.85,
            eta_t=0.86,
            eta_comb=1.0,
        )
        result = oracle.evaluate(config)
        assert result.status == OracleStatus.SUCCESS
        assert result.outputs is not None
        assert 'net_thrust_N' in result.outputs
        assert result.outputs['net_thrust_N'] > 0
        assert oracle.evaluation_count == 1

    def test_oracle_counts_every_call(self):
        oracle = SimulationOracle()
        config = OracleConfig(property_model='constant', nozzle_type='convergent', epsilon=1.0)
        oracle.evaluate(config)
        oracle.evaluate(config)
        assert oracle.evaluation_count == 2

    def test_oracle_budget_remaining(self):
        oracle = SimulationOracle()
        config = OracleConfig(property_model='constant', nozzle_type='convergent', epsilon=1.0)
        oracle.evaluate(config)
        assert oracle.budget_remaining(30) == 29

class TestIteration:
    """Tests for active learning iteration control."""

    def test_campaign_config(self):
        config = CampaignConfig(
            family=('constant', 'convergent', None),
            max_iterations=6,
            max_oracle_calls=30,
            batch_size=5,
            n_candidates=2000,
        )
        assert config.max_iterations == 6
        assert config.batch_size == 5

    def test_iteration_result(self):
        result = IterationResult(
            iteration=1,
            strategy_name='max_uncertainty',
            n_candidates_generated=2000,
            batch_indices=np.array([0, 1, 2, 3, 4]),
            oracle_results=[],
            n_successful=5,
        )
        assert result.iteration == 1
        assert result.n_candidates_generated == 2000


class TestEvaluation:
    """Tests for active learning evaluation."""

    def test_evaluation_config(self):
        config = EvaluationConfig()
        assert len(config.primary_targets) == 4
        assert config.confidence_levels == [0.50, 0.80, 0.90, 0.95]

    def test_learning_curve(self):
        curve = LearningCurve(
            strategy_name='max_uncertainty',
            iterations=[1, 2, 3],
            oracle_calls=[5, 10, 15],
            metrics={'net_thrust_N': [1.0, 0.8, 0.7]},
        )
        assert curve.strategy_name == 'max_uncertainty'
        assert 'net_thrust_N' in curve.metrics

    def test_strategy_comparison(self):
        comparison = StrategyComparison(learning_curves={}, final_metrics={})
        assert comparison.learning_curves == {}


class TestPersistence:
    """Tests for persistence."""

    def test_campaign_id_deterministic(self):
        config = ActiveLearningConfig(
            family=('constant', 'convergent', None),
            strategy='max_uncertainty',
            max_iterations=6,
            batch_size=5,
            n_candidates=2000,
            seed=42,
            sampling_method='lhs',
            oracle_config={},
        )
        id1 = create_campaign_id(config)
        id2 = create_campaign_id(config)
        assert id1 == id2
        assert len(id1) == 12

    def test_persistence_save_load(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pers = ActiveLearningPersistence(Path(tmpdir))
            config = ActiveLearningConfig(
                family=('constant', 'convergent', None),
                strategy='max_uncertainty',
                max_iterations=6,
                batch_size=5,
                n_candidates=100,
                seed=42,
                sampling_method='lhs',
                oracle_config={},
            )
            path = pers.save_config(config, 'test_campaign')
            assert path.exists()
            with open(path) as f:
                saved = json.load(f)
            assert saved['strategy'] == 'max_uncertainty'
