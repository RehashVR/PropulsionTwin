#!/usr/bin/env python3
"""Verify TestPyPI publication via JSON API.

Confirms the expected package version exists, both distribution filenames
are present, and their SHA256 hashes match the build artifacts.

Retries HTTP 404 responses for up to 180 seconds with a 10-second interval
to account for eventual consistency after publication. Fails closed on
hash mismatches or persistent unavailability.
"""

import hashlib
import json
import os
import sys
import time
import urllib.request
import urllib.error

VERSION = os.environ.get("GITHUB_TAG_VERSION", "0.1.2")
API_URL = f"https://test.pypi.org/pypi/propulsiontwin/{VERSION}/json"

EXPECTED_WHEEL = f"propulsiontwin-{VERSION}-py3-none-any.whl"
EXPECTED_SDIST = f"propulsiontwin-{VERSION}.tar.gz"

RETRY_INTERVAL_SECONDS = 10
MAX_WAIT_SECONDS = 180


def fetch_json(url):
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e
    except Exception as e:
        print(f"ERROR: Failed to fetch {url}: {e}", file=sys.stderr)
        sys.exit(1)


def wait_for_version(deadline):
    """Poll the TestPyPI JSON API until the version appears or the deadline expires.

    Returns the parsed JSON data on success, or None if the deadline expires
    with persistent HTTP 404 responses.
    """
    attempt = 0
    while True:
        result = fetch_json(API_URL)
        if isinstance(result, dict):
            return result
        # result is an HTTPError
        if result.code != 404:
            print(f"ERROR: HTTP {result.code} fetching {API_URL}", file=sys.stderr)
            sys.exit(1)
        attempt += 1
        elapsed = time.monotonic()
        if elapsed >= deadline:
            print(
                f"ERROR: Version '{VERSION}' not found on TestPyPI after "
                f"{MAX_WAIT_SECONDS} seconds (HTTP 404 persisted)",
                file=sys.stderr,
            )
            sys.exit(1)
        remaining = deadline - elapsed
        wait_time = min(RETRY_INTERVAL_SECONDS, remaining)
        print(
            f"Attempt {attempt}: Version '{VERSION}' not yet on TestPyPI "
            f"(HTTP 404). Retrying in {wait_time:.0f}s..."
        )
        time.sleep(wait_time)


def wait_for_distributions(data, deadline):
    """Poll for both distribution entries until they appear or the deadline expires.

    Returns the parsed JSON data when both distributions are present, or None
    if the deadline expires with incomplete entries.
    """
    attempt = 0
    while True:
        wheel_entries = [
            u for u in data.get("urls", []) if u.get("filename") == EXPECTED_WHEEL
        ]
        sdist_entries = [
            u for u in data.get("urls", []) if u.get("filename") == EXPECTED_SDIST
        ]

        if wheel_entries and sdist_entries:
            return data

        attempt += 1
        elapsed = time.monotonic()
        if elapsed >= deadline:
            missing = []
            if not wheel_entries:
                missing.append(EXPECTED_WHEEL)
            if not sdist_entries:
                missing.append(EXPECTED_SDIST)
            print(
                f"ERROR: Distribution(s) not found on TestPyPI after "
                f"{MAX_WAIT_SECONDS} seconds: {', '.join(missing)}",
                file=sys.stderr,
            )
            sys.exit(1)

        missing_desc = []
        if not wheel_entries:
            missing_desc.append(EXPECTED_WHEEL)
        if not sdist_entries:
            missing_desc.append(EXPECTED_SDIST)
        print(
            f"Attempt {attempt}: Distribution(s) not yet indexed on TestPyPI: "
            f"{', '.join(missing_desc)}. Retrying in {RETRY_INTERVAL_SECONDS}s..."
        )
        time.sleep(RETRY_INTERVAL_SECONDS)

        # Re-fetch to get updated distribution list
        result = fetch_json(API_URL)
        if isinstance(result, dict):
            data = result
        else:
            print(
                f"ERROR: HTTP {result.code} while re-fetching {API_URL}",
                file=sys.stderr,
            )
            sys.exit(1)


def main():
    print(f"Querying TestPyPI API: {API_URL}")

    # Deadline-based retry window for initial version appearance
    deadline = time.monotonic() + MAX_WAIT_SECONDS
    data = wait_for_version(deadline)

    info = data.get("info", {})
    api_name = info.get("name", "")
    api_version = info.get("version", "")

    if api_name != "propulsiontwin":
        print(
            f"ERROR: API package name mismatch: expected 'propulsiontwin', got '{api_name}'",
            file=sys.stderr,
        )
        sys.exit(1)
    if api_version != VERSION:
        print(
            f"ERROR: API version mismatch: expected '{VERSION}', got '{api_version}'",
            file=sys.stderr,
        )
        sys.exit(1)

    # Wait for both distribution entries to be indexed
    data = wait_for_distributions(data, deadline)

    urls = data.get("urls", [])
    wheel_entries = [u for u in urls if u.get("filename") == EXPECTED_WHEEL]
    sdist_entries = [u for u in urls if u.get("filename") == EXPECTED_SDIST]

    wheel_hash = wheel_entries[0].get("digests", {}).get("sha256", "")
    sdist_hash = sdist_entries[0].get("digests", {}).get("sha256", "")

    # Compare with local build artifacts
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
        print(
            f"ERROR: Wheel hash mismatch - TestPyPI: {wheel_hash}, local: {local_wheel_hash}",
            file=sys.stderr,
        )
        sys.exit(1)
    if not sdist_match:
        print(
            f"ERROR: SDist hash mismatch - TestPyPI: {sdist_hash}, local: {local_sdist_hash}",
            file=sys.stderr,
        )
        sys.exit(1)

    print("TestPyPI publication verification: PASSED")


if __name__ == "__main__":
    main()