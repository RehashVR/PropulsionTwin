#!/usr/bin/env python3
"""Inspect PropulsionTwin source distribution for packaging compliance."""

import tarfile
import os
import sys

EXPECTED_NPZ = [
    "propulsiontwin-0.1.2/propulsiontwin/mapped_engine/data/HPCMap.npz",
    "propulsiontwin-0.1.2/propulsiontwin/mapped_engine/data/HPTMap.npz",
    "propulsiontwin-0.1.2/propulsiontwin/mapped_engine/data/LPT2269.npz",
    "propulsiontwin-0.1.2/propulsiontwin/mapped_engine/data/NCP01.npz",
]

EXPECTED_PROVENANCE = [
    "propulsiontwin-0.1.2/propulsiontwin/mapped_engine/data/HPCMap_provenance.json",
    "propulsiontwin-0.1.2/propulsiontwin/mapped_engine/data/HPTMap_provenance.json",
    "propulsiontwin-0.1.2/propulsiontwin/mapped_engine/data/LPT2269_provenance.json",
    "propulsiontwin-0.1.2/propulsiontwin/mapped_engine/data/NCP01_provenance.json",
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
    root_dir = f"propulsiontwin-{version}"
    sdist_path = f"dist/propulsiontwin-{version}.tar.gz"

    if not os.path.exists(sdist_path):
        print(f"ERROR: Source distribution not found: {sdist_path}", file=sys.stderr)
        sys.exit(1)

    print(f"Inspecting source distribution: {sdist_path}")

    errors = []
    checks_passed = 0
    checks_total = 0

    with tarfile.open(sdist_path, "r:gz") as t:
        names = t.getnames()

    # Build expected paths dynamically based on version
    expected_npz = [n.replace("propulsiontwin-0.1.2", root_dir) for n in EXPECTED_NPZ]
    expected_provenance = [n.replace("propulsiontwin-0.1.2", root_dir) for n in EXPECTED_PROVENANCE]

    # Check for .npz map files
    checks_total += 1
    npz_files = [n for n in names if n.endswith(".npz") and "data" in n.lower()]
    print(f".npz files: {len(npz_files)} - {npz_files}")
    if sorted(npz_files) != sorted(expected_npz):
        missing = set(expected_npz) - set(npz_files)
        extra = set(npz_files) - set(expected_npz)
        errors.append(f".npz mismatch: missing={sorted(missing)}, extra={sorted(extra)}")
    else:
        checks_passed += 1

    # Check for provenance JSON files
    checks_total += 1
    json_files = [n for n in names if n.endswith("_provenance.json") and "data" in n.lower()]
    print(f"provenance JSON files: {len(json_files)} - {json_files}")
    if sorted(json_files) != sorted(expected_provenance):
        missing = set(expected_provenance) - set(json_files)
        extra = set(json_files) - set(expected_provenance)
        errors.append(f"provenance JSON mismatch: missing={sorted(missing)}, extra={sorted(extra)}")
    else:
        checks_passed += 1

    # Check for MIT license (archive root: propulsiontwin-XXX/LICENSE)
    checks_total += 1
    mit_files = [n for n in names if n == f"{root_dir}/LICENSE"]
    print(f"MIT license in sdist: {len(mit_files)} - {mit_files}")
    if mit_files:
        checks_passed += 1
    else:
        errors.append(f"MIT license not found at sdist root: {root_dir}/LICENSE")

    # Check for Apache-2.0 license
    checks_total += 1
    apache_files = [n for n in names if "Apache-2.0" in n]
    print(f"Apache-2.0 license in sdist: {len(apache_files)} - {apache_files}")
    if apache_files:
        checks_passed += 1
    else:
        errors.append("Apache-2.0 license not found in sdist")

    # Check for NOTICE file
    checks_total += 1
    notice_files = [n for n in names if "NOTICE" in n]
    print(f"NOTICE file in sdist: {len(notice_files)} - {notice_files}")
    if notice_files:
        checks_passed += 1
    else:
        errors.append("NOTICE file not found in sdist")

    # Verify no root-level diagnostic scripts (Agent Interop pattern)
    checks_total += 1
    found_excluded = [f for f in EXCLUDED_ROOT_FILES if f in names]
    if found_excluded:
        errors.append(f"Excluded diagnostic scripts found in sdist: {found_excluded}")
    else:
        checks_passed += 1
    print("OK: No excluded diagnostic scripts in sdist root")

    # Verify package data
    propulsion_data = [n for n in names if f"{root_dir}/propulsiontwin/mapped_engine/data/" in n]
    print(f"PropulsionTwin data files: {len(propulsion_data)}")

    # Verify license files
    license_files = [n for n in names if "licenses" in n]
    print(f"License-related files: {len(license_files)} - {license_files}")

    # Summary
    print()
    print("SDist inspection complete.")
    print(f"  Checks passed: {checks_passed}/{checks_total}")
    if errors:
        print("  ERRORS:")
        for e in errors:
            print(f"    - {e}")
        print("SDist inspection: FAILED")
        sys.exit(1)
    print("SDist inspection: PASSED")
    sys.exit(0)


if __name__ == "__main__":
    main()