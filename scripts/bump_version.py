#!/usr/bin/env python3
"""Generate the next calendar version (YYYY.M.N) based on git tags and the current date.

Versioning follows the Home Assistant convention:
  - YYYY = four-digit year
  - M    = month number (no leading zero)
  - N    = zero-based release counter within that month

Examples: 2026.12.0, 2026.12.1, 2027.1.0

A pre-release is the next release version plus a beta counter, in Home Assistant's own
style, so its loader accepts it and it sorts before that release:
  YYYY.M.NbK    (K counts from zero for each release)

Examples: 2026.12.1b0, 2026.12.1b1

Usage:
  python scripts/bump_version.py                         # print the next release version
  python scripts/bump_version.py --apply                 # also update manifest.json
  python scripts/bump_version.py --prerelease            # print the next pre-release version
  python scripts/bump_version.py --prerelease --apply    # also update manifest.json
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

MANIFEST_PATH = Path(__file__).resolve().parent.parent / "custom_components" / "sprink_o_matic" / "manifest.json"
TAG_PATTERN = re.compile(r"^v(\d{4})\.(\d{1,2})\.(\d+)$")


def get_existing_tags() -> list[str]:
    """Return all git tags in the repository."""
    result = subprocess.run(
        ["git", "tag", "--list", "v*"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip().splitlines() if result.returncode == 0 else []


def next_version() -> str:
    """Compute the next calendar version based on existing tags and the current UTC date."""
    now = datetime.now(tz=timezone.utc)
    year, month = now.year, now.month

    max_release = -1
    for tag in get_existing_tags():
        m = TAG_PATTERN.match(tag)
        if m and int(m.group(1)) == year and int(m.group(2)) == month:
            max_release = max(max_release, int(m.group(3)))

    return f"{year}.{month}.{max_release + 1}"


def update_manifest(version: str) -> None:
    """Write the new version into the integration manifest.json."""
    data = json.loads(MANIFEST_PATH.read_text())
    data["version"] = version
    MANIFEST_PATH.write_text(json.dumps(data, indent=2) + "\n")


def prerelease_version() -> str:
    """Compute the next pre-release: the next release version plus ``bK``.

    ``K`` is one more than the highest ``v<next>bK`` tag, or 0 when there is none.

    Examples::

        prerelease_version()  -> "2026.12.1b0"   # tags: v2026.12.0
        prerelease_version()  -> "2026.12.1b2"   # tags: v2026.12.0, v2026.12.1b0, v2026.12.1b1
    """
    release = next_version()
    beta = re.compile(r"^v" + re.escape(release) + r"b(\d+)$")
    betas = [int(m.group(1)) for tag in get_existing_tags() if (m := beta.match(tag))]
    return f"{release}b{max(betas, default=-1) + 1}"


def main() -> None:
    """Entry point."""
    apply = "--apply" in sys.argv
    version = prerelease_version() if "--prerelease" in sys.argv else next_version()

    if apply:
        update_manifest(version)
        print(f"Updated {MANIFEST_PATH} to {version}")
    else:
        print(version)


if __name__ == "__main__":
    main()
