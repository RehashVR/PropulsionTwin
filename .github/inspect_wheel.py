#!/usr/bin/env python3
"""Inspect PropulsionTwin wheel for packaging compliance."""

import zipfile
import json
import os
import sys

def main():
    version = os.environ.get("GITHUB_TAG_VERSION", "0.1.2")
    whl_path = f"dist/propulsiontwin-{version}-py3-none-any.whl"

    if not os.path.exists(whl_path):
        print(f"ERROR: Wheel not found: {whl_path}", file=sys.stderr)
        sys.exit(1)

    print(f"Inspecting wheel: {whl_path}")

    with zipfile.ZipFile(whl_path) as z:
        names = z.namelist()

    # Check for .npz map files
    npz_files = [n for n in names if n.endswith(".npz")]
    print(f".npz files: {len(npz_files)} - {npz_files}")

    # Check for provenance JSON files
    json_files = [n for n in names if n.endswith("_provenance.json")]
    print(f"provenance JSON files: {len(json_files)} - {json_files}")

    # Check for MIT license
    mit_files = [n for n in names if "dist-info/licenses/LICENSE" in n]
    print(f"MIT license in wheel: {len(mit_files)} - {mit_files}")

    # Check for Apache-2.0 license
    apache_files = [n for n in names if "Apache-2.0" in n]
    print(f"Apache-2.0 license in wheel: {len(apache_files)} - {apache_files}")

    # Check for NOTICE file
    notice_files = [n for n in names if "NOTICE" in n]
    print(f"NOTICE file in wheel: {len(notice_files)} - {notice_files}")

    # Verify no root-level diagnostic scripts (Agent Interop pattern)
    excluded = [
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
    root_files = [os.path.basename(n) for n in names if "/" not in n]
    found_excluded = [f for f in excluded if f in root_files]
    if found_excluded:
        print(f"WARNING: Excluded files found in wheel root: {found_excluded}", file=sys.stderr)
    else:
        print("OK: No excluded diagnostic scripts in wheel root")

    # Verify package data
    propulsion_data = [n for n in names if "propulsiontwin/mapped_engine/data/" in n]
    print(f"PropulsionTwin data files: {len(propulsion_data)}")

    # Summary
    print()
    print("Wheel inspection complete.")
    print(f"  .npz: {len(npz_files)}/4 {'PASS' if len(npz_files) >= 4 else 'FAIL'}")
    print(f"  provenance JSON: {len(json_files)}/4 {'PASS' if len(json_files) >= 4 else 'FAIL'}")
    print(f"  MIT license: {'PASS' if mit_files else 'FAIL'}")
    print(f"  Apache-2.0 license: {'PASS' if apache_files else 'FAIL'}")

if __name__ == "__main__":
    main()