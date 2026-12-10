# Phase 8 Completion Plan

## Issues Found in Pilot Campaigns
1. **Bug in iteration.py**: `IterationResult.strategy` always reports "max_uncertainty" regardless of actual strategy
2. **Candidate pool size**: 200 instead of 2000
3. **Empty candidate pool .npy files**: The saved candidates are empty arrays
4. **No models/surrogates/active_learning directory**: Model artifacts not persisted during active learning
5. **Campaigns only ran 2 iterations (4 oracle calls)** instead of intended 6 iterations (30 oracle calls)

## Deliverables to Complete

### 1. Fix Bugs
- [ ] Fix strategy name in IterationResult
- [ ] Ensure candidate pool is 2000 with LHS sampling
- [ ] Ensure candidate pool .npy files are properly saved
- [ ] Ensure model artifacts are saved to models/surrogates/active_learning/

### 2. Extend Campaigns to Full Budget
- [ ] Run 6 iterations × 5 batch = 30 oracle calls per strategy
- [ ] Total: 4 strategies × 30 = 120 oracle evaluations
- [ ] Use persistent state to avoid re-running completed evaluations

### 3. Generate Learning Curves
- [ ] Extract per-iteration validation metrics for all strategies
- [ ] Report: initial/final training set size, oracle attempts, successful/failed, initial/final RMSE/R²

### 4. Uncertainty Calibration
- [ ] Calculate empirical coverage at 50%, 80%, 90%, 95%
- [ ] Use validation data only
- [ ] Verify GP uncertainty extraction uses predict(return_std=True)

### 5. Generate Visualizations (Plotly HTML)
1. Validation RMSE learning curves
2. Validation R² learning curves
3. Oracle evaluations vs validation error
4. Training set growth by strategy
5. Uncertainty calibration coverage
6. Prediction vs actual validation values
7. Predictive uncertainty distribution
8. Acquisition strategy comparison

### 6. Documentation
- [ ] docs/active-learning-theory.md
- [ ] docs/phase-8-active-learning.md

### 7. Campaign Recovery Test
- [ ] Start campaign, complete iteration, persist, terminate, resume
- [ ] Verify no duplicate oracle evaluations
- [ ] Verify training dataset consistency
- [ ] Verify remaining budget calculation

### 8. Regression Testing
- [ ] Run full test suite
- [ ] Report collect/pass/fail/skip/warnings
- [ ] Investigate encoding/syntax errors

### 9. CLI Operations Verification
- [ ] dataset, train, evaluate, predict, compare, run
- [ ] Verify GP uncertainty path, artifact persistence, real metrics

### 10. Final Report
- [ ] All required evidence documented