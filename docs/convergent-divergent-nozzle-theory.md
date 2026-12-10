# Convergent-Divergent Nozzle Theory

PropulsionTwin Phase 5 — Advanced Convergent-Divergent Nozzle Modelling

---

## 1. Governing Equations

### 1.1 Isentropic Flow Relations (Constant-Property Model)

For a calorically perfect gas with constant specific heat ratio $\gamma$ and gas constant $R$:

**Total-to-static temperature:**
$$\frac{T}{T_0} = \left(1 + \frac{\gamma - 1}{2} M^2\right)^{-1}$$

**Total-to-static pressure:**
$$\frac{P}{P_0} = \left(1 + \frac{\gamma - 1}{2} M^2\right)^{-\gamma/(\gamma-1)}$$

**Total-to-static density:**
$$\frac{\rho}{\rho_0} = \left(1 + \frac{\gamma - 1}{2} M^2\right)^{-1/(\gamma-1)}$$

**Mach number from velocity:**
$$M = \frac{V}{\sqrt{\gamma R T}}$$

**Speed of sound:**
$$a = \sqrt{\gamma R T}$$

### 1.2 Area-Mach Relationship

The fundamental isentropic area-Mach relation:

$$\frac{A}{A^*} = \frac{1}{M} \left[ \frac{2}{\gamma+1} \left(1 + \frac{\gamma-1}{2} M^2\right) \right]^{\frac{\gamma+1}{2(\gamma-1)}}$$

where $A^*$ is the throat area (where $M=1$).

This equation has two mathematical solutions for any $A/A^* > 1$:
- **Subsonic branch:** $M < 1$
- **Supersonic branch:** $M > 1$

The correct branch is selected based on the physical operating condition:
- Convergent-divergent nozzle operating above critical pressure ratio: subsonic throughout
- Convergent-divergent nozzle operating below critical pressure ratio: supersonic in divergent section

### 1.3 Choking Condition

Flow chokes at the throat when the back pressure ratio falls below the critical value:

$$\frac{P_{back}}{P_0} \leq \left(\frac{2}{\gamma+1}\right)^{\gamma/(\gamma-1)} = p_{crit}$$

At choking: $M_{throat} = 1$, and the mass flow reaches its maximum for given stagnation conditions.

**Critical mass flux:**
$$\frac{\dot{m}^*}{A^*} = \frac{P_0}{\sqrt{T_0}} \sqrt{\frac{\gamma}{R}} \left(\frac{2}{\gamma+1}\right)^{\frac{\gamma+1}{2(\gamma-1)}}$$

### 1.4 Variable-Property Model (NASA Glenn Coefficients)

For variable specific heats, the governing equations are:

**Conserved stagnation enthalpy:**
$$h_t = h(T) + \frac{V^2}{2} = \text{constant}$$

**Conserved entropy (isentropic):**
$$s(T, P) = \text{constant}$$

**Ideal-gas equation of state:**
$$P = \rho R T$$

**Mass continuity:**
$$\dot{m} = \rho V A$$

**Sonic throat condition:**
$$h_t = h(T^*) + \frac{a^{*2}}{2}, \quad a^{*2} = \gamma(T^*) R T^*$$

where $\gamma(T) = \frac{C_p(T)}{C_p(T) - R}$ and $C_p(T)$ comes from NASA Glenn coefficients:

$$\frac{C_p}{R} = a_1 + a_2 T + a_3 T^2 + a_4 T^3 + a_5 T^4$$

$$\frac{h}{R} = a_1 T + \frac{a_2 T^2}{2} + \frac{a_3 T^3}{3} + \frac{a_4 T^4}{4} + \frac{a_5 T^5}{5} + a_6$$

$$\frac{s}{R} = a_1 \ln T + a_2 T + \frac{a_3 T^2}{2} + \frac{a_4 T^3}{3} + \frac{a_5 T^4}{4} + a_7$$

---

## 2. Geometric Parameters

| Parameter | Symbol | Default | Units | Description |
|-----------|--------|---------|-------|-------------|
| Throat area | $A_{throat}$ | derived | m² | Minimum flow area, $M=1$ |
| Exit area | $A_{exit}$ | derived | m² | Nozzle exit flow area |
| Expansion ratio | $\epsilon$ | 4.0 | — | $A_{exit}/A_{throat}$ |

**Default expansion ratio of 4.0 is an illustrative engineering assumption**, not an optimized nozzle design or actual hardware specification. Users may change this value.

**Throat area derivation:** For initial engine integration, the throat area is derived from the design-point mass flow and critical mass flux. The derived physical throat area is held fixed when evaluating off-design conditions — the nozzle is not independently resized for every operating condition.

---

## 3. Solution Methodology

### 3.1 Constant-Property C-D Nozzle

1. Derive throat area from design-point mass flow and critical mass flux
2. Compute exit area: $A_{exit} = \epsilon \cdot A_{throat}$
3. Check choking: $P_{ambient}/P_{0} \leq p_{crit}$
4. If choked: throat $M=1$, compute throat state from critical relations
5. Solve area-Mach relation for supersonic exit Mach at $A_{exit}/A_{throat} = \epsilon$
6. Compute exit static properties from total-to-static relations
7. Verify energy conservation: $h_t = h_{exit} + V_{exit}^2/2$
8. Classify expansion condition by comparing $P_{exit}$ to $P_{ambient}$

### 3.2 Variable-Property C-D Nozzle

1. Compute stagnation enthalpy $h_t = h(T_5)$ and entropy $s_t = s(T_5, P_5)$ from NASA coefficients
2. Solve throat temperature from: $h_t - h(T^*) - 0.5 \gamma(T^*) R T^* = 0$ (bisection)
3. Compute throat pressure from entropy conservation
4. Derive throat area from mass continuity: $A_{throat} = \dot{m} / (\rho^* V^*)$
5. Solve exit Mach on supersonic branch satisfying continuity, energy, and entropy simultaneously
6. Verify: mass conservation, energy conservation, entropy conservation
7. Return explicit error if no valid solution exists (no silent fallback to constant-gamma)

---

## 4. Thrust Calculations

All thrust components are computed and reported separately:

**Gross momentum thrust:**
$$F_{gross} = \dot{m}_{gas} \cdot V_{exit}$$

**Pressure thrust:**
$$F_{pressure} = (P_{exit} - P_{ambient}) \cdot A_{exit}$$

**Nozzle gross thrust:**
$$F_{nozzle\_gross} = F_{gross} + F_{pressure}$$

**Ram drag:**
$$F_{ram\_drag} = \dot{m}_{air} \cdot V_{flight}$$

**Engine net thrust:**
$$F_{net} = F_{nozzle\_gross} - F_{ram\_drag} = F_{gross} + F_{pressure} - F_{ram\_drag}$$

**Important:** Net thrust is NOT confused with gross momentum thrust. All components are separately named and stored in the results dictionary.

---

## 5. Back-Pressure and Expansion Classification

| Condition | Criterion | Classification |
|-----------|-----------|----------------|
| Ideally expanded | $\|P_{exit} - P_{ambient}\| / P_{ambient} < 10^{-3}$ | Ideally expanded |
| Underexpanded | $P_{exit} > P_{ambient}$ | Underexpanded |
| Overexpanded | $P_{exit} < P_{ambient}$ | Overexpanded |

**Unsupported regimes (reported, not modeled):**
- Normal shock inside divergent section
- Fully subsonic nozzle operation
- Flow separation

These conditions return `valid = False` with a structured `reason` explaining the limitation. No shock or separation physics is fabricated.

---

## 6. Model Assumptions

1. Quasi-one-dimensional, steady flow
2. Shock-free isentropic internal flow
3. Frozen-composition ideal gas (no dissociation, no chemical reactions)
4. Adiabatic walls (no heat transfer)
5. No boundary layer or viscous losses
6. Nozzle inlet stagnation properties equal turbine exit stagnation properties
7. Ambient pressure equals freestream static pressure

---

## 7. Known Limitations

| Limitation | Description |
|------------|-------------|
| No internal shock modeling | Normal shocks in divergent section not modeled; condition reported as unsupported |
| No separation modeling | Flow separation in overexpanded nozzles not modeled; condition reported |
| No standard atmosphere | Flight conditions above sea level use standard-day temperature/pressure placeholders |
| Constant throat area | Throat area derived at design point; not resized for off-design |
| Variable-property NASA coefficients | Simplified linear Cp(T) model; full 9-coefficient NASA format not implemented |
| No boundary layer | Inviscid flow assumption; no boundary layer displacement effects |

---

## 8. Numerical Validation

| Check | Tolerance | Result |
|-------|-----------|--------|
| Mass flow continuity | < 1e-6 relative | Pass |
| Energy conservation | < 1e-6 relative | Pass |
| Entropy conservation | < 1e-6 relative | Pass (variable property) |
| Area-Mach subsonic branch | < 1e-6 relative | Pass |
| Area-Mach supersonic branch | < 1e-6 relative | Pass |
| Throat Mach = 1 | Exact by construction | Pass |

---

## 9. File Reference

- `propulsiontwin/nozzle_cd.py` — C-D nozzle implementation
- `propulsiontwin/cycle.py` — Engine cycle integration (modified)
- `propulsiontwin/tests.py` — Test suite (13 original + 16 new = 29 tests)
- `docs/phase-5-cd-nozzle-modelling.md` — Phase 5 completion report