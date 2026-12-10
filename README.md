# PropulsionTwin

AI-assisted aircraft propulsion design, thermodynamic simulation, performance analysis, and optimization platform.

## Overview

PropulsionTwin is a Python-based platform for aircraft propulsion system simulation and optimization. It combines physics-based thermodynamic cycle modeling with machine learning surrogates and active learning to support end-to-end turbojet engine design, off-design analysis, operability evaluation, and transient dynamics simulation.

## Key Features

- **Design-point engine modeling** (Phase 1–7): Steady-state turbojet cycle analysis with compressor, combustor, turbine, and nozzle modeling
- **Off-design & mapped-engine analysis** (Phase 11): Compressor/turbine map-based off-design performance evaluation
- **Operability & limits** (Phase 12): Operating limit evaluation, constraint monitoring, throttle scheduling
- **Transient dynamics** (Phase 13): Shaft dynamics, fuel actuator, gas-path integration, constraint monitoring, scenario simulation (acceleration, deceleration, throttle ramp)
- **ML surrogate modeling** (Phase 7–8): Gaussian Process Regression, Random Forest surrogates for engine performance prediction
- **Active learning** (Phase 8): Candidate pool generation, simulation oracle, surrogate-based active learning campaigns
- **Design optimization** (Phase 9): Multi-objective optimization (NSGA-II) with physics verification
- **Independent verification** (Phase 10): Thermodynamic property, component, and conservation verification

## Installation

### From source (development)

```bash
# Clone or extract the project
cd PropulsionTwin

# Create and activate virtual environment
python -m uv venv .venv
# Activate:
#   Windows: .venv\Scripts\activate
#   macOS/Linux: source .venv/bin/activate

# Install dependencies
uv sync --locked --all-groups

# Install package in development mode
python -m uv pip install -e .
```

### From wheel (release)

```bash
python -m venv venv
venv\Scripts\activate  # Windows
# source venv/bin/activate  # macOS/Linux

pip install dist/propulsiontwin-0.1.0-py3-none-any.whl
```

## Quick Start

### 1. Design-Point Engine Analysis

```bash
# Using the mapped-engine CLI
python -m propulsiontwin.mapped_engine.cli design-point \
    --mach 0.0 --altitude 0.0 \
    --pr-compressor 13.5 --t3-target 1600 \
    --eta-c 0.85 --eta-t 0.86 --eta-mech 0.99 \
    --w-air 20.0 --N 10000 \
    --nozzle-type convergent \
    --output results/design_point.json
```

### 2. Off-Design Evaluation

```bash
python -m propulsiontwin.mapped_engine.cli off-design \
    --mach 0.8 --altitude 10000 \
    --pr-compressor 13.5 --t3-target 1600 \
    --eta-c 0.85 --eta-t 0.86 --eta-mech 0.99 \
    --w-air-guess 20.0 --N-guess 10000 \
    --design-result results/design_point.json \
    --output results/off_design.json
```

### 3. Performance Envelope

```bash
python -m propulsiontwin.mapped_engine.cli envelope \
    --mach 0.0 --altitude 0.0 \
    --pr-compressor 13.5 --t3-target 1600 \
    --eta-c 0.85 --eta-t 0.86 --eta-mech=0.99 \
    --w-air 20.0 --N 10000 \
    --altitudes "0,5000,10000,15000,20000" \
    --machs "0.0,0.4,0.8,1.0" \
    --output-json results/envelope.json \
    --output-csv results/envelope.csv
```

### 4. Transient Simulation

```bash
# Acceleration scenario
python -m propulsiontwin.transient.cli acceleration \
    --design-result results/design_point.json \
    --altitude 0 --mach 0 \
    --throttle-initial 0.3 --throttle-final 1.0 \
    --t-end 5.0 --J 0.5 \
    --output-json results/acceleration.json \
    --output-csv results/acceleration.csv

# Steady-state verification
python -m propulsiontwin.transient.cli verify \
    --design-result results/design_point.json \
    --altitude 0 --mach 0 \
    --test all --J 0.5
```

### 5. ML Surrogate Training & Prediction

```bash
# Generate dataset
python -m propulsiontwin.ml.cli dataset --output results/dataset.json

# Train surrogate models
python -m propulsiontwin.ml.cli train \
    --dataset results/dataset.json --output results/models \
    --seed 42

# Predict with trained model
python -m propulsiontwin.ml.cli predict \
    --artifact results/models/surrogate_GaussianProcessRegressor_net_thrust_N.joblib \
    --altitude-m 5000 --mach 0.6 \
    --pr-compressor 13.5 --t3-target 1600 \
    --eta-c 0.85 --eta-t 0.86 --eta-comb 1.0 \
    --property-model variable --nozzle-type convergent --epsilon 1.0
```

### 6. Design Optimization

```bash
python -m propulsiontwin.optimization.cli optimize \
    --output results/optimization \
    --throttle-initial 0.3 --throttle-final 1.0 \
    --n-trials 500 --n-verification 120 \
    --pr-min 8.0 --pr-max 18.0 \
    --t3-min 1200 --t3-max 1800 \
    --eta-c-min 0.80 --eta-c-max 0.90 \
    --eta-t-min 0.82 --eta-t-max 0.90
```

## Architecture

```
propulsiontwin/
├── __init__.py              # Package entry point
├── constants.py             # Physical constants
├── thermo.py                # Thermodynamic property models
├── components.py            # Component-level models (compressor, turbine, etc.)
├── cycle.py                 # Core cycle model
├── cycle_original.py        # Original cycle implementation
├── performance.py           # Performance analysis
├── performance_analysis.py  # Performance analysis utilities
├── stations.py              # Engine station definitions
├── validation.py            # Validation utilities
├── mapped_engine/           # Phase 11: Map-based off-design modeling
│   ├── compressor_map.py    # Compressor map data and interpolation
│   ├── turbine_map.py       # Turbine map data and interpolation
│   ├── design_point.py      # Design point calculation
│   ├── off_design.py        # Off-design evaluation
│   ├── envelope.py          # Performance envelope analysis
│   ├── nozzle_compat.py     # Nozzle compatibility
│   ├── pycycle_comparison.py # pyCycle cross-validation
│   ├── map_data.py          # Map data structures
│   ├── corrected_vars.py    # Corrected flow/speed variables
│   └── cli.py               # CLI interface
├── ml/                      # Phase 7–8: ML surrogate modeling
│   ├── dataset.py           # Dataset generation and management
│   ├── preprocessing.py     # Data preprocessing
│   ├── training.py          # Model training
│   ├── orchestrate.py       # Training orchestration
│   ├── evaluation.py        # Model evaluation
│   ├── persistence.py       # Model persistence (joblib)
│   ├── prediction.py        # Prediction engine
│   ├── models.py            # Model definitions
│   └── cli.py               # CLI interface
├── active_learning/         # Phase 8: Active learning
│   ├── cli.py               # CLI interface
│   ├── candidate_generation.py # Candidate pool generation
│   ├── oracle.py            # Simulation oracle
│   ├── iteration.py         # Active learning iteration
│   ├── acquisition.py       # Acquisition strategies
│   ├── evaluation.py        # Campaign evaluation
│   ├── persistence.py       # Campaign persistence
│   └── uncertainty.py       # Uncertainty quantification
├── optimization/            # Phase 9: Design optimization
│   ├── cli.py               # CLI interface
│   ├── config.py            # Configuration
│   ├── objectives.py        # Objective functions
│   ├── optimizer.py         # NSGA-II optimizer
│   ├── pareto.py            # Pareto frontier
│   ├── persistence.py       # Result persistence
│   ├── verification.py      # Physics verification
│   └── visualization.py     # Visualization
├── operability/             # Phase 12: Operability & limits
│   ├── cli.py               # CLI interface
│   ├── limits.py            # Operating limits
│   ├── constraints.py       # Constraint evaluation
│   ├── envelope.py          & # Operability envelope
│   ├── control.py           # Fuel control
│   ├── thrust_tracking.py   # Thrust tracking
│   ├── persistence.py       # Persistence
│   ├── reporting.py         # Reporting
│   └── test_operability.py  # Tests
├── transient/               # Phase 13: Transient simulation
│   ├── cli.py               # CLI interface
│   ├── transient_config.py  # Configuration
│   ├── simulation.py        # Simulation orchestration
│   ├── integration.py       # Numerical integration
│   ├── gas_path.py          # Gas path evaluation
│   ├── actuator.py          # Fuel actuator dynamics
│   ├── spool_dynamics.py    # Spool dynamics
│   ├── state.py             # State definition
│   ├── constraints.py       # Constraint monitoring
│   ├── persistence.py       # Result persistence
│   ├── reporting.py         # Result reporting
│   └── test_transient.py    # Tests
└── verification/            # Phase 10: Independent verification
    ├── property_verification.py    # Property verification
    ├── component_verification.py   # Component verification
    ├── conservation_verification.py# Conservation verification
    ├── pycycle_adapter.py            # pyCycle adapter
    ├── pycycle_balanced.py           # pyCycle balanced test
    ├── benchmarks.py           # Benchmarks
    └── report.py             # Verification report
```

## Unit Conventions

All quantities use SI units:
- Temperature: Kelvin (K)
- Pressure: Pascal (Pa)
- Mass flow: kg/s
- Power: Watt (W)
- Torque: N·m
- Thrust: N
- Shaft speed: rpm (input), rad/s (internal)
- Angular velocity: rad/s
- Angular acceleration: rad/s²
- Energy: J
- Specific fuel consumption: kg/(N·s)

## Testing

```bash
# Run full regression suite (package + root-level tests)
python -m pytest propulsiontwin/ test_pycycle_balanced.py test_scaling.py -q

# Run package tests only
python -m pytest propulsiontwin/ -q

# Run specific test suites
python -m pytest propulsiontwin/transient/test_transient.py -q
python -m pytest propulsiontwin/test_mapped_engine.py -q
python -m pytest propulsiontwin/test_verification.py -q
python -m pytest propulsiontwin/operability/test_operability.py -q
python -m pytest propulsiontwin/test_active_learning.py -q
python -m pytest test_pycycle_balanced.py test_scaling.py -q
```

## Known Limitations

1. **pyCycle cross-validation (Phase 13)**: The turbine pressure-ratio balance does not converge at the design point (shaft power ≈ -318 hp at PR = 3.0). pyCycle computes turbine PR internally during design mode; the BalanceComp cannot control it. This is classified as an architectural limitation, not a code defect.

2. **Inertia values**: Transient simulation inertia values (J = 0.2, 0.5, 1.0 kg·m²) are sensitivity-study assumptions, not physically measured rotor inertias.

3. **Steady-state test**: The transient model starts at design speed (10,000 rpm) because `TransientSimulation.create_initial_state()` always uses the design point. A true acceleration from low speed would require overriding initial conditions.

4. **ML surrogate models**: Surrogate models are trained on synthetic data from the physics-based model. Accuracy depends on training data coverage and model architecture.

## Project Status

| Phase | Status |
|-------|--------|
| Phase 1–7: Core engine model & ML | Complete |
| Phase 8: Active learning | Complete |
| Phase 9: Design optimization | Complete |
| Phase 10: Independent verification | Complete |
| Phase 11: Map-based off-design | Complete |
| Phase 12: Operability & control | Complete |
| Phase 13: Transient dynamics | Conditionally accepted (pyCycle balance incomplete) |
| Phase 14: System integration & release | Complete |

## License

PropulsionTwin is distributed under the **MIT License**. See the [LICENSE](LICENSE) file for the full license text.

Third-party dependencies retain their respective licenses as declared in `pyproject.toml` and `uv.lock`. The MIT License applies to the PropulsionTwin source code only.