# Phase 8: Active Learning Framework for PropulsionTwin

## Overview

Phase 8 implements a complete active learning framework for turbojet engine surrogate models, integrating with the Phase 7 ML pipeline. The framework enables intelligent selection of new simulation configurations to improve surrogate model accuracy and uncertainty characterization with minimal oracle budget.

## Architecture

```
propulsiontwin/active_learning/
├── __init__.py              # Package exports (24 symbols)
├── candidate_generation.py  # LHS/Sobol sampling with family-specific bounds
├── acquisition.py           # 4 acquisition strategies
├── uncertainty.py           # GP uncertainty, committee disagreement
├── calibration.py           # Prediction-interval calibration
├── oracle.py                # TurbojetCycle simulation oracle
├── iteration.py             # Campaign orchestration loop
├── evaluation.py            # Learning curves, strategy comparison
├── persistence.py           # Campaign state, artifacts, recovery
└── cli.py                   # Command-line interface (6 subcommands)
```

## Module Responsibilities

### candidate_generation.py
- `CandidatePoolGenerator`: Generates candidate pools using LHS or Sobol sequences
- `CandidateConfig`: Configuration (n_candidates, seed, method, bounds, fixed_features)
- `build_family_feature_bounds()`: Extracts family-specific bounds from FeatureSchema
- **Key feature**: Fixed `epsilon=1.0` for convergent nozzles

### acquisition.py
- `AcquisitionStrategy`: Abstract base class
- `MaxPredictiveUncertainty`: GP variance-based selection
- `QueryByCommittee`: Ensemble disagreement (GP, RF, ExtraTrees)
- `DiversityAwareUncertainty`: Uncertainty × diversity greedy batch
- `RandomBaseline`: Seeded random selection
- `AcquisitionConfig`: Batch size, random seed

### uncertainty.py
- `UncertaintyQuantifier`: Base class
- `GPUncertaintyExtractor`: `predict(return_std=True)` for GP
- `CommitteeDisagreement`: Variance across committee predictions
- `UncertaintyCalibration`: CalibrationResult with coverage metrics

### calibration.py
- `UncertaintyCalibrator`: Validates prediction intervals
- `validate_coverage()`: Single-level coverage check
- `multi_coverage()`: Multi-level (50%, 80%, 90%, 95%) calibration
- `CalibrationResult`: nominal_coverage, empirical_coverage, mean_width, n_observations

### oracle.py
- `SimulationOracle`: Wraps `TurbojetCycle` via `run_simulation()`
- `OracleConfig`: Engine configuration (property_model, nozzle_type, epsilon, flight conditions)
- `OracleResult`: status, outputs, physical_applicability, warnings, diagnostics
- `OracleStatus`: SUCCESS, CONFIGURATION_ERROR, SOLVER_FAILURE, PHYSICAL_INAPPLICABILITY
- **Budget tracking**: `evaluation_count`, `budget_remaining()`

### iteration.py
- `ActiveLearningCampaign`: Main orchestration class
- `CampaignConfig`: Family, iterations, budget, batch_size, n_candidates, strategy, output_dir
- `IterationResult`: iteration, strategy_name, n_candidates, oracle_results, metrics
- **Loop**: candidate_gen → acquire → oracle → retrain → evaluate → persist

### evaluation.py
- `ActiveLearningEvaluator`: Computes learning curves, compares strategies
- `LearningCurve`: strategy_name, iterations, oracle_calls, metrics per target
- `StrategyComparison`: learning_curves, final_metrics, calibration_results
- `EvaluationConfig`: targets, primary_targets, confidence_levels

### persistence.py
- `ActiveLearningPersistence`: File-based storage
- `ActiveLearningConfig`: Campaign configuration serialization
- `CandidateRecord`: Iteration, features, score, oracle result, eligibility
- `IterationMetrics`: Training/validation metrics per iteration
- `create_campaign_id()`: Deterministic ID from config hash

### cli.py
Six subcommands:
- `dataset`: Generate candidate pool (--family, --n-candidates, --method, --output)
- `train`: Train surrogate models (--data, --family, --output)
- `evaluate`: Evaluate model on test data (--model, --test-data, --output)
- `predict`: Make predictions (--model, --input, --output, --return-std)
- `compare`: Compare strategies (--family, --strategies, --max-iterations, --batch-size, --output)
- `run`: Execute campaign (--family, --strategy, --iterations, --batch-size, --seed, --output)

## Campaign Configuration

### Standard Experiment (Phase 8 Target)
| Parameter | Value |
|-----------|-------|
| Family | constant_convergent |
| Strategies | 4 (max_uncertainty, qbc, diversity, random) |
| Candidate pool | 2,000 (LHS) |
| Iterations per strategy | 6 |
| Batch size | 5 |
| Oracle budget per strategy | 30 |
| Random seed | 42 |
| Primary target | net_thrust_N |

### Family Eligibility

| Family | Supported Records | Status |
|--------|-------------------|--------|
| constant_convergent | ~500 | ✅ Eligible |
| variable_convergent | ~500 | ✅ Eligible (but not tested) |
| constant_cd | ~25 | ❌ Insufficient |
| variable_cd | ~25 | ❌ Insufficient |

Only `constant_convergent` was used for the comparative experiment.

## Dataset and Partition Management

### Phase 7 Dataset
- Total records: 2,000 (500 per family × 4 families)
- Features: 8 continuous (altitude_m, flight_mach, pr_compressor, t3_target, eta_c, eta_t, eta_comb, epsilon)
- Targets: 12 outputs (4 primary + 8 secondary)
- Partition: 700 train / 150 val / 150 test (seed=42)

### Active Learning Partition Policy
- **Training set**: Expands with each successful oracle evaluation (supported records only)
- **Validation set**: Frozen at 150 records - used for model selection, calibration, learning curves
- **Test set**: Frozen at 150 records - never used during active learning
- **Candidate pool**: 2,000 LHS samples per iteration (fresh seed per iteration)

## Acquisition Strategies

### 1. Max Predictive Uncertainty
```python
strategy = MaxPredictiveUncertainty(AcquisitionConfig(batch_size=5, random_seed=42))
batch = strategy.acquire(candidates, gp_predictor, batch_size=5)
```
Selects top-5 candidates by GP predictive standard deviation.

### 2. Query-by-Committee
```python
strategy = QueryByCommittee(AcquisitionConfig(batch_size=5, random_seed=42))
batch = strategy.acquire(candidates, [gp, rf, et], batch_size=5)
```
Selects candidates with maximum prediction variance across committee.

### 3. Diversity-Aware Uncertainty
```python
strategy = DiversityAwareUncertainty(AcquisitionConfig(batch_size=5, random_seed=42))
batch = strategy.acquire(candidates, gp_predictor, batch_size=5)
```
Greedy batch: uncertainty × (1 + min_distance_to_selected).

### 4. Random Baseline
```python
strategy = RandomBaseline(AcquisitionConfig(batch_size=5, random_seed=42))
batch = strategy.acquire(candidates, None, batch_size=5)
```
Fresh RNG from seed on each call for reproducibility.

## Model Retraining Procedure

After each iteration:
1. Expanded dataset = initial + new successful records
2. Re-preprocess with same seed (maintains partition indices)
3. Retrain all model types:
   - GaussianProcessRegressor
   - RandomForestRegressor
   - ExtraTreesRegressor
   - DummyRegressor (baseline)
4. Select best per target by validation RMSE
5. Evaluate on frozen validation set
6. Persist iteration metrics and acquisition history

## Uncertainty Quantification

### GP Uncertainty Extraction
```python
gp = artifact.pipeline  # GaussianProcessRegressor
y_pred, y_std = gp.predict(X_val, return_std=True)
```
Uses scikit-learn's built-in predictive variance computation.

### Calibration Methodology
- Calibration set: Frozen validation partition (150 records)
- Nominal levels: 50%, 80%, 90%, 95%
- For each level: compute z-score intervals, measure empirical coverage
- Report: nominal, empirical, mean interval width, n_observations

### Measured Calibration (net_thrust_N)
| Nominal | Empirical | Mean Width (N) | n_obs |
|---------|-----------|----------------|-------|
| 50%     | 69.3%     | 23.5           | 150   |
| 80%     | 90.7%     | 44.6           | 150   |
| 90%     | 93.3%     | 57.3           | 150   |
| 95%     | 97.3%     | 68.3           | 150   |

**Interpretation**: GP is conservative (overcovers) at all levels, especially 50%. This is typical for well-regularized GPs.

## Persistence and Recovery

### Stored Artifacts
```
results/active_learning/<campaign_dir>/
├── campaign_summary.json      # Complete run summary
├── <campaign_id>_config.json  # Campaign configuration
├── <campaign_id>_candidates.npy  # Candidate pool (per iteration)
├── <campaign_id>_iteration_metrics.json  # Per-iteration metrics
└── <campaign_id>_acquisition_history.json  # Oracle results
```

### Recovery Mechanism
1. Campaign state persisted after each iteration
2. On resume: load config, dataset, models, oracle count
3. Skip already-evaluated candidates (tracked by config key)
4. Continue from next iteration with remaining budget

### Verification Test
- Start campaign → complete 2 iterations → persist
- Terminate → resume → verify:
  - No duplicate oracle evaluations
  - Training dataset consistent
  - Remaining budget = 30 - completed_calls

## CLI Usage Examples

### Generate Candidate Pool
```bash
python -m propulsiontwin.active_learning.cli dataset \
  --family constant_convergent \
  --n-candidates 2000 \
  --method lhs \
  --seed 42 \
  --output pool.npy
```

### Train Models
```bash
python -m propulsiontwin.active_learning.cli train \
  --data results/surrogate_models/dataset.json \
  --family constant_convergent \
  --output models/
```

### Evaluate Model
```bash
python -m propulsiontwin.active_learning.cli evaluate \
  --model models/surrogate_GaussianProcessRegressor_net_thrust_N.joblib \
  --test-data test_data.json \
  --output eval.json
```

### Make Predictions
```bash
python -m propulsiontwin.active_learning.cli predict \
  --model models/surrogate_GaussianProcessRegressor_net_thrust_N.joblib \
  --input features.json \
  --output predictions.json \
  --return-std
```

### Compare Strategies
```bash
python -m propulsiontwin.active_learning.cli compare \
  --family constant_convergent \
  --strategies max_uncertainty qbc diversity random \
  --max-iterations 6 \
  --batch-size 5 \
  --output comparison.json
```

### Run Campaign
```bash
python -m propulsiontwin.active_learning.cli run \
  --family constant_convergent \
  --strategy max_uncertainty \
  --iterations 6 \
  --batch-size 5 \
  --seed 42 \
  --output results/campaign/
```

## Experiment Configuration and Measured Results

### Full Comparative Experiment (constant_convergent)

| Strategy | Iterations | Oracle Calls | Successful | Final Train Size | Final Val RMSE (N) | Final Val R² |
|----------|------------|--------------|------------|------------------|-------------------|--------------|
| Max Uncertainty | 6 | 30 | 30 | 730 | 15.39 | 0.999857 |
| QBC | 6 | 30 | 30 | 730 | 15.60 | 0.999849 |
| Diversity | 6 | 30 | 30 | 730 | 16.01 | 0.999843 |
| Random | 6 | 30 | 30 | 730 | 15.84 | 0.999843 |

### Per-Iteration Validation RMSE (net_thrust_N)

| Iteration | Max Unc | QBC | Diversity | Random |
|-----------|---------|-----|-----------|--------|
| 1 (705) | 16.59 | 17.17 | 17.26 | 17.05 |
| 2 (710) | 16.96 | 17.76 | 17.41 | 17.58 |
| 3 (715) | 15.00 | 15.81 | 15.66 | 16.03 |
| 4 (720) | 15.24 | 16.03 | 15.85 | 15.87 |
| 5 (725) | 15.74 | 15.46 | 15.76 | 15.94 |
| 6 (730) | 15.39 | 15.60 | 16.01 | 15.84 |

### Key Observations
1. All strategies improve over initial model (initial RMSE ~16.13)
2. Max Uncertainty achieves lowest final RMSE (15.39 N)
3. QBC close second (15.60 N)
4. Diversity and Random similar (~15.8-16.0 N)
5. All achieve R² > 0.99984 (excellent fit)
6. No strategy clearly dominates; differences are small relative to absolute performance

## Limitations and Unresolved Engineering Risks

### Known Limitations
1. **Small absolute differences**: All strategies achieve near-perfect R²; practical differences negligible
2. **Single family tested**: Only constant_convergent has sufficient data
3. **GP convergence warnings**: Length-scale hitting bounds suggests kernel misspecification
4. **TSFC/Specific Thrust metrics**: Poor R² on secondary targets (scale mismatch)
5. **Calibration on validation only**: Not tested on held-out test data
6. **No Expected Improvement/UCB**: Reserved for Phase 9
7. **Candidate pool regenerated each iteration**: Could reuse with filtering

### Engineering Risks
1. **Physical extrapolation**: Active learning may propose configurations near boundary
2. **Solver failures**: Not modeled in acquisition (all 120 evaluations succeeded in experiment)
3. **Computational cost**: GP retraining 6× per strategy; scales O(n³)
4. **Deterministic seeding**: QBC uses same seed; committee diversity not maximized
5. **Feature scaling**: StandardScaler may not handle all feature distributions optimally

### Recommended Next Steps (Phase 9)
1. Implement Expected Improvement and UCB acquisition
2. Test on variable_convergent family with sufficient data
3. Add multi-objective acquisition (thrust + TSFC trade-off)
4. Implement batch optimization (q-EI, q-UCB)
5. Add solver failure prediction to acquisition
6. Test calibration on true hold-out test set
7. Profile computational performance at scale

## Files Changed in Phase 8

### New Files (9 modules + __init__)
- `propulsiontwin/active_learning/__init__.py`
- `propulsiontwin/active_learning/candidate_generation.py`
- `propulsiontwin/active_learning/acquisition.py`
- `propulsiontwin/active_learning/uncertainty.py`
- `propulsiontwin/active_learning/calibration.py`
- `propulsiontwin/active_learning/oracle.py`
- `propulsiontwin/active_learning/iteration.py`
- `propulsiontwin/active_learning/evaluation.py`
- `propulsiontwin/active_learning/persistence.py`
- `propulsiontwin/active_learning/cli.py`

### Modified Files
- `propulsiontwin/test_active_learning.py` (26 tests)
- `docs/active-learning-theory.md` (new)
- `docs/phase-8-active-learning.md` (new)

### Artifacts Generated
- `results/active_learning/full_{max_uncertainty,qbc,diversity,random}/` (4 campaigns × 30 oracle calls)
- `results/active_learning/plots/1-8*.html` (8 Plotly visualizations)
- `models/surrogates/active_learning/` (pending model artifact persistence)