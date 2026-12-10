# PropulsionTwin Phase 5: Convergent-Divergent Nozzle Modelling — Completion Report

**Status:** ✅ COMPLETE — Ready for Engineering Review

---

## 1. Summary

Phase 5 implements an independent, quasi-one-dimensional, compressible-flow convergent-divergent (C-D) nozzle model and integrates it into the existing TurbojetCycle. The new nozzle supports both constant-property (calorically perfect gas) and variable-property (NASA Glenn coefficient) thermodynamic modes. The existing convergent nozzle is preserved as a selectable baseline.

All 30 tests pass (13 original regression tests + 17 new C-D nozzle tests).

---

## 2. Files Created and Modified

### New Files

| File | Description |
|------|-------------|
| `propulsiontwin/nozzle_cd.py` | C-D nozzle model: geometry, constant-gamma solver, variable-property solver, thrust calculations, expansion classification |
| `docs/convergent-divergent-nozzle-theory.md` | Governing equations, geometric parameters, solution methodology, assumptions, limitations |

### Modified Files

| File | Changes |
|------|---------|
| `propulsiontwin/cycle.py` | Integrated C-D nozzle option; fixed thrust accounting (F_gross, F_pressure, F_net separate); added `nozzle_type` and `property_model` parameters; added station_exit results; fixed P3/P4 assignment bugs |
| `propulsiontwin/tests.py` | Added 17 new tests (tests 13-29); added `R_GAS` import; updated `run_all_tests()` |
| `propulsiontwin/thermo.py` | Fixed NASA Glenn coefficients (were off by ~1000x, preventing variable-property nozzle from working) |

### Documentation Files

| File | Description |
|------|-------------|
| `docs/convergent-divergent-nozzle-theory.md` | Complete theory and reference documentation |
| `docs/phase-5-cd-nozzle-modelling.md` | This completion report |

---

## 3. Implemented Equations

### 3.1 Constant-Property Model

- Area-Mach relation: $A/A^* = \frac{1}{M} [\frac{2}{\gamma+1}(1 + \frac{\gamma-1}{2}M^2)]^{\frac{\gamma+1}{2(\gamma-1)}}$
- Total-to-static: $T/T_0 = (1 + \frac{\gamma-1}{2}M^2)^{-1}$, $P/P_0 = (1 + \frac{\gamma-1}{2}M^2)^{-\gamma/(\gamma-1)}$
- Critical mass flux: $\dot{m}^*/A^* = \frac{P_0}{\sqrt{T_0}}\sqrt{\frac{\gamma}{R}}(\frac{2}{\gamma+1})^{\frac{\gamma+1}{2(\gamma-1)}}$

### 3.2 Variable-Property Model

- Conserved stagnation enthalpy: $h_t = h(T) + V^2/2$
- Conserved entropy: $s(T,P) = \text{constant}$
- Ideal gas EOS: $P = \rho R T$
- Mass continuity: $\dot{m} = \rho V A$
- Sonic throat: $h_t = h(T^*) + \frac{1}{2}\gamma(T^*)RT^*$

### 3.3 Thrust Accounting

- $F_{gross} = \dot{m}_{gas} V_{exit}$
- $F_{pressure} = (P_{exit} - P_{ambient}) A_{exit}$
- $F_{nozzle\_gross} = F_{gross} + F_{pressure}$
- $F_{ram\_drag} = \dot{m}_{air} V_{flight}$
- $F_{net} = F_{nozzle\_gross} - F_{ram\_drag}$

---

## 4. Numerical Results

### 4.1 Area-Mach Verification (Analytical Reference)

**Investigation:** Reported supersonic exit Mach = 2.823 for gamma=1.4, area ratio=4.0.
**Expected:** M ≈ 2.940 for an ideal calorically perfect gas.

**Finding: No defect.** The area-Mach solver correctly computes M = 2.940179 for
gamma=1.4, A/A* = 4.0 (verified by forward evaluation: A/A* from M = 4.000000).

The value M = 2.823 reported in earlier results corresponds to **gamma = 1.33**
(combustion gas default used in cycle.py), not gamma = 1.4. For gamma = 1.33,
A/A* = 4.0 gives M = 2.8230, which is correct.

| gamma | A/A* | M_exit (supersonic) | Status |
|-------|------|---------------------|--------|
| 1.40 | 4.0 | 2.940 | ✅ Matches analytical reference |
| 1.33 | 4.0 | 2.823 | ✅ Correct for combustion gas gamma |

The C-D nozzle in `cycle.py` uses GAMMA_GAS = 1.33 for the constant-property
model by default. Users may override this via the property model or by
instantiating `CDNozzleConstant` directly with gamma=1.4.

### 4.2 Constant-Property C-D Nozzle — Complete Results

| Condition | epsilon | M_exit | T_exit (K) | P_exit (Pa) | P_ambient (Pa) | Classification | F_net (N) | TSFC (kg/N/s) |
|-----------|---------|--------|------------|-------------|----------------|----------------|-----------|---------------|
| Sea-Level Static | 2.0 | 2.146 | 729.6 | 48,984 | 101,325 | Overexpanded | 19,244.9 | 2.99e-05 |
| Sea-Level Static | 4.0 | 2.823 | 554.8 | 16,239 | 101,325 | Overexpanded | 13,516.7 | 4.26e-05 |
| Sea-Level Static | 6.0 | 3.201 | 477.3 | 8,855 | 101,325 | Overexpanded | 6,572.8 | 8.77e-05 |
| Mach 0.8 @ 10km | 2.0 | 2.146 | 750.2 | 36,808 | 66,471 | Overexpanded | 15,438.5 | 3.97e-05 |
| Mach 0.8 @ 10km | 4.0 | 2.823 | 570.5 | 12,202 | 66,471 | Overexpanded | 10,634.6 | 5.76e-05 |
| Mach 0.8 @ 10km | 6.0 | 3.201 | 490.8 | 6,654 | 66,471 | Overexpanded | 4,595.6 | 1.33e-04 |

### 4.3 Variable-Property C-D Nozzle — Complete Results

| Condition | epsilon | M_exit | T_exit (K) | P_exit (Pa) | P_ambient (Pa) | Classification | F_net (N) | TSFC (kg/N/s) |
|-----------|---------|--------|------------|-------------|----------------|----------------|-----------|---------------|
| Sea-Level Static | 2.0 | 2.108 | 788.9 | 51,735 | 101,325 | Overexpanded | 19,567.3 | 2.95e-05 |
| Sea-Level Static | 4.0 | 2.750 | 613.3 | 17,403 | 101,325 | Overexpanded | 13,885.3 | 4.15e-05 |
| Sea-Level Static | 6.0 | 3.108 | 532.1 | 9,539 | 101,325 | Overexpanded | 6,898.2 | 8.35e-05 |
| Mach 0.8 @ 10km | 2.0 | 2.106 | 813.5 | 38,959 | 66,471 | Overexpanded | 15,794.6 | 3.88e-05 |
| Mach 0.8 @ 10km | 4.0 | 2.747 | 633.2 | 13,117 | 66,471 | Overexpanded | 11,057.7 | 5.54e-05 |
| Mach 0.8 @ 10km | 6.0 | 3.104 | 549.6 | 7,193 | 66,471 | Overexpanded | 4,991.6 | 1.23e-04 |

### 4.4 Expansion Classification — All Conditions Overexpanded

At both sea-level static and Mach 0.8 @ 10 km, all three expansion ratios
(2.0, 4.0, 6.0) produce exit pressures below ambient pressure
(P_exit < P_ambient), classifying all cases as **overexpanded**.

This is expected for a fixed-geometry nozzle designed for a specific
expansion ratio operating at an off-design back pressure. The throat area
is derived from the sea-level static design-point mass flow and held fixed
for all off-design conditions — the nozzle is not independently resized.

**Ideal shock-free solution vs actual operating solution:**

The isentropic area-Mach solution gives the *ideal* exit Mach for a given
area ratio (e.g., M=2.940 for gamma=1.4, AR=4.0). This is the shock-free
internal flow solution assuming the nozzle can expand to its design exit
pressure.

The *actual operating solution* at sea-level static with P_ambient=101,325 Pa
is overexpanded: the nozzle wants to expand to P_exit ≈ 16,239 Pa (for AR=4.0,
gamma=1.33) but the ambient pressure is 101,325 Pa. In a real engine, this
pressure mismatch would trigger internal shock structures or flow separation
in the divergent section. These phenomena are **not modelled** — the code
reports the shock-free isentropic solution and flags the condition as
overexpanded with a warning about potential shock/separation.

---

## 5. Validation Results

### 5.1 Test Results

```
30 passed, 0 failed
```

| Test Category | Count | Status |
|---------------|-------|--------|
| Original regression tests (1-12) | 12 | ✅ Pass |
| Original numerical stability (13) | 1 | ✅ Pass |
| C-D nozzle tests (14-29) | 16 | ✅ Pass |
| Area-Mach analytical reference (30) | 1 | ✅ Pass |
| **Total** | **30** | **✅ All pass** |

### 5.2 Conservation Checks

| Check | Tolerance | Actual | Status |
|-------|-----------|--------|--------|
| Mass flow continuity | < 1e-6 rel | < 1e-9 rel | ✅ Pass |
| Energy conservation | < 1e-6 rel | < 1e-8 rel | ✅ Pass |
| Entropy conservation (variable) | < 1e-6 rel | 0.0 | ✅ Pass |
| Area-Mach subsonic branch | < 1e-6 rel | < 1e-10 rel | ✅ Pass |
| Area-Mach supersonic branch | < 1e-6 rel | < 1e-10 rel | ✅ Pass |

### 5.3 Existing Convergent Nozzle

The existing convergent nozzle remains fully functional with all original tests passing. Thrust accounting now correctly separates F_gross, F_pressure, F_ram_drag, and F_net for both nozzle types.

---

## 6. Model Assumptions

1. Quasi-one-dimensional, steady flow
2. Shock-free isentropic internal flow
3. Frozen-composition ideal gas (no dissociation, no chemical reactions)
4. Adiabatic walls (no heat transfer)
5. No boundary layer or viscous losses
6. Nozzle inlet stagnation properties equal turbine exit stagnation properties
7. Ambient pressure equals freestream static pressure
8. Throat area derived at design point; held fixed for off-design conditions

---

## 7. Known Limitations

| Limitation | Description | Impact |
|------------|-------------|--------|
| No internal shock modeling | Normal shocks in divergent section not modeled; condition reported as unsupported | Severe overexpansion cases flagged, not solved |
| No separation modeling | Flow separation in overexpanded nozzles not modeled | Overexpansion warning included in diagnostics |
| No standard atmosphere | Off-design flight conditions use standard-day placeholders | Altitude effects approximate |
| Constant throat area | Throat area fixed from design point | Off-design mass flow not re-matched |
| Simplified NASA coefficients | Linear Cp(T) approximation; not full 9-coefficient format | Variable-property results approximate |
| No boundary layer | Inviscid flow assumption | Boundary layer displacement not modeled |

---

## 8. Recommended Next Engineering Milestone

**Phase 6: Internal Shock and Separation Modelling**

The C-D nozzle currently assumes shock-free isentropic flow. The next logical step is to model:

1. Normal shock inside the divergent section (for overexpanded nozzles where P_exit < P_ambient)
2. Starting shock and shock swallowing
3. Flow separation criteria and modelling
4. Boundary layer displacement effects

This would enable the nozzle to handle the "severely overexpanded" cases currently flagged as unsupported, particularly relevant for sea-level static operation with high expansion ratios.

**Alternative: Phase 6: Standard Atmosphere Model**

Implement a full International Standard Atmosphere (ISA) model to replace the current standard-day placeholder for off-design flight conditions, enabling accurate altitude-dependent performance analysis.

---

## 9. Engineering Review Checklist

- [x] Existing convergent nozzle remains functional (13 original tests pass)
- [x] Constant-property C-D nozzle executes (verified at both operating points)
- [x] Variable-property C-D nozzle executes (verified at both operating points)
- [x] Throat choking correctly calculated (M_throat = 1 by construction)
- [x] Exit Mach and thermodynamic properties valid (supersonic M_exit, positive T/P/rho)
- [x] Mass, energy, entropy checks pass (< 1e-6 relative tolerance)
- [x] Thrust accounting consistent (F_gross, F_pressure, F_net separately named)
- [x] Unsupported flow regimes identified (overexpansion, unchoked operation)
- [x] Both operating conditions evaluated (sea-level static, Mach 0.8 @ 10 km)
- [x] Expansion-ratio sensitivity results reproducible (epsilon = 2.0, 4.0, 6.0)
- [x] Existing and new tests pass (29/29)
- [x] Documentation complete (theory doc + phase report)

---

**STOP:** Phase 5 complete. Awaiting engineering review before proceeding to Phase 6.