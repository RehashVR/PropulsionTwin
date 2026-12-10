# Phase 10 Defect Register

**Generated:** 2026-12-04  
**Scope:** All files in `propulsiontwin/verification/` and related integration points

---

## Defect Register

### 1. `propulsiontwin/verification/__init__.py`

| # | Function/Line | Defect Description | Engineering Consequence | Required Correction | Verification Method |
|---|---------------|-------------------|------------------------|---------------------|---------------------|
| 1 | Line 20 | Exports `verify_nozzle` but module has `verify_nozzle_convergent` and `verify_nozzle_cd` | ImportError when importing package | Export correct function names or add wrapper | `python -c "from propulsiontwin.verification import verify_nozzle_convergent"` |
| 2 | Line 25-28 | Exports `verify_energy_balance`, `verify_shaft_balance`, `verify_thrust_identity` from conservation but these are placeholder functions | Misleading API - functions exist but don't work | Export only working functions or fix underlying implementations | Import test |

---

### 2. `propulsiontwin/verification/property_verification.py`

| # | Function/Line | Defect Description | Engineering Consequence | Required Correction | Verification Method |
|---|---------------|-------------------|------------------------|---------------------|---------------------|
| 1 | Line 307 | `verify_gas_properties()` calls itself (circular recursion) | RecursionError / stack overflow | Rename internal function or restructure | Call function, verify no recursion |
| 2 | Line 315-319 | `verify_isentropic_relations()` calls itself (circular recursion) | RecursionError / stack overflow | Rename internal function or restructure | Call function, verify no recursion |
| 3 | Line 76 | `check_entropy()` compares `expected` to `expected` instead of input `s` to `expected` | Always passes, never validates actual entropy | Fix to `return self.check_relative("entropy", s, expected)` | Test with known entropy value |
| 4 | Line 280 | NASA polynomial entropy formula: `a4*T**4/4` should be `a5*T**4/4` (a4 used twice, a5 missing) | Wrong entropy calculation | Fix coefficient index | Compare with known NASA polynomial results |
| 5 | Line 75 | `check_entropy()` formula uses `T_ref=288.15, P_ref=101325.0` but should verify against input `s` | Always computes reference value, never validates input | Fix logic as in #3 | Unit test with known values |
| 6 | Lines 103-111 | `verify_isentropic_relations()` sets `actual = expected` for all checks - tautology | No actual verification occurs | Need independent calculation vs reference | Compare with known isentropic tables |

---

### 3. `propulsiontwin/verification/component_verification.py`

| # | Function/Line | Defect Description | Engineering Consequence | Required Correction | Verification Method |
|---|---------------|-------------------|------------------------|---------------------|---------------------|
| 1 | Line 87 | Hardcoded `1.4` instead of `gamma` parameter: `pr_compressor ** ((1.4 - 1) / 1.4)` | Wrong results for non-air gamma | Use `gamma` parameter | Test with gamma=1.33 |
| 2 | Line 202 | Hardcoded `1.33` instead of `gamma` parameter: `(1.0 / pr_turbine) ** ((1.33 - 1) / 1.33)` | Wrong results for non-gas gamma | Use `gamma` parameter | Test with gamma=1.4 |
| 3 | Line 211-212 | Hardcoded `1148.0` instead of `Cp` parameter | Wrong work calculation | Use `Cp` parameter | Test with different Cp |
| 4 | Line 215 | Hardcoded `20.613` mass flow placeholder | Power calculation wrong | Use `W_gas` parameter | Verify power = W_gas * work_actual |
| 4 | Line 244-245 | Placeholder `1.0` instead of `(T2-T1)` and `(T3-T4)` | Power balance always wrong | Use actual temperature differences | Verify with known temperatures |
| 5 | Line 292 | Hardcoded `1148.0` and `1004.5` instead of `Cp_gas`, `Cp_air` parameters | FAR calculation wrong for different gases | Use parameters | Test with different Cp values |
| 6 | Line 299 | Uses undefined `T3` instead of `T3_target` parameter | NameError or wrong value | Use `T3_target` | Test with known values |
| 7 | Line 310 | `'FAR_LHV': 0.0 * 43.1e6` - placeholder | Energy balance incomplete | Compute actual `FAR * LHV` | Verify energy balance closes |
| 8 | Lines 482, 492 | Duplicate `verify_combustor` methods in class | Second overrides first | Remove duplicate | Verify class has single method |
| 9 | Lines 478, 495 | Duplicate `verify_turbine` methods in class | Second overrides first | Remove duplicate | Verify class has single method |
| 10 | Lines 508-564 | Wrapper functions at bottom call same-named functions (potential recursion) | Confusion, potential recursion | Remove or rename wrappers | Import test |
| 11 | Line 371-373 | `verify_momentum_thrust` returns `{'passed': True}` without actual check | No verification | Compare against expected | Test with known values |
| 12 | Line 385-392 | `verify_pressure_thrust` doesn't return check result | No pass/fail | Return ComponentCheckResult | Test with known values |

---

### 4. `propulsiontwin/verification/conservation_verification.py`

| # | Function/Line | Defect Description | Engineering Consequence | Required Correction | Verification Method |
|---|---------------|-------------------|------------------------|---------------------|---------------------|
| 1 | Line 103 | `work_isentropic = 1004.5 * (T2s - 1.0)` - hardcoded `1.0` instead of `T1` | Wrong work calculation | Use `T1` parameter | Test with T1≠1 |
| 2 | Line 104 | `work_actual = 1004.5 * (T2 - 1.0)` - hardcoded `1.0` instead of `T1` | Wrong work calculation | Use `T1` parameter | Test with T1≠1 |
| 3 | Line 106 | `expected_work = 1004.5 * (T2s - 1.0) / 0.85` - hardcoded `1.0` and `0.85` | Wrong expected work | Use `T1` and `eta_c` parameters | Test with known values |
| 4 | Line 120-125 | Details dict has `'T1': T2` (wrong!) and `'T2': T2` (duplicate) | Misleading debug info | Fix to `'T1': T1, 'T2': T2` | Inspect output |
| 5 | Line 136-138 | Hardcoded `1148.0` and `0.9` instead of `Cp_gas`, `eta_t` | Wrong turbine work | Use parameters | Test with different values |
| 6 | Line 168 | Hardcoded `1600.0` for T3 instead of parameter | Wrong FAR calculation | Use `T3` parameter | Test with different T3 |
| 7 | Line 171 | `lhs = 1148.0 * 1600.0` - hardcoded instead of `Cp_gas * T3` | Wrong energy balance | Use `Cp_gas * T3` | Verify balance closes |
| 8 | Line 172 | `rhs = 1004.5 * T2 + ...` - hardcoded `1004.5` instead of `Cp_air` | Wrong energy balance | Use `Cp_air` | Verify balance closes |
| 9 | Line 182-188 | Details has `'T3': 1600.0` hardcoded | Misleading debug info | Use actual `T3` parameter | Inspect output |
| 10 | Line 218-240 | `verify_energy_balance_combustor` entirely placeholder with hardcoded values | No verification | Implement using parameters | Test with known cycle |
| 11 | Line 227 | Nonsensical `(1148.0 * 1600.0 - 1004.5 * 1004.5)` - uses Cp as temperature | Garbage FAR | Remove or fix | Code review |
| 12 | Line 247-273 | `verify_shaft_balance` entirely placeholder with zeros | No shaft verification | Implement using parameters | Test with known powers |
| 13 | Line 286-287 | Hardcoded `1004.5` and `1148.0` instead of `Cp_air`, `Cp_gas` | Wrong power balance | Use parameters | Test with different Cp |
| 14 | Line 328 | `F_pressure = 0.0` overrides correct calculation on line 322 | Pressure thrust lost | Remove line 328 | Verify F_pressure computed |
| 15 | Line 344-346 | Placeholders for Pe, Pa, Ae in details | Misleading debug info | Use actual parameters | Inspect output |
| 16 | Line 477 | `fuel_power = 1.0 * LHV` - placeholder | Wrong thermal efficiency | Use `mdot_fuel * LHV` | Test with known values |
| 17 | Line 481 | `(net_thrust * V0) / (1.0 * 43.1e6)` - hardcoded | Wrong thermal efficiency | Use `mdot_fuel * LHV` | Test with known values |
| 18 | Line 483 | Same placeholder | Wrong fuel power | Use `mdot_fuel * LHV` | Test with known values |
| 19 | Line 534-551 | Duplicate `verify_tsfc` function | Confusion | Remove duplicate | Import test |
| 20 | Line 554-571 | Duplicate `verify_tsfc_components` function | Confusion | Remove duplicate | Import test |
| 21 | Line 622-628 | Duplicate `verify_mass_conservation` calls itself (recursion!) | RecursionError | Remove or rename | Import test |
| 22 | Line 640-646 | `verify_all_conservation_laws` calls with zeros/hardcoded values | No real verification | Require actual data inputs | Integration test |
| 23 | Line 644 | `verify_shaft_balance()` called with no args but requires args | TypeError | Pass required parameters | Call test |
| 24 | Line 645 | `verify_thrust_identity(0, 0, 0, 0, 0, 0)` - all zeros | No verification | Require real data | Integration test |
| 25 | Line 646 | `verify_tsfc(0, 0)` - zeros | No verification | Require real data | Integration test |

---

### 5. `propulsiontwin/verification/pycycle_adapter.py`

| # | Function/Line | Defect Description | Engineering Consequence | Required Correction | Verification Method |
|---|---------------|-------------------|------------------------|---------------------|---------------------|
| 1 | Line 60 | `flow_start.P` default 17.0 psi (not standard 14.7) | Wrong ambient pressure | Use 14.7 psi for SL | Compare with ISA |
| 2 | Line 91-94 | Flight conditions set in `_build_model()` then overwritten in `evaluate()` | Confusion, wasted computation | Remove from `_build_model()` | Code review |
| 3 | Line 108 | `combustor.FAR` - wrong variable, should be `combustor.Fl_I:FAR` | Input not applied | Fix variable name | Verify FAR set |
| 4 | Line 160 | `config = self.config if hasattr(self, 'config') else {}` - overwrites passed config! | Uses wrong config | Remove line, use passed `config` | Test with different configs |
| 5 | Line 175-203 | Uses `self.config` instead of passed `config` parameter | Ignores caller's config | Use `config` parameter throughout | Test with different altitudes |
| 6 | Line 189 | `prob['combustor.FAR'] = 0.0` - wrong variable | FAR not set | Use `combustor.Fl_I:FAR` | Verify FAR in outputs |
| 7 | Line 210 | `prob['nozzle.Fnet']` - likely wrong variable name | KeyError or wrong value | Find correct thrust output | List nozzle outputs |
| 8 | Line 211 | `prob['combustor.Fl_I:stat:W']` - may not exist | KeyError | Find correct fuel flow output | List combustor outputs |
| 9 | Line 213 | `prob['combustor.Fl_I:FAR']` - may not exist | KeyError | Find correct FAR output | List combustor outputs |
| 10 | Line 214 | `prob['nozzle.Fl_Th:stat:V']` - may not exist | KeyError | Find correct velocity output | List nozzle outputs |
| 11 | Line 215-216 | `prob['compressor.power']`, `prob['turbine.power']` - may not exist | KeyError | Find correct power outputs | List component outputs |
| 12 | Line 217-218 | `prob['nozzle.Fl_Th:stat:P/T']` - may not exist | KeyError | Find correct exit conditions | List nozzle outputs |
| 13 | Line 219-221 | `prob['cycle.eta_th']` etc. - cycle not promoted | KeyError | Find correct efficiency outputs | List cycle outputs |
| 14 | Line 102 | `turbine.PR` fixed at 4.0 - should be solved from shaft balance | Unbalanced shaft | Use design mode or solve PR | Verify shaft balance |
| 15 | Overall | Model built once with fixed design params; `set_input_defaults` doesn't work after `setup()` | Cannot change design variables | Rebuild model per evaluation or use OpenMDAO design vars | Test with varying PR |

---

### 6. `propulsiontwin/verification/benchmarks.py`

| # | Function/Line | Defect Description | Engineering Consequence | Required Correction | Verification Method |
|---|---------------|-------------------|------------------------|---------------------|---------------------|
| 1 | Line 311 | Imports `run_optimization_command` from cli - may not exist | ImportError | Verify import or remove | Import test |
| 2 | Line 339-348 | Creates OptimizationConfig but doesn't apply case.mission/design_variables | Config incomplete | Apply case data to config | Verify config has values |
| 3 | Line 351-358 | Only creates placeholder results, doesn't run verification | No actual verification | Implement actual benchmark execution | Run and verify outputs |
| 4 | Line 372-379 | Duplicate BENCHMARK_CASES list at end | Redundancy | Remove duplicate | Code review |
| 5 | Line 382-383 | Imports at end of file | Style violation | Move to top | Code review |
| 6 | Line 124-126 | `reference_outputs` for cruise baseline uses `TSFC=3.96e-5` same as SLS - likely wrong | Misleading reference | Compute correct reference values | Compare with actual runs |

---

### 7. Cross-Cutting / Integration Defects

| # | Area | Defect Description | Engineering Consequence | Required Correction | Verification Method |
|---|------|-------------------|------------------------|---------------------|---------------------|
| 1 | All modules | No Phase 10 test file exists (`test_verification.py`) | No regression testing | Create test file with unit/integration tests | `pytest propulsiontwin/test_verification.py` |
| 2 | CLI | No verification subcommand in `propulsiontwin/optimization/cli.py` | Cannot run verification from CLI | Add `verify` subcommand | `python -m propulsiontwin.optimization.cli verify --help` |
| 3 | Results dir | `results/verification/` doesn't exist | No output persistence | Create in benchmark runner | Verify directory created |
| 4 | Phase 9 data | Pareto frontier has duplicate (Rank 0 and 4 identical) | Incorrect Pareto reporting | Deduplicate in analysis | Compare trial numbers and design vars |
| 5 | Conservation | Functions don't extract data from TurbojetCycle results | Cannot verify real simulations | Add extraction helpers | Test with verification_results JSON |

---

## Summary Statistics

| Category | Total Defects | Critical (block execution) | Major (wrong results) | Minor (style/duplicate) |
|----------|---------------|---------------------------|----------------------|------------------------|
| __init__.py | 2 | 1 | 1 | 0 |
| property_verification.py | 6 | 2 | 3 | 1 |
| component_verification.py | 12 | 0 | 10 | 2 |
| conservation_verification.py | 25 | 3 | 20 | 2 |
| pycycle_adapter.py | 15 | 5 | 8 | 2 |
| benchmarks.py | 6 | 1 | 3 | 2 |
| Cross-cutting | 5 | 2 | 2 | 1 |
| **TOTAL** | **71** | **14** | **47** | **10** |

---

## Repair Priority Order

1. **Critical - Import/Execution Blockers** (14 defects)
   - Fix circular recursions in property_verification
   - Fix duplicate/recursive functions in conservation_verification
   - Fix __init__.py exports
   - Fix pycycle_adapter config overwrite bug

2. **Major - Wrong Calculations** (47 defects)
   - Replace all hardcoded values with parameters
   - Fix placeholder functions with real implementations
   - Fix pycycle_adapter output extraction
   - Fix component_verification hardcoded constants

3. **Integration - Missing Test/CLI/Output** (5 defects)
   - Create test_verification.py
   - Add CLI verify command
   - Implement benchmarks runner
   - Fix Phase 9 Pareto deduplication

4. **Minor - Style/Duplicates** (10 defects)
   - Remove duplicate BENCHMARK_CASES
   - Move imports to top
   - Remove wrapper function duplication