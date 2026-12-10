# Active Learning Theory for Aerospace Propulsion Surrogate Models

## 1. Pool-Based Active Learning

Pool-based active learning is a machine learning paradigm where the algorithm iteratively selects the most informative samples from a large pool of unlabeled candidates for labeling (simulation, in our case). The goal is to maximize model performance with minimal labeling budget.

### 1.1 Formal Definition

Given:
- A pool of unlabeled candidates $\mathcal{U} = \{x_1, x_2, ..., x_N\}$
- An initial labeled dataset $\mathcal{L}_0 = \{(x_i, y_i)\}_{i=1}^{n_0}$
- A labeling oracle $\mathcal{O}(x) \to y$ (expensive simulation)
- A budget $B$ for oracle queries
- A model family $\mathcal{M}$ with uncertainty quantification capability

The active learning loop:
1. Train model $M \in \mathcal{M}$ on current labeled set $\mathcal{L}_t$
2. Compute acquisition scores $\alpha(x; M)$ for all $x \in \mathcal{U} \setminus \mathcal{L}_t$
3. Select batch $B_t = \arg\max_{B \subset \mathcal{U}, |B|=b} \sum_{x \in B} \alpha(x; M)$
4. Query oracle: $\mathcal{L}_{t+1} = \mathcal{L}_t \cup \{(x, \mathcal{O}(x)) : x \in B_t\}$
5. Repeat until budget exhausted

### 1.2 Application to Propulsion Surrogate Modeling

In our context:
- Candidates are turbojet engine design points (altitude, Mach, compressor pressure ratio, turbine inlet temperature, component efficiencies, nozzle expansion ratio)
- Oracle is the `TurbojetCycle` physics simulation
- Labels are engine performance outputs (net thrust, TSFC, specific thrust, propulsive efficiency)
- Model family is Gaussian Process Regression (primary) with ensemble methods for Query-by-Committee

---

## 2. Maximum Predictive Uncertainty (MPU)

### 2.1 Principle

Select candidates where the model is most uncertain about its prediction. For Gaussian Processes, predictive uncertainty is naturally available as the posterior variance.

### 2.2 Acquisition Function

For a GP with predictive distribution $p(y|x, \mathcal{D}) = \mathcal{N}(\mu(x), \sigma^2(x))$:

$$\alpha_{MPU}(x) = \sigma(x)$$

For batch selection, we simply pick the top-$b$ candidates by $\sigma(x)$.

### 2.3 Properties

- **Pros**: Theoretically grounded for GPs; directly targets epistemic uncertainty reduction
- **Cons**: Can select clustered points (redundant information); sensitive to GP hyperparameters
- **Mitigation**: Diversity-aware variant (Section 4)

---

## 3. Query-by-Committee (QBC)

### 3.1 Principle

Train multiple models (committee) on the same data and select candidates where they disagree most. Disagreement measures epistemic uncertainty.

### 3.2 Committee Construction

We use an ensemble of diverse models:
- Gaussian Process Regressor (probabilistic)
- Random Forest Regressor (ensemble of trees)
- Extra Trees Regressor (extremely randomized trees)
- Dummy Regressor (baseline)

### 3.3 Acquisition Function

For committee predictions $\{\hat{y}_1(x), ..., \hat{y}_K(x)\}$:

$$\alpha_{QBC}(x) = \text{Var}[\hat{y}_1(x), ..., \hat{y}_K(x)] = \frac{1}{K} \sum_{k=1}^K (\hat{y}_k(x) - \bar{y}(x))^2$$

where $\bar{y}(x) = \frac{1}{K}\sum_{k=1}^K \hat{y}_k(x)$.

### 3.4 Properties

- **Pros**: Model-agnostic; captures structural uncertainty; robust to single-model failures
- **Cons**: Computationally expensive (multiple models); committee diversity not guaranteed
- **Mitigation**: Use diverse model families; weight by validation performance

---

## 4. Diversity-Aware Uncertainty Acquisition

### 4.1 Principle

Combine uncertainty with diversity to avoid selecting clustered candidates that provide redundant information.

### 4.2 Acquisition Function

$$\alpha_{DA}(x) = \sigma(x) \cdot (1 + \text{diversity}(x))$$

where diversity is the minimum distance to already selected points in the batch:

$$\text{diversity}(x) = \min_{x' \in S} \|x - x'\|_2$$

with $S$ being the set of already selected candidates in the current batch.

### 4.3 Greedy Batch Selection

1. Initialize $S = \emptyset$
2. For $i = 1$ to $b$:
   - $x^* = \arg\max_{x \in \mathcal{U} \setminus S} \alpha_{DA}(x)$
   - $S = S \cup \{x^*\}$
3. Return $S$

### 4.4 Properties

- **Pros**: Better space coverage; reduces redundant evaluations
- **Cons**: Greedy approximation; distance metric sensitivity
- **Mitigation**: Use feature-space distances; normalize features

---

## 5. Random Acquisition Baseline

### 5.1 Principle

Randomly select candidates from the pool. Serves as a control to measure the value of active learning.

### 5.2 Acquisition Function

$$\alpha_{RAND}(x) \sim \text{Uniform}(\mathcal{U})$$

Implement with deterministic seeded RNG for reproducibility.

### 5.3 Properties

- **Pros**: Simple; unbiased; baseline for statistical comparison
- **Cons**: No intelligent selection; slower convergence expected

---

## 6. Gaussian Process Uncertainty

### 6.1 GP Predictive Distribution

For a GP with kernel $k(x, x')$ trained on $\mathcal{D} = \{(X, y)\}$:

$$\mu(x_*) = k_*^T (K + \sigma_n^2 I)^{-1} y$$
$$\sigma^2(x_*) = k(x_*, x_*) - k_*^T (K + \sigma_n^2 I)^{-1} k_*$$

where $k_* = [k(x_*, x_1), ..., k(x_*, x_n)]^T$ and $K_{ij} = k(x_i, x_j)$.

### 6.2 Uncertainty Types

- **Epistemic uncertainty**: Captured by $\sigma^2(x)$ - reducible with more data
- **Aleatoric uncertainty**: Captured by $\sigma_n^2$ - irreducible noise (numerical solver tolerance in our case)

### 6.3 Implementation Notes

We use `sklearn.gaussian_process.GaussianProcessRegressor` with:
- Matérn kernel (default) with automatic length-scale optimization
- `return_std=True` in `predict()` for uncertainty extraction
- StandardScaler preprocessing for numerical stability

---

## 7. Prediction-Interval Calibration

### 7.1 Problem

GP predictive intervals assume well-specified model and correct noise estimation. In practice, intervals can be miscalibrated (too narrow or too wide).

### 7.2 Calibration Method

For nominal coverage level $1-\alpha$:
1. Collect calibration set $\{(x_i, y_i)\}_{i=1}^{n_{cal}}$ (validation partition)
2. Compute predictive intervals: $[\mu(x_i) - z_{\alpha/2}\sigma(x_i), \mu(x_i) + z_{\alpha/2}\sigma(x_i)]$
3. Empirical coverage: $\frac{1}{n_{cal}}\sum_{i=1}^{n_{cal}} \mathbb{1}[y_i \in \text{interval}_i]$
4. Compare nominal vs empirical across levels: 50%, 80%, 90%, 95%

### 7.3 Interpretation

- **Well-calibrated**: Empirical ≈ Nominal across all levels
- **Overconfident**: Empirical < Nominal (intervals too narrow)
- **Underconfident**: Empirical > Nominal (intervals too wide)

Note: Calibration on validation set does not guarantee future coverage on test/operational data.

---

## 8. Learning Curve Evaluation

### 8.1 Metrics Tracked Per Iteration

- Training set size
- Cumulative oracle calls (attempted, successful, failed/unsupported)
- Validation RMSE, R², MAE for primary targets
- Per-target metrics (net thrust, TSFC, specific thrust, propulsive efficiency)

### 8.2 Partition Integrity

Critical: Validation and test partitions remain frozen throughout active learning. Only the training set expands. This ensures:
- No data leakage into model selection
- Fair comparison across strategies
- Valid uncertainty calibration

### 8.3 Comparison Protocol

All strategies start with:
- Identical initial training set (700 records)
- Identical frozen validation set (150 records)
- Identical frozen test set (150 records)
- Identical candidate pool (2000 LHS samples)
- Identical oracle budget (30 evaluations)
- Identical random seed (42)

---

## 9. Physical Applicability Classification

Oracle evaluations are classified:
- **Supported**: Physically valid, converged solution
- **Idealized**: Converged but with idealized assumptions (e.g., perfect expansion)
- **Unsupported**: Physically infeasible configuration (e.g., over-expanded nozzle at sea level)

Only "supported" records enter the training set. All attempts count toward oracle budget.

---

## 10. References

1. Settles, B. (2012). "Active Learning." *Synthesis Lectures on AI and ML*.
2. Rasmussen, C. E., & Williams, C. K. I. (2006). "Gaussian Processes for Machine Learning." MIT Press.
3. Seung, H. S., Opper, M., & Sompolinsky, H. (1992). "Query by Committee." *COLT*.
4. Kull, M., et al. (2017). "Beyond Temperature Scaling: Calibrating Regression Models." *UAI*.
5. Sacks, J., et al. (1989). "Design and Analysis of Computer Experiments." *Statistical Science*.