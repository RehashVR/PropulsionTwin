#!/usr/bin/env python3
"""Verify TestPyPI publication via JSON API.

Confirms the expected package version exists, both distribution filenames
are present, and their SHA256 hashes match the build artifacts.
"""

import json
import os
import sys
import urllib.request
import urllib.error

VERSION = os.environ.get("GITHUB_TAG_VERSION", "0.1.2")
API_URL = f"https://test.pypi.org/pypi/propulsiontwin/{VERSION}/json"

EXPECTED_WHEEL = f"propulsiontwin-{VERSION}-py3-none-any.whl"
EXPECTED_SDIST = f"propulsiontwin-{VERSION}.tar.gz"


def fetch_json(url):
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"ERROR: HTTP {e.code} fetching {url}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"ERROR: Failed to fetch {url}: {e}", file=sys.stderr)
        sys.exit(1)


def main():
    print(f"Querying TestPyPI API: {API_URL}")
    data = fetch_json(API_URL)

    info = data.get("info", {})
    api_name = info.get("name", "")
    api_version = info.get("version", "")

    if api_name != "propulsiontwin":
        print(f"ERROR: API package name mismatch: expected 'propulsiontwin', got '{api_name}'", file=sys.stderr)
        sys.exit(1)
    if api_version != VERSION:
        print(f"ERROR: API version mismatch: expected '{VERSION}', got '{api_version}'", file=sys.stderr)
        sys.exit(1)

    urls = data.get("urls", [])
    wheel_entries = [u for u in urls if u.get("filename") == EXPECTED_WHEEL]
    sdist_entries = [u for u in urls if u.get("filename") == EXPECTED_SDIST]

    if not wheel_entries:
        print(f"ERROR: Wheel '{EXPECTED_WHEEL}' not found on TestPyPI", file=sys.stderr)
        sys.exit(1)
    if not sdist_entries:
        print(f"ERROR: SDist '{EXPECTED_SDIST}' not found on TestPyPI", file=sys.stderr)
        sys.exit(1)

    wheel_hash = wheel_entries[0].get("digests", {}).get("sha256", "")
    sdist_hash = sdist_entries[0].get("digests", {}).get("sha256", "")

    # Compare with local build artifacts
    import hashlib
    dist_dir = "dist"

    def local_sha256(filename):
        h = hashlib.sha256()
        with open(os.path.join(dist_dir, filename), "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
        return h.hexdigest()

    local_wheel_hash = local_sha256(EXPECTED_WHEEL)
    local_sdist_hash = local_sha256(EXPECTED_SDIST)

    wheel_match = wheel_hash == local_wheel_hash
    sdist_match = sdist_hash == local_sdist_hash

    print(f"TestPyPI version: {api_version}")
    print(f"TestPyPI wheel: {EXPECTED_WHEEL} (hash: {wheel_hash[:16]}...) - local match: {wheel_match}")
    print(f"TestPyPI sdist: {EXPECTED_SDIST} (hash: {sdist_hash[:16]}...) - local match: {sdist_match}")

    if not wheel_match:
        print(f"ERROR: Wheel hash mismatch - TestPyPI: {wheel_hash}, local: {local_wheel_hash}", file=sys.stderr)
        sys.exit(1)
    if not sdist_match:
        print(f"ERROR: SDist hash mismatch - TestPyPI: {sdist_hash}, local: {local_sdist_hash}", file=sys.stderr)
        sys.exit(1)

    print("TestPyPI publication verification: PASSED")


if __name__ == "__main__":
    main()