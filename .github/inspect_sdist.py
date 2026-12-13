#!/usr/bin/env python3
"""Inspect PropulsionTwin source distribution for packaging compliance."""

import tarfile
import json
import os
import sys

def main():
    version = os.environ.get("GITHUB_TAG_VERSION", "0.1.2")
    sdist_path = f"dist/propulsiontwin-{version}.tar.gz"

    if not os.path.exists(sdist_path):
        print(f"ERROR: Source distribution not found: {sdist_path}", file=sys.stderr)
        sys.exit(1)

    print(f"Inspecting source distribution: {sdist_path}")

    with tarfile.open(sdist_path, "r:gz") as t:
        names = t.getnames()

    # Check for .npz map files
    npz_files = [n for n in names if n.endswith(".npz") and "data" in n.lower()]
    print(f".npz files: {len(npz_files)} - {npz_files}")

    # Check for provenance JSON files
    json_files = [n for n in names if n.endswith("_provenance.json") and "data" in n.lower()]
    print(f"provenance JSON files: {len(json_files)} - {json_files}")

    # Check for MIT license
    mit_files = [n for n in names if n == "LICENSE"]
    print(f"MIT license in sdist: {len(mit_files)} - {mit_files}")

    # Check for Apache-2.0 license
    apache_files = [n for n in names if "Apache-2.0" in n]
    print(f"Apache-2.0 license in sdist: {len(apache_files)} - {apache_files}")

    # Check for NOTICE file
    notice_files = [n for n in names if "NOTICE" in n]
    print(f"NOTICE file in sdist: {len(notice_files)} - {notice_files}")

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
    found_excluded = [f for f in excluded if f in names]
    if found_excluded:
        print(f"WARNING: Excluded files found in sdist root: {found_excluded}", file=sys.stderr)
    else:
        print("OK: No excluded diagnostic scripts in sdist root")

    # Verify package data
    propulsion_data = [n for n in names if "propulsiontwin/mapped_engine/data/" in n]
    print(f"PropulsionTwin data files: {len(propulsion_data)}")

    # Verify license files
    license_files = [n for n in names if "licenses" in n]
    print(f"License-related files: {len(license_files)} - {license_files}")

    # Summary
    print()
    print("SDist inspection complete.")
    print(f"  .npz: {len(npz_files)}/4 {'PASS' if len(npz_files) >= 4 else 'FAIL'}")
    print(f"  provenance JSON: {len(json_files)}/4 {'PASS' if len(json_files) >= 4 else 'FAIL'}")
    print(f"  MIT license: {'PASS' if mit_files else 'FAIL'}")
    print(f"  Apache-2.0 license: {'PASS' if apache_files else 'FAIL'}")
    print(f"  NOTICE file: {'PASS' if notice_files else 'FAIL'}")

if __name__ == "__main__":
    main()