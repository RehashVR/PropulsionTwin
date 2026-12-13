#!/usr/bin/env python3
"""Inspect PropulsionTwin wheel for packaging compliance."""

import zipfile
import os
import sys

EXPECTED_NPZ = [
    "propulsiontwin/mapped_engine/data/HPCMap.npz",
    "propulsiontwin/mapped_engine/data/HPTMap.npz",
    "propulsiontwin/mapped_engine/data/LPT2269.npz",
    "propulsiontwin/mapped_engine/data/NCP01.npz",
]

EXPECTED_PROVENANCE = [
    "propulsiontwin/mapped_engine/data/HPCMap_provenance.json",
    "propulsiontwin/mapped_engine/data/HPTMap_provenance.json",
    "propulsiontwin/mapped_engine/data/LPT2269_provenance.json",
    "propulsiontwin/mapped_engine/data/NCP01_provenance.json",
]

EXCLUDED_ROOT_FILES = [
    "analyze.py", "build_cycle.py", "build_test.py", "check_cycle.py",
    "check_shaft.py", "check_turb.py", "check_turb2.py", "cycle_fix.py",
    "debug_5km.py", "debug_5km2.py", "debug_5km3.py", "debug_attrs.py",
    "debug_hpcmap.py", "debug_offdesign.py", "debug_offdesign2.py",
    "diagnose_bug.py", "diagnose_maps.py", "extract_learning_curves.py",
    "fixCycleAll.py", "fixCycleFinal.py", "fix_combustor.py", "fix_cycle.py",
    "fix_cycle_comprehensive.py", "fix_init.py", "fixcycle.py",
    "gen_dataset.py", "generate_results.py", "phase4_audit.py",
    "reorder_cycle.py", "rewrite_cycle.py", "run_training.py",
    "summary_fixes.txt", "verify_phase4.py", "test_active_learning.py",
    "test_energy3.py", "test_energy_balance.py", "test_predictor.py",
]


def main():
    version = os.environ.get("GITHUB_TAG_VERSION", "0.1.2")
    whl_path = f"dist/propulsiontwin-{version}-py3-none-any.whl"

    if not os.path.exists(whl_path):
        print(f"ERROR: Wheel not found: {whl_path}", file=sys.stderr)
        sys.exit(1)

    print(f"Inspecting wheel: {whl_path}")

    errors = []
    checks_passed = 0
    checks_total = 0

    with zipfile.ZipFile(whl_path) as z:
        names = z.namelist()

    # Check for .npz map files
    checks_total += 1
    npz_files = [n for n in names if n.endswith(".npz") and "data" in n.lower()]
    print(f".npz files: {len(npz_files)} - {npz_files}")
    if sorted(npz_files) != sorted(EXPECTED_NPZ):
        missing = set(EXPECTED_NPZ) - set(npz_files)
        extra = set(npz_files) - set(EXPECTED_NPZ)
        errors.append(f".npz mismatch: missing={sorted(missing)}, extra={sorted(extra)}")
    else:
        checks_passed += 1

    # Check for provenance JSON files
    checks_total += 1
    json_files = [n for n in names if n.endswith("_provenance.json") and "data" in n.lower()]
    print(f"provenance JSON files: {len(json_files)} - {json_files}")
    if sorted(json_files) != sorted(EXPECTED_PROVENANCE):
        missing = set(EXPECTED_PROVENANCE) - set(json_files)
        extra = set(json_files) - set(EXPECTED_PROVENANCE)
        errors.append(f"provenance JSON mismatch: missing={sorted(missing)}, extra={sorted(extra)}")
    else:
        checks_passed += 1

    # Check for MIT license
    checks_total += 1
    mit_files = [n for n in names if "dist-info/licenses/LICENSE" in n]
    print(f"MIT license in wheel: {len(mit_files)} - {mit_files}")
    if mit_files:
        checks_passed += 1
    else:
        errors.append("MIT license not found in wheel dist-info/licenses/LICENSE")

    # Check for Apache-2.0 license
    checks_total += 1
    apache_files = [n for n in names if "Apache-2.0" in n]
    print(f"Apache-2.0 license in wheel: {len(apache_files)} - {apache_files}")
    if apache_files:
        checks_passed += 1
    else:
        errors.append("Apache-2.0 license not found in wheel")

    # Check for NOTICE file
    checks_total += 1
    notice_files = [n for n in names if "NOTICE" in n]
    print(f"NOTICE file in wheel: {len(notice_files)} - {notice_files}")
    if notice_files:
        checks_passed += 1
    else:
        errors.append("NOTICE file not found in wheel")

    # Verify no root-level diagnostic scripts (Agent Interop pattern)
    checks_total += 1
    root_files = [os.path.basename(n) for n in names if "/" not in n]
    found_excluded = [f for f in EXCLUDED_ROOT_FILES if f in root_files]
    if found_excluded:
        errors.append(f"Excluded diagnostic scripts found in wheel root: {found_excluded}")
    else:
        checks_passed += 1
    print("OK: No excluded diagnostic scripts in wheel root")

    # Verify package data
    propulsion_data = [n for n in names if "propulsiontwin/mapped_engine/data/" in n]
    print(f"PropulsionTwin data files: {len(propulsion_data)}")

    # Summary
    print()
    print("Wheel inspection complete.")
    print(f"  Checks passed: {checks_passed}/{checks_total}")
    if errors:
        print("  ERRORS:")
        for e in errors:
            print(f"    - {e}")
        print("Wheel inspection: FAILED")
        sys.exit(1)
    print("Wheel inspection: PASSED")
    sys.exit(0)


if __name__ == "__main__":
    main()