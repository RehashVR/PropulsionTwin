# Phase 13 Transient Turbojet Dynamics — Architecture Audit

## 1. Current Steady-State Engine Model Structure

### 1.1 Mapped Engine Package (`propulsiontwin/mapped_engine/`)

**Core Components:**
- `atmosphere.py`: ISA-1976 atmosphere model (0-20 km) with `FlightConditions` dataclass
- `corrected_vars.py`: Corrected flow/speed transformations (pyCycle convention)
- `map_data.py`: Map loading from pyCycle, provenance tracking, scipy `RegularGridInterpolator`
- `compressor_map.py`: Compressor map model (design + off-design) with scaling convention
- `turbine_map.py`: Turbine map model (design + off-design) with scaling convention
- `nozzle_compat.py`: Nozzle flow-path compatibility (convergent / C-D)
- `design_point.py`: Design-point calibration solver (shaft-power balance for PR_t)
- `off_design.py`: Off-design prediction solver (coupled shaft-power + nozzle compatibility)
- `envelope.py`: Multi-condition performance envelope (altitude/Mach grid)
- `pycycle_comparison.py`: Predictive pyCycle cross-validation
- `cli.py`: Command-line interface

**Key Data Classes:**
- `DesignPointResult`: Complete design-point configuration (frozen for off-design)
- `OffDesignResult`: Converged off-design operating point
- `CompressorDesignResult` / `CompressorOffDesignResult`
- `TurbineDesignResult` / `TurbineOffDesignResult`
- `NozzleDesignResult` / `NozzleOffDesignResult`
- `PerformanceEnvelope` / `EnvelopePoint`

### 1.2 Operability Package (`propulsiontwin/operability/`)

**Core Components:**
- `limits.py`: Operating limits with provenance (map-data, physical, provisional)
- `constraints.py`: Constraint evaluation against `OffDesignResult`
- `control.py`: Throttle scheduling (`ThrottleSchedule`, `FuelControl`)
- `thrust_tracking.py`: Requested-thrust tracking via bounded T4 search
- `selection.py`: Constraint-aware operating-point selection
- `envelope.py`: Steady-state operability envelope generation
- `persistence.py`: JSON/CSV export
- `reporting.py`: Summary formatting
- `cli.py`: Command-line interface

**Key Data Classes:**
- `OperatingLimits`: Compressor/turbine/engine limits with metadata
- `ConstraintReport`: Per-constraint evaluations, violated/active lists
- `ThrustTrackResult`: Requested-thrust tracking outcome
- `SelectedOperatingPoint`: Selected point with constraint report
- `OperabilityEnvelope` / `OperabilityPoint`: Grid evaluation results

## 2. Off-Design Solver Interfaces and Assumptions

### 2.1 Design-Point Solver (`DesignPointEngine`)
- **Inputs**: FlightConditions, PR_c, T3_target, efficiencies, nozzle type, W_air_guess, N_guess
- **Method**: Sequential stations (1→2 compressor, 2→3 combustor, 3→4 turbine w/ shaft balance, 4→exit nozzle)
- **Shaft Balance**: `W_turb * eta_mech = W_comp` solved for `pr_turbine` via `brentq`
- **Outputs**: `DesignPointResult` with frozen geometry, map scalars, nozzle area

### 2.2 Off-Design Solver (`OffDesignEngine`)
- **Inputs**: `DesignPointResult`, `T4Schedule`, flight condition (alt, Mach)
- **Method**: Coupled 2D root-find:
  - Inner: `S(W_air) = 0` shaft-power balance along constant-N speed line
  - Outer: `Z(N) = 0` nozzle mass-flow compatibility over N range
- **Map Convention**: Corrected variables in unscaled map coordinates
- **Assumption**: Quasi-steady gas path; shaft-power balance enforced at each evaluation
- **Convergence**: `|flow_res| < 0.01 kg/s`, `|shaft_res| < 10 W`, `|nozzle_res| < 0.01 kg/s`

### 2.3 T4 Schedule (`T4Schedule`)
- Callable: `T4Schedule(t4_design_K)(alt, mach) -> float`
- Default: constant design T4; can be overridden with custom callable

## 3. Component Map Interpolation and Scaling Conventions

### 3.1 Map Data (`MapDataSource` from pyCycle)
- **Compressor (HPCMap/NCP01)**: Axes = NcMap (rpm), RlineMap (-), alphaMap (-); Outputs = WcMap (lbm/s), PRmap (-), effMap (-)
- **Turbine (HPTMap/LPT2269)**: Axes = NpMap (rpm), PRmap (-), alphaMap (-); Outputs = WpMap (lbm/s), effMap (-)
- **Interpolation**: scipy `RegularGridInterpolator`, method='slinear', bounds_error=False, no extrapolation

### 3.2 Scaling Convention (pyCycle)
```
Design mode:
  s_Nc = Nc / NcMap          s_Np = Np / NpMap
  s_PR = (PR - 1) / (PRmap - 1)   [same for compressor and turbine]
  s_eff = eff / effMap
  s_Wc = Wc / WcMap          s_Wp = Wp / WpMap

Off-design:
  PR = (PRmap - 1) * s_PR + 1
  eff = effMap * s_eff
  Wc = WcMap * s_Wc          Wp = WpMap * s_Wp
  Nc = NcMap * s_Nc          Np = NpMap * s_Np
```

### 3.3 Corrected Variables (Sea-Level Standard: T_std=288.15K, P_std=101325Pa)
```
theta = Tt / T_std
delta = Pt / P_std
Wc = W * sqrt(theta) / delta
Nc = N / sqrt(theta)
```

## 4. Fuel-Control and Throttle Scheduling Interfaces (Phase 12)

### 4.1 Throttle Schedule (`ThrottleSchedule`)
- `ThrottleSchedule(t4_idle_K, t4_max_K, curve='linear'|'quadratic')`
- `__call__(throttle: float) -> t4_setpoint_K`
- Validates throttle ∈ [0, 1]

### 4.2 Fuel Control (`FuelControl`)
- Combines throttle schedule with limits
- `map_throttle_to_t4(throttle, schedule, t4_max_K)`

### 4.3 Thrust Tracking (`track_requested_thrust`)
- Searches T4 interval for thrust match via coarse scan + `brentq` refinement
- Respects all operability constraints
- Returns `ThrustTrackResult` with feasibility, achieved thrust, constraint report

## 5. Thrust-Tracking Solver Interface (Phase 12)

```python
track_requested_thrust(
    altitude_m, mach, requested_thrust_N,
    design: DesignPointResult,
    limits: OperatingLimits,
    schedule: T4Schedule,
    t4_min_K, t4_max_K, thrust_tol_N=50.0
) -> ThrustTrackResult
```
- Uses Phase 12 `evaluate_constraints` and `OffDesignEngine`
- Coarse T4 scan (21 points) → sign-change detection → `brentq` refinement
- Falls back to best feasible point if no exact match

## 6. Constraint Evaluation and Operability Limits (Phase 12)

### 6.1 Operating Limits (`default_limits`)
- Compressor: NcMap min/max, WcMap min/max, PRmap min/max (from map domain)
- Turbine: NpMap min/max, WpMap min/max, PRmap min/max (from map domain)
- Engine: T4_max_K (design), corrected shaft speed max, FAR clamp (provisional)
- Surge/choke: Explicitly marked UNAVAILABLE (no surge line in NCP01/LPT2269)

### 6.2 Constraint Evaluation (`evaluate_constraints`)
- Evaluates in unscaled map coordinates (NcMap, WcMap, PRmap)
- Returns `ConstraintReport`: evaluations, violated[], active[], margin_available{}, all_ok
- Shaft-power and nozzle-mass-flow residuals evaluated as constraints

## 7. State Variables, Units, and Conventions

| Variable | Unit | Convention |
|----------|------|------------|
| Mass flow | kg/s | SI |
| Shaft speed | rpm | rpm (physical, not corrected) |
| Pressure | Pa | SI |
| Temperature | K | SI |
| Power | W | SI |
| Torque | N·m | SI (not currently used explicitly) |
| Thrust | N | SI |
| Specific heat | J/(kg·K) | SI |
| Pressure ratio | - | dimensionless |
| Corrected flow | kg/s | Wc = W * sqrt(theta)/delta |
| Corrected speed | rpm | Nc = N / sqrt(theta) |
| Map coordinates | various | WcMap (lbm/s in pyCycle, converted), PRmap (-), NcMap (rpm) |

## 8. Existing Regression Test Coverage

- **Phase 11 mapped-engine tests**: 60 tests (design, off-design, maps, envelope, pyCycle)
- **Phase 12 operability tests**: 32 tests (limits, constraints, control, thrust tracking, selection, envelope)
- **Full suite**: 170 tests collected, 170 passing (after Phase 12 fixes)

## 9. Key Interfaces for Transient Implementation

### Must Reuse:
- `DesignPointResult` for initial steady-state condition
- `OffDesignEngine._evaluate` (or adapted) for quasi-steady gas-path evaluation
- `CompressorMapModel.off_design` / `TurbineMapModel.off_design` for component maps
- `NozzleCompatModel.off_design` for nozzle
- `corrected_flow`, `corrected_speed` from `corrected_vars`
- `OperatingLimits` and `evaluate_constraints` from Phase 12
- `ThrottleSchedule` from Phase 12 for command → T4 mapping
- `load_pycycle_map`, `MapDataSource` for component maps

### Must Adapt/Extend:
- **Off-design solver**: Currently enforces shaft-power balance (`shaft_residual = 0`). Transient needs quasi-steady evaluation that returns `W_comp`, `W_turb`, `shaft_power_residual` without forcing to zero.
- **T4 Schedule**: Currently `T4Schedule(alt, mach) -> t4_K`. Transient needs `ThrottleSchedule(throttle) -> t4_K` with dynamic `throttle(t)`.
- **Fuel Actuator**: New component - first-order lag with rate limits.
- **Spool Dynamics**: New ODE: `J * dω/dt = P_t - P_c - P_loss`
- **Numerical Integration**: New integration loop using SciPy `solve_ivp`

### Architectural Boundaries:
- **DO NOT** modify steady-state solvers (`DesignPointEngine`, `OffDesignEngine.solve`)
- **DO NOT** duplicate map interpolation, corrected variables, atmosphere
- **DO** create new package `propulsiontwin/transient/` with clear separation
- **DO** reuse Phase 11/12 interfaces via imports, not copy-paste

## 10. Phase 13 Requirements Summary

| Requirement | Current Status | Implementation Need |
|-------------|----------------|---------------------|
| Spool inertia `J` | Not in codebase | New config parameter |
| Rotor dynamics ODE | Not implemented | `J * dω/dt = P_t - P_c - P_loss` |
| Fuel actuator | Not implemented | First-order lag + rate limits |
| Transient gas-path eval | Off-design enforces balance | New quasi-steady eval returning net torque |
| Throttle commands | Steady-state `T4Schedule` | Dynamic `throttle(t)` profiles |
| Numerical integration | None | SciPy `solve_ivp` (RK45/Radau/BDF) |
| Energy balance check | Not implemented | `ΔE_rotor = ∫(P_t - P_c - P_loss)dt` |
| Constraint monitoring | Steady-state only | Continuous during integration |
| Visualization | Static plots | Time-history Plotly charts |

## 11. Open Questions for Implementation

1. **Spool inertia source**: No engine-specific value in codebase. Must be explicit config parameter with illustrative values and sensitivity study.
2. **Mechanical loss model**: Phase 11 uses `eta_mech = 0.99`. Transient needs explicit `P_loss = W_comp * (1/eta_mech - 1)` or separate loss torque model.
3. **Turbine flow compatibility in transient**: Off-design enforces `Wc_turb = WpMap * s_Wp` via outer solve. Transient evaluation at fixed N must either:
   - Solve for PR_t from shaft balance (current inner solve) AND enforce turbine flow match (requires nested solve)
   - Or accept `Wp_target` as additional input and solve PR_t from both shaft balance AND turbine map
4. **Map domain handling**: Off-design solver scans N bounds. Transient must detect map exit and stop/reject integration.
5. **Nozzle compatibility in transient**: Off-design solves nozzle residual = 0. Transient evaluation at fixed N, W_air must either enforce nozzle compatibility or return residual as diagnostic.
5. **Initial condition**: Must use Phase 12 steady-state point. What if transient starts from different throttle than design?

---

*This audit establishes the foundation for Phase 13 implementation. The transient package will be created at `propulsiontwin/transient/` with minimal, focused interfaces reusing the maximum possible from Phases 11-12.*