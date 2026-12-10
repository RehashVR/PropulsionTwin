"""Active Learning framework for aerospace propulsion surrogate models.

This package provides an active learning framework that intelligently selects
new simulation configurations to improve surrogate model accuracy and
uncertainty characterization.
"""

from __future__ import annotations

from .candidate_generation import (
    CandidatePoolGenerator,
    CandidateConfig,
    build_family_feature_bounds,
)
from .acquisition import (
    AcquisitionStrategy,
    MaxPredictiveUncertainty,
    QueryByCommittee,
    DiversityAwareUncertainty,
    RandomBaseline,
    AcquisitionConfig,
)
from .uncertainty import (
    UncertaintyQuantifier,
    UncertaintyCalibration,
    GPUncertaintyExtractor,
    CommitteeDisagreement,
)
from .calibration import (
    UncertaintyCalibrator,
    CalibrationResult,
    validate_coverage,
)
from .oracle import (
    SimulationOracle,
    OracleConfig,
    OracleResult,
    OracleStatus,
)
from .iteration import (
    ActiveLearningCampaign,
    IterationResult,
    CampaignConfig,
)
from .evaluation import (
    ActiveLearningEvaluator,
    LearningCurve,
    StrategyComparison,
    EvaluationConfig,
)
from .persistence import (
    ActiveLearningPersistence,
    ActiveLearningConfig,
    CandidateRecord,
    IterationMetrics,
    create_campaign_id,
)

__all__ = [
    # Candidate generation
    'CandidatePoolGenerator',
    'CandidateConfig',
    'build_family_feature_bounds',
    # Acquisition strategies
    'AcquisitionStrategy',
    'MaxPredictiveUncertainty',
    'QueryByCommittee',
    'DiversityAwareUncertainty',
    'RandomBaseline',
    'AcquisitionConfig',
    # Uncertainty quantification
    'UncertaintyQuantifier',
    'UncertaintyCalibration',
    'GPUncertaintyExtractor',
    'CommitteeDisagreement',
    # Calibration
    'UncertaintyCalibrator',
    'CalibrationResult',
    'validate_coverage',
    # Oracle
    'SimulationOracle',
    'OracleConfig',
    'OracleResult',
    'OracleStatus',
    # Iteration
    'ActiveLearningCampaign',
    'IterationResult',
    'CampaignConfig',
    # Evaluation
    'ActiveLearningEvaluator',
    'LearningCurve',
    'StrategyComparison',
    'EvaluationConfig',
    # Persistence
    'ActiveLearningPersistence',
    'ActiveLearningConfig',
    'CandidateRecord',
    'IterationMetrics',
    'create_campaign_id',
]