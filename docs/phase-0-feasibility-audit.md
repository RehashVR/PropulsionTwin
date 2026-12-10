# PropulsionTwin — Phase 0: Environment & Feasibility Audit

**Date:** 2026-12-01
**Scope:** Read-only audit. No packages installed, no environments modified, no application code created.
**Legend:** `[V]` = verified against an official source this session (source cited) · `[R]` = recommendation (engineering judgment, not verified fact)

---

## A. Environment Specifications

### A.1 System `[V]`

| Item | Value |
|---|---|
| OS | Windows 11 Home Single Language, build 26300, 64-bit |
| CPU | Intel Core 5 210H, 8 cores / 12 threads, 2.2 GHz base |
| RAM | 16 GB (15.6 GiB usable; ~4.9 GB free at audit time) |
| GPU | NVIDIA GeForce RTX 4050 Laptop, 6 GB, driver 617.42 |
| Disk (C:) | ~447 GB total, **207 GB free** |

### A.2 Python installations `[V]`

| Interpreter | Version | Location | Role |
|---|---|---|---|
| Python 3.12 (python.org) | **3.12.10** | `C:\Users\rehas\AppData\Local\Programs\Python\Python312` | **Active** — first on `PATH` for `python`/`pip`, pip 25.0.1 |
| Python 3.13 (Microsoft Store) | 3.13.14 | `...\WindowsApps\PythonSoftwareFoundation.Python.3.13_...` | Visible to `py` launcher (`py` default), pip 26.1.2, not on `PATH` first |

- Package managers: pip (per interpreter), **uv 0.11.29** at `C:\Users\rehas\.local\bin\uv.exe`. No conda, no poetry. `[V]`
- Neither interpreter is inside a venv/conda env today; the active 3.12 is the base installation. `[V]`
- Notable base-environment packages (3.12): `numpy 2.5.5`, `pandas 2.3.3`, `mcp 2.3.0`, `fastmcp 4.2.6`, `ansys-fluent-core 0.45.0` (+ ansys MCP tooling), `pywin32`, `pydantic 2.14.4`. `[V]`
- **Not installed anywhere:** `openmdao`, `scipy`, `scikit-learn`, `plotly`, `optuna`, `om-pycycle`. `[V]`
- `pip check` reports no broken requirements in either environment. `[V]`

---

## B. Dependency Compatibility Matrix

All rows verified against PyPI JSON metadata / official GitHub sources on 2026-12-01. `[V]`

| Package | Latest | Released | `requires_python` | Key dependencies | vs active env |
|---|---|---|---|---|---|
| openmdao | 3.45.2 | 2026-10-27 | >=3.10 | numpy>=2.0 **!=2.4.0**, scipy>=1.13, networkx>=3.3, requests | Install needed |
| om-pycycle | 4.4.0 | 2025-10-15 | — | **openmdao>=3.10.0** (only) | Install needed |
| numpy | 2.5.5 | 2026-11-15 | >=3.12 | — | Installed 2.5.5 |
| scipy | 1.18.1 | 2026-08-21 | **>=3.12** | numpy<2.8,>=2.0 | Install needed |
| scikit-learn | 1.9.1 | 2026-09-10 | >=3.11 | numpy, scipy, joblib, narwhals>=2.0.1 | Install needed |
| optuna | 5.1.0 | 2026-11-16 | >=3.10 | numpy, sqlalchemy, alembic, tqdm, PyYAML | Install needed |
| plotly | 7.2.0 | 2026-11-24 | >=3.10 | narwhals>=1.15.1 | Install needed |
| mcp | 2.3.0 | 2026-10-02 | >=3.10 | pydantic>=2.12, starlette, pywin32 (win32) | Installed 2.3.0 |
| dash | 4.5.2 | 2026-11-27 | >=3.10 | plotly>=5.0.0, Flask | Install needed (optional) |
| modopt | 1.7.2 | **2024-04-12** | >=3.8 | numpy, scipy | Stale upstream |
| cyipopt | 1.7.0 | — | — | numpy>=1.26.4 | Available (IPOPT route) |
| pyoptsparse | — | — | — | — | **Not on PyPI (404)** |

### B.1 Derived compatibility facts `[V]` (from the metadata above)

1. **Stack Python floor is 3.12**, set by scipy and numpy. Active 3.12.10 satisfies every package; Store 3.13.14 also satisfies all floors.
2. **numpy 2.5.5 is inside every constraint window**: openmdao (`>=2.0, !=2.4.0`), scipy (`<2.8`), scikit-learn (`>=1.24.1`). Usable numpy window: **2.0–2.7 excluding 2.4.0**.
3. **pyCycle 4.4.0 requires only `openmdao>=3.10.0`** → OpenMDAO 3.45.2 satisfies it by metadata. Official README compat table maps pyCycle 4.1.x/4.2.0 → OpenMDAO ≥3.10.
4. **Package-name trap:** PyPI `pycycle` (v0.0.8, 2017, "find and repair your import cycles") is an unrelated package. The propulsion library installs as **`om-pycycle`** (verified in `OpenMDAO/pyCycle` `setup.py`: `setup(name='om-pycycle', ...)`).
5. **Optimizer availability without pyoptsparse:** `ScipyOptimizeDriver` (SLSQP etc., ships with OpenMDAO via SciPy) and `modOptDriver` (needs `modopt`, stale) and `pyOptSparseDriver` (needs `pyoptsparse`, not on PyPI). SNOPT is commercial. `cyipopt` is on PyPI as an IPOPT route.
6. Repo health `[V]`: OpenMDAO/OpenMDAO active (pushed 2026-11-30, 825★); OpenMDAO/pyCycle last push 2026-05-20, latest release 4.4.0 (2025-10-15, 212★); modelcontextprotocol/python-sdk active (2026-12-01, MIT, 25k★).

### B.2 Potential conflicts (verified metadata, unverified at runtime)

| # | Conflict / constraint | Evidence | Status |
|---|---|---|---|
| C1 | pyCycle 4.4.0 is 14 months older than OpenMDAO 3.45.2 | release dates | Satisfied by metadata (`>=3.10.0`); runtime API drift possible — must be proven by install + testflo, not assumed |
| C2 | numpy pinned differently by openmdao (`!=2.4.0`) and scipy (`<2.8`) | PyPI metadata | Resolvable; do not upgrade numpy independently of the lockfile |
| C3 | pyoptsparse absent from PyPI; SNOPT commercial | PyPI 404 | Rule out pyOptSparseDriver for Phase 1; use SLSQP |
| C4 | `narwhals` required by both plotly (>=1.15.1) and scikit-learn (>=2.0.1) | PyPI metadata | Single 2.x satisfies both; resolver-dependent, not a hard conflict |
| C5 | Base 3.12 env mixes ansys/mcp tooling with user-level (`Roaming\Python312`) site-packages | `sys.path`, pip list | Isolated venv required before any install |
| C6 | MCP SDK is at major version 2 (`mcp` 2.3.0); base env also has third-party `fastmcp` 4.2.6 | pip list | Pin `mcp`; treat fastmcp as optional |

---

## C. Recommended Software Stack

`[R]` Unless marked `[V]`.

- **Python: 3.12.x** (active python.org 3.12.10). Rationale: mid-range, satisfies all `requires_python` floors, avoids both EOL-adjacent Store-build quirks and 3.13 edge risk. (Facts in B.1 are `[V]`.)
- **Isolated environment:** `uv venv` (uv 0.11.29 already present `[V]`) or stdlib `python -m venv` on 3.12.10, with a committed lockfile (`uv lock` or `pip freeze`). Never install into the base 3.12 env — it currently carries ANSYS/MCP tooling.
- **Core stack (latest at audit; pin after Phase-1 resolution test):**
  - `openmdao` (pin exact), `om-pycycle==4.4.0` (PyPI name verified `[V]`)
  - `numpy` (constrain `<2.8,!=2.4.0,>=2.0`), `scipy`, `scikit-learn`, `optuna`, `plotly`
  - `mcp==2.3.0` (official SDK `[V]`), `h5py` when OpenMDAO HDF5 recorders are enabled (not a core openmdao dep `[V]`)
  - Optional frontend: `dash` (Plotly-based); optional later: `cyipopt` for IPOPT
  - Optimizer default: `ScipyOptimizeDriver`/SLSQP; Optuna for derivative-free/global studies `[V]` that these are the available routes
- **Official repositories & documentation `[V]`:**

| Component | Repository | Documentation |
|---|---|---|
| OpenMDAO | github.com/OpenMDAO/OpenMDAO | openmdao.org |
| pyCycle | github.com/OpenMDAO/pyCycle | **None substantive — README: "The docs are nearly non-existent."** Use `example_cycles/` + Hendricks & Gray, *Aerospace* 6(8):87, 2019 (mdpi.com/2226-4310/6/8/87) |
| Optuna | github.com/optuna/optuna | optuna.readthedocs.io |
| Plotly / Dash | github.com/plotly/plotly.py | plotly.com/python · dash.plotly.com |
| scikit-learn | github.com/scikit-learn/scikit-learn | scikit-learn.org |
| MCP (Python) | github.com/modelcontextprotocol/python-sdk | modelcontextprotocol.io |
| NumPy / SciPy | github.com/numpy/numpy · github.com/scipy/scipy | numpy.org · scipy.org |

---

## D. Hardware Feasibility

`[R]` verdicts, `[V]` facts.

| Workload | Requirement | This machine (8C/12T, 16 GB, 207 GB free `[V]`) | Verdict |
|---|---|---|---|
| Single pyCycle/OpenMDAO analyses | 1 core, <2 GB | native | **Sufficient** |
| DOE / parameter sweeps (10²–10³ runs) | embarrassingly parallel, multiprocessing | 12 workers available | **Sufficient** |
| Gradient-based MDAO (finite-difference/CS) | CPU + modest RAM | fine for single-engine cycle models | **Sufficient** |
| Surrogate training (sklearn GP/RF; Optuna) | CPU-bound, RAM scales with dataset | adequate to ~10⁵–10⁶ sample rows | **Sufficient with discipline** (chunked HDF5/Parquet, float32) |
| MPI-parallel OpenMDAO groups | MS-MPI on Windows | not configured | **Possible but deferred** — avoid until needed |
| SNOPT-scale industrial optimization | license + experience | n/a | Out of scope |
| GPU acceleration | not in stack | RTX 4050 6 GB available if GPU libs added later | **Not required** for this stack |

**Conclusion:** hardware is sufficient for Phases 1–5. Upgrade triggers: sustained >12-worker DOE campaigns, >10⁶-row surrogate datasets, or adding CFD/FEM (note: ANSYS Fluent/PyFluent tooling already exists in the base env but is out of Phase-0 scope and competes for the same RAM).

---

## E. Proposed Architecture

`[R]` Design principles, informed by `[V]` library roles:

1. **Thin wrappers, no forks.** All thermodynamics come from pyCycle/OpenMDAO as-installed; project code adds no reimplementation of cycle physics.
2. **One input schema.** Every run is parameterized by a versioned mission/design-point JSON schema (altitude, Mach, throttle, bypass ratio, …) so results are reproducible and attributable.
3. **Everything is a recorded experiment.** Run IDs + HDF5/SQLite artifacts from day one — this is what makes AI assistance (surrogates, anomaly flags, design suggestions) possible later.
4. **Same core, two doors.** The MCP server and the dashboard call the same domain functions; no duplicated analysis logic.

```
propulsiontwin/
  propulsiontwin/
    thermo/        # pyCycle-based engine decks + mission-point schema wrappers
    mdao/          # OpenMDAO Problem/Group assembly, drivers, recorders
    optimize/      # Optuna studies, storage (SQLite), sampler config
    surrogates/    # scikit-learn model zoo, training/eval pipelines
    data/          # run artifacts (HDF5), Parquet datasets, sqlite optuna store
    mcp_server/    # MCP tools over domain functions (official mcp SDK, stdio)
    dashboard/     # Plotly Dash app (optional, later phase)
  tests/           # pytest; testflo for pyCycle regression suites
  notebooks/       # exploration only
  docs/            # this report + decisions
```

**Data flow:** mission point (JSON) → pyCycle model (thermo) → OpenMDAO Problem (mdao) → driver/Optuna (optimize) → recorder artifacts (data) → surrogate training (surrogates) → MCP tools + dashboard (mcp_server/dashboard).

---

## F. Potential Technical Risks

Ranked by expected impact on the project.

| # | Risk | Basis | Mitigation |
|---|---|---|---|
| R1 | pyCycle 4.4.0 vs bleeding-edge OpenMDAO 3.45.2 API drift | 14-month gap `[V]` | Phase 1 gate: resolve deps, run pyCycle `testflo` suite + `example_cycles` before pinning; pin both versions in lockfile |
| R2 | pyCycle documentation scarcity | README official statement `[V]` | Treat `example_cycles/` + tests + the 2019 paper as the spec; add project examples as they're built |
| R3 | numpy pin churn (`!=2.4.0`, `<2.8`) | PyPI metadata `[V]` | Constrain numpy in lockfile; no ad-hoc upgrades |
| R4 | No pyoptsparse/SNOPT on this platform | PyPI 404 `[V]`, commercial license | SLSQP (SciPy) now; cyipopt later if interior-point is needed |
| R5 | MCP major-version churn (SDK at 2.x; third-party fastmcp in base env) | `[V]` | Use official `mcp` SDK only; pin; isolate fastmcp usage behind an adapter if ever adopted |
| R6 | Base-env contamination (ansys/mcp stacks share the 3.12 base) | `[V]` | Isolated venv before any install (also required by project restrictions) |
| R7 | 16 GB RAM ceiling for large surrogate datasets | `[V]` | Chunked HDF5/Parquet, float32, sample budgeting; horizontal scale later |
| R8 | Windows MPI complexity if parallel MDAO groups are needed | known platform fact | Defer; use process-pool parallelism for embarrassingly parallel studies |
| R9 | Store Python 3.13 quirks (path redirects, update cadence) | platform fact | Do not use Store build for this project |

---

## G. Recommended Implementation Sequence

Each phase has an exit gate; nothing proceeds past a red gate. `[R]`

- **Phase 0 — this audit.** Exit: report reviewed & approved (this document).
- **Phase 1 — Environment proof.** Create isolated venv (uv) on 3.12.10; install stack; resolve & lock versions; run: OpenMDAO smoke test, one pyCycle `example_cycles` model, pyCycle `testflo` subset. Exit: green tests + committed lockfile (retires R1/R3/R6).
- **Phase 2 — Domain layer.** Wrap one reference engine deck behind a stable Python API + mission-point schema; regression tests against pyCycle expected values. Exit: reproducible analysis runs with recorded artifacts (retires R2 for the chosen deck).
- **Phase 3 — Optimization.** Wire SLSQP MDAO and Optuna studies over the Phase-2 API; reproduce a pyCycle example optimization; HDF5/SQLite recording. Exit: optimizer converges on a known benchmark.
- **Phase 4 — MCP server.** Expose analysis/optimization tools via official `mcp` SDK (stdio); validate with an MCP client. Exit: tool list + round-trip tests.
- **Phase 5 — Surrogates + dashboard.** sklearn surrogate training pipeline over recorded runs; active-learning loop opt-in; Dash app for run comparison. Exit: surrogate accuracy target met on a held-out DOE set.
- **Phase 6 — Hardening.** CI, packaging, docs, performance budgets. Exit: reproducible from clean checkout.

---

## Appendix 1 — Task-to-section map

| Task | Section |
|---|---|
| 1–2. Python installations, active version | A.2 |
| 3. Installed scientific libraries | A.2 |
| 4. Disk space & system specs | A.1, D |
| 5. pyCycle ↔ OpenMDAO compatibility | B, B.1.3, B.1.4, R1 |
| 6. Dependency conflicts | B.2 (C1–C6) |
| 7. Hardware sufficiency | D |
| 8. Isolated environment recommendation | C |
| 9. Official repositories & documentation | C (table) |
| 10. Proposed architecture | E |

## Appendix 2 — Verification log (read-only commands, 2026-12-01)

- `py --list`, `where.exe` (py/python/python3/pip/conda/uv/poetry), `python --version`, `python -c "sys…"`
- `pip list`, `pip show …`, `python -m pip check` (both 3.12 and 3.13)
- PowerShell `Get-CimInstance` (Win32_ComputerSystem/Win32_Processor/Win32_OperatingSystem), `Get-PSDrive`, `nvidia-smi`
- Network (official sources only): PyPI JSON API for openmdao, om-pycycle, pycycle, numpy, scipy, scikit-learn, optuna, plotly, mcp, dash, modopt, cyipopt, pyoptsparse (404); GitHub API for OpenMDAO/OpenMDAO, OpenMDAO/pyCycle (repo + releases + raw `setup.py`/`README.md`/`pyproject.toml`), modelcontextprotocol/python-sdk; Context7 documentation fetch for OpenMDAO installation/drivers.
- No installation, environment modification, or application code was performed.