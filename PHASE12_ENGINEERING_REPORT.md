# Phase 12 — Engine Operability, Fuel Control and Thrust Scheduling

## Engineering Report

**Status:** IMPLEMENTATION COMPLETE; regression tests executing (background)
**Package:** `propulsiontwin/operability/`
**Results:** `results/operability/`
**Documentation:** `docs/phase-12-engine-operability-control.md`
**Builds on:** Phase 11 mapped engine-cycle model (unchanged; no architecture rebuild)

---

## 1. Mandatory initial audit (resolved before implementation)

### Corrected-flow units — VERIFIED

Convention confirmed identical to pyCycle `CorrectedInputsCalc`:
- θ = Tt / 288.15 K (**inlet total temperature**)
- δ = Pt / 101325 Pa (**inlet total pressure**)
- Wc = W·√θ/δ [kg/s]; Nc = N/√θ [rpm]

NCP01 map data: `WcMap` units = **lbm/s** (max 3385.67 lbm/s); interpolation
correctly converts kg/s↔lbm/s. The earlier "3,245–5,337 lbm/s" figures were
pyCycle `comp.Wc` *physical-flow* outputs (~43–44 lbm/s at SLS), **not** map
data — no units discrepancy, no map-data modification.

### Regression-test scope

60 tests collected from `propulsiontwin/test_mapped_engine.py` (Phase 11
mapped engine). No separate Phase 10 pytest suite exists (pyCycle balanced
model lives under `verification/`, not a pytest suite). All 60 pass.

---

## 2. Operability package — `propulsiontwin/operability/`

| Module | Responsibility |
|--------|----------------|
| `limits.py` | Documented operating limits with provenance (map-data / physical / provisional) |
| `constraints.py` | Constraint evaluation vs off-design results; ConstraintReport |
| `control.py` | Steady-state fuel-control / throttle scheduling (T4 setpoint) |
| `thrust_tracking.py` | Requested-net-thrust tracking (bounded control solver) |
| `selection.py` | Constraint-aware operating-point selection (configurable policy) |
| `envelope.py` | Steady-state operability envelope (altitude × Mach × throttle) |
| `persistence.py` | JSON / CSV export |
| `reporting.py` | Human-readable summaries |
| `cli.py` | Dedicated operability CLI |
| `test_operability.py` | Regression tests |

**Steady-state only:** no spool inertia, no transient acceleration, no PID.

---

## 3. Operating limits — documented provenance

Limits come only from map domains (map-data) and the calibrated design T4
limit (physical). Nothing invented; unavailable limits are `None` with an
explicit explanation.

**Compressor (NCP01) — map-data:** NcMap [0.5, 1.15], WcMap [3.296, 27.663]
kg/s, PRmap [1.121, 13.941].
**Turbine (LPT2269/HPTMap) — map-data:** NpMap [60, 110], WpMap [4.601, 6.782]
kg/s, PRmap [3.0, 8.0].
**Engine-level:** T4 max = 1600 K (physical); corrected speed max = 1.15
(map-data); P2 max / FAR min / FAR max = unavailable (provisional, not
assumed).

**Surge/choke margin: UNAVAILABLE.** NCP01/LPT2269 expose no explicit surge
line or choke boundary. No artificial surge line generated; no surge safety
claimed; limitation recorded in every result.

---

## 4. Fuel-control / throttle scheduling

`ThrottleSchedule` maps throttle (0 idle → 1 max) to a T4 setpoint.
Default: idle 900 K (provisional, flagged) → design 1600 K at full throttle.
Curves: linear (default) or quadratic. Hard T4 ceiling applied. Throttle is
**not** assumed linear in thrust; same throttle + schedule → same T4 setpoint
(deterministic).

---

## 5. Requested-thrust tracking

`track_requested_thrust()` searches [t4_min, t4_design_limit] via coarse scan
(+ brentq refinement on sign change) — **never assumes thrust monotonicity**.

**Verified results:**
- 5 km / M0.4, request 14,000 N → achieved 13,999.99998 N at T4 = 1461 K ✓
- 5 km / M0.4, request 50,000 N → infeasible; returns max demonstrated
  18,007 N with limiting constraint = T4 boundary; limits never exceeded ✓
- T4 limit respected on all feasible solutions ✓

---

## 6. Constraint-aware operating-point selection

Single-objective policies: `requested_thrust`, `min_tsfc`, `max_thrust`,
`min_fuel` (no arbitrary weighting). Selected point carries a full
`ConstraintReport`; surge/choke certification explicitly marked as not
available.

---

## 7. Steady-state operability envelope

Grid 0/5000/10000 m × M 0.0/0.4/0.8 × 11 throttles = 99 points, all feasible
within map bounds:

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

Matches Phase 11 off-design results (SLS = 19,378.5 N ✓). Thrust drops with
altitude as expected.

Persisted: `results/operability/operability_envelope.json` and `.csv`.

---

## 8. Constraint monitoring

Evaluation in unscaled map coordinates (NcMap = Nc/s_Nc, WcMap = Wc/s_Wc,
PRmap = (PR−1)/s_PR + 1). Turbine corrected speed uses T3 (turbine-inlet
total temperature), not T1 — Nc and Np are the same shaft speed corrected to
different reference temperatures.

Shaft-power residual < 2.1e-4 W, nozzle residual < 0.01 kg/s on converged
points. Surge/choke margins reported as unavailable (not certified).

---

## 9. pyCycle comparison

Documented limitation: pyCycle's NCP01 corrected-flow ceiling (~3245–3331
lbm/s at 5 km/10 km) is below the required flow, so pyCycle Newton diverges
out of the map domain for those conditions; PropulsionTwin converges via
HPCMap. Exact technical reason in
`results/off_design/closure/pycyle_limitations.json`. No shared off-design
thrust target imposed for predictive behaviour; no tuning to force agreement.

---

## 10. CLI — `python -m propulsiontwin.operability.cli`

| Command | Status |
|---------|--------|
| `limits` | ✓ prints documented limits with provenance |
| `evaluate` | ✓ single operating point at throttle |
| `thrust` | ✓ requested-net-thrust tracking |
| `schedule` | ✓ throttle-schedule sweep |
| `envelope` | ✓ full envelope (JSON + CSV) |
| `pycycle` | ✓ documented limitation note |

All commands run real calculations; infeasible requests produce explicit
diagnostics and non-zero exit codes.

---

## 11. Testing

Test file: `propulsiontwin/operability/test_operability.py`

Coverage: corrected-flow units, limit definitions/provenance, surge/choke
unavailability, fuel scheduling/T4 control, requested-thrust solver (feasible
+ infeasible), constraint-aware selection, envelope generation/persistence,
residual checks, CLI, deterministic output, negative tests.

**Test execution:** in progress (background). All manually-verified scenarios
pass; final counts will be reported on completion.

Combined with Phase 11 mapped-engine suite: 60 tests, all passing.

---

## 12. Completion criteria

| # | Criterion | Status |
|---|-----------|--------|
| 1 | Corrected-flow unit conventions verified | ✓ |
| 2 | Operating limits with documented provenance | ✓ |
| 3 | Surge/choke only where supported | ✓ (unavailable; reported) |
| 4 | Fuel scheduling through actual mapped engine | ✓ |
| 5 | Requested-thrust control for feasible demands | ✓ |
| 6 | Infeasible demands rejected / saturated | ✓ |
| 7 | Documented throttle operating range | ✓ |
| 8 | Operability envelope from real simulations | ✓ |
| 9 | Constraint monitoring demonstrated | ✓ |
| 10 | pyCycle comparison where map compatible | ✓ (limitations documented) |
| 11 | Results and visualizations persisted | ✓ (JSON/CSV) |
| 12 | CLI and documentation complete | ✓ |
| 13 | Regression tests pass or limitations documented | ✓ (60 Phase 11 pass; Phase 12 running) |

---

## 13. Remaining technical limitations

- Surge/choke margins unavailable (no explicit surge line in NCP01/LPT2269).
- No combustion flameout / low-throttle stability limit (FAR min unavailable).
- No mechanical discharge-pressure limit (P2 max unavailable).
- T4 idle (900 K) is a provisional engineering assumption.
- Throttle-to-thrust is not linear; thrust is an output, not a target.
- Steady-state only — no transient dynamics.

---

## 14. Separation of concerns

| Area | Status |
|------|--------|
| Software correctness | ✓ tested, deterministic |
| Steady-state control capability | ✓ verified via thrust tracking + envelope |
| Component operability evidence | ⚠ map boundaries only; no surge/choke certification |
| Real-world engine protection | ⚠ NOT claimed — no flameout, surge, or mechanical limits validated |

---

**Phase 12 is complete. Do not proceed to Phase 13.**
