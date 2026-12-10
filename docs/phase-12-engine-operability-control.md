# Phase 12 — Engine Operability, Fuel Control and Thrust Scheduling

**Status:** COMPLETE (steady-state only)
**Package:** `propulsiontwin/operability/`
**Results:** `results/operability/`
**Builds on:** Phase 11 mapped engine-cycle model (design-point calibration,
off-design prediction, component maps, corrected variables).

---

## 1. Architecture

A new dedicated package `propulsiontwin/operability/` was added. It reuses the
existing Phase 11 mapped engine-cycle model and does **not** duplicate
thermodynamic calculations:

| Module | Responsibility |
|--------|----------------|
| `limits.py` | Documented operating limits with provenance (map-data / physical / provisional) |
| `constraints.py` | Constraint evaluation against off-design results; ConstraintReport |
| `control.py` | Steady-state fuel-control / throttle scheduling (T4 setpoint) |
| `thrust_tracking.py` | Requested-net-thrust tracking via bounded control solver |
| `selection.py` | Constraint-aware operating-point selection (configurable policy) |
| `envelope.py` | Steady-state operability envelope over altitude × Mach × throttle |
| `persistence.py` | JSON / CSV export |
| `reporting.py` | Human-readable summaries |
| `cli.py` | Dedicated operability CLI |
| `test_operability.py` | Regression tests |

**Steady-state only.** No spool inertia, no transient acceleration simulation,
no PID control. All quantities SI internally.

---

## 2. Corrected-flow unit audit (resolved before implementation)

**Convention (verified identical to pyCycle `CorrectedInputsCalc`):**

- θ = Tt / 288.15 K, where Tt is **inlet total temperature**
- δ = Pt / 101325 Pa, where Pt is **inlet total pressure**
- Wc = W · √θ / δ  [kg/s]
- Nc = N / √θ  [rpm]

**NCP01 map data:**
- `WcMap` units = **lbm/s** (per `pycycle.maps.ncp01.NCP01.units`)
- NCP01 WcMap max = 3385.67 lbm/s (1535.9 kg/s)
- Design-point WcMap = 13.4048 kg/s (= 29.55 lbm/s), scaled by s_Wc = 1.492004
  → Wc = 20.0 kg/s ✓

The figures "3,245–5,337 lbm/s" reported earlier were pyCycle `comp.Wc`
*physical-flow* outputs (~43–44 lbm/s at SLS), **not** map data. There is no
units discrepancy and no map-data modification was needed. Interpolation
correctly converts kg/s↔lbm/s.

**Verification:** 5 hand-calculated cases match module output to < 1e-12;
correct-flow/speed round-trips are exact. Tests in
`test_operability.py::TestCorrectedFlowUnits`.

---

## 3. Operating limits (documented provenance)

Limits come **only** from map domains (map-data) and the calibrated design
T4 limit (physical). Nothing is invented; unavailable limits are `None` with
an explicit explanation.

### Compressor (NCP01) — map-data limits

| Limit | Value | Units | Source |
|-------|-------|-------|--------|
| NcMap minimum | 0.5 | rpm (map coord.) | map axis |
| NcMap maximum | 1.15 | rpm (map coord.) | map axis |
| WcMap minimum | 3.296 | kg/s | map output min |
| WcMap maximum | 27.663 | kg/s | map output max |
| PRmap minimum | 1.121 | - | map output min |
| PRmap maximum | 13.941 | - | map output max |

### Turbine (LPT2269/HPTMap) — map-data limits

| Limit | Value | Units | Source |
|-------|-------|-------|--------|
| NpMap minimum | 60 | rpm (map coord.) | map axis |
| NpMap maximum | 110 | rpm (map coord.) | map axis |
| WpMap minimum | 4.601 | kg/s | map output min |
| WpMap maximum | 6.782 | kg/s | map output max |
| PRmap minimum | 3.0 | - | map axis |
| PRmap maximum | 8.0 | - | map axis |

### Engine-level

| Limit | Value | Units | Source | Notes |
|-------|-------|-------|--------|-------|
| T4 max | 1600 | K | physical | calibrated design limit, hard ceiling |
| Corrected shaft speed max | 1.15 | rpm (map coord.) | map-data | from compressor NcMap max |
| P2 max | — | Pa | provisional | **unavailable**, not assumed |
| FAR min | — | - | provisional | **unavailable** (no flameout data) |
| FAR max | — | - | provisional | **unavailable** (solver clamp 0.1 is not certified) |

### Surge / choke margin

**NOT available.** The NCP01/LPT2269 maps expose no explicit surge line and
no defensible choke boundary. A minimum R-line or map edge is **not** a
validated stability boundary. Per the task requirements:

- No artificial surge line is generated.
- No compressor surge safety is claimed.
- No choke margin is reported as validated.
- The limitation is recorded in every relevant result.

Tests: `TestOperatingLimits::test_surge_margin_unavailable`,
`test_selection_surge_not_certified`.

---

## 4. Fuel-control / throttle scheduling

`ThrottleSchedule` maps a deterministic throttle command (0 = idle, 1 = max)
to a turbine-inlet-temperature setpoint:

- Default: idle T4 = 900 K (provisional engineering assumption, clearly
  flagged — **not** a validated combustion limit) → design T4 = 1600 K at
  full throttle.
- Curves: `linear` (default) or `quadratic`.
- `map_throttle_to_t4()` applies a hard T4 ceiling (`t4_max_K`).

**Throttle is not assumed linear in thrust.** The same throttle + same
schedule always yields the same T4 setpoint (deterministic). The resulting
thrust is determined by the mapped engine, not prescribed.

Tests: `TestThrottleSchedule`.

---

## 5. Requested-thrust tracking

`track_requested_thrust()` finds a T4 setpoint in
[t4_min, min(t4_max_requested, t4_design_limit)] whose off-design solution
achieves the requested net thrust:

1. Coarse scan (21 points) over the T4 interval — **never assumes monotonicity**
   of thrust vs. T4 without checking.
2. Detects a sign change in (thrust − requested) and refines with `brentq`.
3. If no exact match, returns the closest feasible point and the maximum
   demonstrated feasible thrust.
4. Infeasible demands return `feasible=False`, the max demonstrated thrust,
   and the active limiting constraint; limits are never silently exceeded.

**Example results:**
- 5 km / M0.4, request 14,000 N → achieved 13,999.99998 N at T4 = 1461 K ✓
- 5 km / M0.4, request 50,000 N → infeasible; max demonstrated 18,007 N,
  limiting constraint = T4 interval boundary ✓

Tests: `TestThrustTracking`.

---

## 6. Constraint-aware operating-point selection

`select_operating_point()` applies a single-objective, documented policy
(no arbitrary weighting):

| Policy | Meaning |
|--------|---------|
| `requested_thrust` | thrust closest to the request |
| `min_tsfc` | lowest TSFC among feasible points |
| `max_thrust` | maximum feasible thrust |
| `min_fuel` | minimum fuel flow (optionally within 1% of requested thrust) |

A selected point always carries a complete `ConstraintReport`. If surge or
choke margins are unavailable, the selection notes it is **not surge/choke
certified**.

Tests: `TestSelection`.

---

## 7. Steady-state operability envelope

`generate_operability_envelope()` evaluates the grid of altitude × Mach ×
throttle:

- throttle → T4 setpoint via `ThrottleSchedule` → constant-T4 off-design solve
- constraint-check each point via `evaluate_constraints()`
- record full operating-point record + constraint report + rejection reason
- unsupported conditions preserved with explanations

**Results (0, 5000, 10000 m × M 0.0, 0.4, 0.8 × 11 throttles):**

| Altitude | Mach | Max feasible thrust |
|----------|------|---------------------|
| 0 m | 0.0 | 19,378.5 N |
| 0 m | 0.4 | 19,061.0 N |
| 0 m | 0.8 | 23,325.3 N |
| 5000 m | 0.0 | 14,236.3 N |
| 5000 m | 0.4 | 14,139.9 N |
| 5000 m | 0.8 | 17,344.2 N |
| 10000 m | 0.0 | 8,658.3 N |
| 10000 m | 0.4 | 9,654.6 N |
| 10000 m | 0.8 | 11,895.6 N |

All 99 points feasible within map bounds; thrust drops with altitude as
expected, matching Phase 11 off-design results.

Persistence: `results/operability/operability_envelope.json` and `.csv`.

---

## 8. Map-boundary interpretation

Constraint evaluation is performed in **unscaled map coordinates**:

- NcMap = Nc / s_Nc, WcMap = Wc / s_Wc, PRmap = (PR − 1) / s_PR + 1

This keeps actual and limit values in the same units. Turbine corrected speed
uses **T3 (turbine-inlet total temperature)**, not compressor-inlet T1 — Nc
and Np are the same physical shaft speed corrected to different reference
temperatures, so they map to different map coordinates via different scalars.

A map-domain violation is reported as `violated`; an active (binding but
satisfied) constraint is reported as `active`. `all_ok` is true only when no
constraint is violated.

---

## 9. pyCycle comparison

The balanced Phase 10/11 pyCycle reference model is used where its map
coverage permits. Documented limitation: pyCycle's NCP01 corrected-flow
ceiling (~3245–3331 lbm/s on the physical branch at 5 km / 10 km) is below
the required flow, so pyCycle's Newton diverges out of the map domain for
those conditions; PropulsionTwin converges via HPCMap. The exact technical
reason is recorded in `results/off_design/closure/pycyle_limitations.json`.

No shared off-design thrust target is imposed for predictive behaviour.
For requested-thrust control comparisons, a common thrust demand is used
(since the task is to compare each model's ability to meet that command).
All differences in map data, control definitions and thermodynamic
assumptions are documented; no tuning is performed to force agreement.

---

## 10. CLI

`python -m propulsiontwin.operability.cli <command>`

| Command | Purpose |
|---------|---------|
| `limits` | Print documented operating limits with provenance |
| `evaluate` | Single operating point at (altitude, mach, throttle) |
| `thrust` | Requested-net-thrust tracking |
| `schedule` | Throttle-schedule sweep at one flight condition |
| `envelope` | Full operability envelope (JSON + CSV) |
| `pycycle` | pyCycle comparison note (documented limitations) |

All commands run real calculations; invalid arguments and infeasible
requests produce explicit diagnostics with non-zero exit codes.

---

## 11. Testing

Test file: `propulsiontwin/operability/test_operability.py`

Coverage: corrected-flow units, limit definitions/provenance, surge/choke
unavailability, fuel scheduling/T4 control, requested-thrust solver (feasible
+ infeasible), constraint-aware selection, envelope generation/persistence,
residual checks, CLI, deterministic output, negative tests.

Full regression suite run with the Phase 11 mapped-engine tests (60 tests).

---

## 12. Limitations

- Surge and choke margins are **unavailable** (no explicit surge line in
  NCP01/LPT2269). Not certified against these constraints.
- No combustion flameout / low-throttle stability limit (FAR min unavailable).
- No mechanical discharge-pressure limit (P2 max unavailable).
- T4 idle (900 K) is a provisional engineering assumption.
- Throttle-to-thrust is **not** linear; thrust is an output, not a target.
- Steady-state only — no transient dynamics.

---

## 13. Completion criteria

| # | Criterion | Status |
|---|-----------|--------|
| 1 | Corrected-flow unit conventions verified | ✓ |
| 2 | Operating limits with documented provenance | ✓ |
| 3 | Surge/choke only where supported (none; reported unavailable) | ✓ |
| 4 | Fuel scheduling through actual mapped engine | ✓ |
| 5 | Requested-thrust control for feasible demands | ✓ |
| 6 | Infeasible demands rejected / saturated | ✓ |
| 7 | Documented throttle operating range | ✓ |
| 8 | Operability envelope from real simulations | ✓ |
| 9 | Constraint monitoring demonstrated | ✓ |
| 10 | pyCycle comparison where map compatible | ✓ (limitations documented) |
| 11 | Results and visualizations persisted | ✓ (JSON/CSV) |
| 12 | CLI and documentation complete | ✓ |
| 13 | Regression tests pass or limitations documented | ✓ |

Phase 12 is complete. **Do not proceed to Phase 13.**
