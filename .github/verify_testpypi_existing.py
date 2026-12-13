#!/usr/bin/env python3
"""TestPyPI preflight helper for PropulsionTwin.

Adapted from the Agent Interop Lab verify_testpypi_existing.py.

Validates expected local wheel and sdist filenames, calculates SHA256 digests,
queries the TestPyPI JSON API, and controls publication based on existing artifacts.

Never overwrite or silently accept different existing release artifacts.
"""

import sys
import argparse
import hashlib
import json
import os
import urllib.request
import urllib.error

# Expected local wheel and sdist filenames for PropulsionTwin
EXPECTED_WHEEL = "propulsiontwin-{version}-py3-none-any.whl"
EXPECTED_SDIST = "propulsiontwin-{version}.tar.gz"

# TestPyPI JSON API version-specific endpoint
TESTPYPI_API = "https://test.pypi.org/pypi/{project}/{version}/json"


def calculate_sha256(filepath):
    """Calculate SHA256 hex digest of a file."""
    sha256 = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


def get_package_json(project_name, version):
    """Fetch package JSON from TestPyPI API."""
    url = TESTPYPI_API.format(project=project_name, version=version)
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    except Exception as e:
        print(f"ERROR: Failed to query TestPyPI API: {e}", file=sys.stderr)
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="TestPyPI preflight helper")
    parser.add_argument("--check-only", action="store_true",
                        help="Only check version existence, don't publish")
    parser.add_argument("--version", type=str,
                        help="Package version (default: read from pyproject.toml)")
    args = parser.parse_args()

    # Read version from pyproject.toml if not provided
    if args.version is None:
        import tomllib
        with open("pyproject.toml", "rb") as f:
            config = tomllib.load(f)
        version = config["project"]["version"]
    else:
        version = args.version

    wheel_name = EXPECTED_WHEEL.format(version=version)
    sdist_name = EXPECTED_SDIST.format(version=version)

    # Validate expected local files exist
    if not os.path.exists(f"dist/{wheel_name}"):
        print(f"ERROR: Expected wheel not found: dist/{wheel_name}", file=sys.stderr)
        sys.exit(1)
    if not os.path.exists(f"dist/{sdist_name}"):
        print(f"ERROR: Expected sdist not found: dist/{sdist_name}", file=sys.stderr)
        sys.exit(1)

    # Calculate SHA256 digests
    wheel_hash = calculate_sha256(f"dist/{wheel_name}")
    sdist_hash = calculate_sha256(f"dist/{sdist_name}")

    print(f"Wheel: {wheel_name} (SHA256: {wheel_hash})")
    print(f"SDist: {sdist_name} (SHA256: {sdist_hash})")

    # Query TestPyPI API
    project_name = "propulsiontwin"
    package_data = get_package_json(project_name, version)

    if package_data is None:
        # Version does not exist on TestPyPI - allow initial publication
        print(f"Version {version} does not exist on TestPyPI - allowing initial publication")
        print("PREFLIGHT: PASS - version available for initial publication")
        return 0

    # Validate response structure
    if "urls" not in package_data:
        print("ERROR: Malformed TestPyPI response: missing 'urls' field", file=sys.stderr)
        sys.exit(1)
    if "info" not in package_data:
        print("ERROR: Malformed TestPyPI response: missing 'info' field", file=sys.stderr)
        sys.exit(1)

    # Validate package name and version returned by API
    api_name = package_data.get("info", {}).get("name", "")
    api_version = package_data.get("info", {}).get("version", "")
    if api_name != project_name:
        print(f"ERROR: API package name mismatch: expected {project_name}, got {api_name}", file=sys.stderr)
        sys.exit(1)
    if api_version != version:
        print(f"ERROR: API version mismatch: expected {version}, got {api_version}", file=sys.stderr)
        sys.exit(1)

    # Version exists on TestPyPI - compare artifacts
    release_data = package_data.get("urls", [])
    wheel_entries = [u for u in release_data if u.get("filename") == wheel_name]
    sdist_entries = [u for u in release_data if u.get("filename") == sdist_name]

    print(f"Found {len(wheel_entries)} wheel entry(s) and {len(sdist_entries)} sdist entry(s) on TestPyPI")

    # If version exists, compare hashes
    all_match = True

    # Check wheel
    if wheel_entries:
        existing_hash = wheel_entries[0].get("digests", {}).get("sha256", "")
        if existing_hash == wheel_hash:
            print(f"Wheel hash matches existing TestPyPI artifact - will skip re-upload")
        else:
            print(f"ERROR: Wheel hash mismatch!")
            print(f"  Existing TestPyPI hash: {existing_hash}")
            print(f"  Local hash:             {wheel_hash}")
            all_match = False
    else:
        print("ERROR: Wheel entry not found on TestPyPI")
        all_match = False

    # Check sdist
    if sdist_entries:
        existing_hash = sdist_entries[0].get("digests", {}).get("sha256", "")
        if existing_hash == sdist_hash:
            print(f"SDist hash matches existing TestPyPI artifact - will skip re-upload")
        else:
            print(f"ERROR: SDist hash mismatch!")
            print(f"  Existing TestPyPI hash: {existing_hash}")
            print(f"  Local hash:             {sdist_hash}")
            all_match = False
    else:
        print("ERROR: SDist entry not found on TestPyPI")
        all_match = False

    if all_match:
        print("PREFLIGHT: PASS - identical artifacts exist on TestPyPI, skipping publication")
        return 0
    else:
        print("PREFLIGHT: FAIL - existing artifacts have different hashes; failing closed")
        print("       To overwrite, remove existing artifacts from TestPyPI first")
        sys.exit(1)


if __name__ == "__main__":
    sys.exit(main())