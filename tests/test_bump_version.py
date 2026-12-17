"""Unit tests for scripts/bump_version.py — version computation logic.

Covers:
- next_version: computes the next YYYY.M.N counter from existing tags
- prerelease_version: produces the next release plus bK, incrementing K per beta tag
"""

from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

# ---------------------------------------------------------------------------
# Import the script module directly (it lives outside the package)
# ---------------------------------------------------------------------------

_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "bump_version.py"
_spec = importlib.util.spec_from_file_location("bump_version", _SCRIPT_PATH)
assert _spec is not None, f"Could not load spec from {_SCRIPT_PATH}"
assert _spec.loader is not None, "Module spec has no loader"
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

prerelease_version = _mod.prerelease_version
next_version = _mod.next_version


def _at(tags: list[str], when: datetime, fn):
    with patch.object(_mod, "get_existing_tags", return_value=tags), \
         patch.object(_mod, "datetime") as mock_dt:
        mock_dt.now.return_value = when
        return fn()


DEC = datetime(2026, 12, 15, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# prerelease_version
# ---------------------------------------------------------------------------


class TestPrereleaseVersion:
    """Verify that pre-release versions are the next release plus bK."""

    def test_first_beta_of_the_first_release(self):
        """With no tags at all, the first beta is the month's release 0, beta 0."""
        assert _at([], DEC, prerelease_version) == "2026.12.0b0"

    def test_beta_of_the_next_release(self):
        """A beta follows the month's highest release."""
        assert _at(["v2026.12.0"], DEC, prerelease_version) == "2026.12.1b0"

    def test_counter_increments(self):
        """Each beta of the same release increments the counter."""
        tags = ["v2026.12.0", "v2026.12.1b0", "v2026.12.1b1"]
        assert _at(tags, DEC, prerelease_version) == "2026.12.1b2"

    def test_betas_of_a_released_version_do_not_count(self):
        """Once a release is tagged, its betas no longer affect the next one."""
        tags = ["v2026.12.0b0", "v2026.12.0b1", "v2026.12.0"]
        assert _at(tags, DEC, prerelease_version) == "2026.12.1b0"

    def test_month_with_no_leading_zero(self):
        """Month numbers below 10 appear without a leading zero."""
        assert _at([], datetime(2027, 3, 1, tzinfo=timezone.utc), prerelease_version) == "2027.3.0b0"

    def test_home_assistant_accepts_and_orders_it(self):
        """HA's loader accepts the beta as CalVer, and it sorts between its neighbours."""
        av = pytest.importorskip("awesomeversion")
        AwesomeVersion, AwesomeVersionStrategy = av.AwesomeVersion, av.AwesomeVersionStrategy
        beta = AwesomeVersion("2026.12.1b0")
        assert beta.strategy == AwesomeVersionStrategy.CALVER
        assert AwesomeVersion("2026.12.0") < beta < AwesomeVersion("2026.12.1")


# ---------------------------------------------------------------------------
# next_version (existing behaviour — regression guard)
# ---------------------------------------------------------------------------


class TestNextVersion:
    """Verify that the regular release counter is unaffected by pre-release tags."""

    def test_no_tags_starts_counter_at_zero(self):
        """When no release tags exist, the first release is numbered 0."""
        assert _at([], DEC, next_version) == "2026.12.0"

    def test_existing_release_increments_counter(self):
        """A pre-existing release tag for the same month increments the counter."""
        assert _at(["v2026.12.0"], DEC, next_version) == "2026.12.1"

    def test_prerelease_tags_ignored_by_counter(self):
        """Beta tags are ignored when computing the next release."""
        assert _at(["v2026.12.0", "v2026.12.1b0"], DEC, next_version) == "2026.12.1"

    def test_new_month_restarts_the_counter(self):
        """Tags from an earlier month do not count."""
        assert _at(["v2026.12.3"], datetime(2027, 1, 2, tzinfo=timezone.utc), next_version) == "2027.1.0"

    def test_calver_is_newer_than_the_last_pre_public_build(self):
        """The first public CalVer version upgrades over 0.6.0 in HA."""
        av = pytest.importorskip("awesomeversion")
        assert av.AwesomeVersion("2026.12.0") > av.AwesomeVersion("0.6.0")
