"""Machine-learning surrogate modelling package for aerospace propulsion.

This package provides a reusable surrogate-modelling framework that learns
the relationship between aerospace propulsion operating conditions, engine
design parameters, and thermodynamic performance outputs.

The surrogate approximates the existing physics-based ``TurbojetCycle``
simulation; the original thermodynamic solver remains the authoritative
reference and is never replaced.

Modules
-------
dataset
    Reproducible Design-of-Experiments dataset generation, simulation
    execution, and physical-validity filtering.
preprocessing
    Feature scaling, train/validation/test partitioning, and leakage-safe
    preprocessing pipelines.
models
    Surrogate model definitions (DummyRegressor, Ridge, RandomForest,
    ExtraTrees, HistGradientBoosting, GaussianProcess).
training
    Model training, hyperparameter-free comparison, and selection.
evaluation
    Metrics (MAE, RMSE, R-squared, NRMSE, max abs error) and diagnostic
    plots.
prediction
    Reusable prediction interface with domain and physical-applicability
    checks.
persistence
    Joblib-based model save/load with metadata and schema validation.
"""

__version__ = "0.1.0"
