"""Nothing the integration knows is left out of the one list of what isn't fine (core/fine.py, D-73) unseen.

`fine.reasons` is worked out from the state and from what the Home Assistant layer reads for the view, and from nothing
else. So a source of trouble that a later release adds is a new field of one of the two, or a new repair: each is either
read by the list, or named here with why it isn't one. What this can't see is a trouble that is in neither, known to the
runtime alone and told nowhere."""
from __future__ import annotations

import ast
import dataclasses
import json

import pytest
from sprink_o_matic.core import fine, messages, view
from sprink_o_matic.core import state as S
from sprink_o_matic.core.model import Mode

from tests.core import test_view
from tests.core.test_home import live as _live  # noqa: F401 - the fixture
from tests.core.test_sim import settings as _settings  # noqa: F401 - the fixture
from tests.core.test_view import ROOT, scenes
from tests.core.test_view import after as _after  # noqa: F401 - the fixture

settings, after, live = _settings, _after, _live

BOOKS = "what was given, lost, counted or paid: the verdicts, the alert and the warnings are made from it"
SETUP = "about the page or who looks at it"
NO_TROUBLE = {
    S.State: {
        **dict.fromkeys((
            "installed", "last_hour", "runs", "learned", "meters", "extreme", "memory", "nights", "basis", "dry_tank",
            "forecast_rain", "forecast_since", "station_days", "rain_days", "rains", "filled_hours", "gaps",
            "rain_gaps", "water_l", "closed", "month_start", "gone", "opened", "dry_from", "need_said", "recap",
            "weekly_last", "probe_memory", "probe_watch", "probe_sure", "probe_rain", "late", "tank", "care"), BOOKS),
        **dict.fromkeys(("held", "options", "lost"), "what couldn't be used of what was stored: told by its warning"),
        "dismissed": "the person chose not to be told again",
        "forced": "a press for tonight, which the plan has in it"},
    view.Read: {
        **dict.fromkeys(("entry_id", "admin", "acts", "denied", "ids", "names"), SETUP),
        "dryness": "the probes' figures: the state has what they come to (`probe_now`)",
        **dict.fromkeys(("ahead", "ahead_from"), "the evaporation ahead: for the day a probe's reading is due"),
        "force": "what a press would do", "refused": "why a press is refused, said beside its button",
        "rain": "what falls, told in the last rain's figure",
        "night_after": "what a stop would leave, said in its question",
        "need": "what the month covers: what keeps it short is a warning"}}


def _spied(it, seen: set):
    """The same object, which notes the fields that are read of it."""
    kind, names = type(it), {f.name for f in dataclasses.fields(it)}

    def read(self, name):
        if name in names:
            seen.add(name)
        return object.__getattribute__(self, name)
    spy = object.__new__(type(kind.__name__, (kind,), {"__getattribute__": read}))
    spy.__dict__.update(it.__dict__)
    return spy


@pytest.fixture
def read_by_the_list(settings, after, live, monkeypatch):
    """The fields the list reads, over every scene the page is drawn in, and in Live before a night."""
    seen, was = {S.State: set(), view.Read: set()}, fine.reasons
    monkeypatch.setattr(fine, "reasons", lambda s, state, read: was(
        s, _spied(state, seen[S.State]), _spied(read, seen[view.Read])))
    scenes(settings, after)
    test_view._everyday(settings, dataclasses.replace(live[0], mode=Mode.LIVE), live[1])
    return seen


@pytest.mark.parametrize("kind", [S.State, view.Read])
def test_every_field_is_read_by_the_list_or_said_to_be_no_trouble(read_by_the_list, kind):
    known, seen = {f.name for f in dataclasses.fields(kind)}, read_by_the_list[kind]
    named = set(NO_TROUBLE[kind])
    assert sorted(known - seen - named) == [], "a new field: is it something that isn't fine? (core/fine.py)"
    assert (sorted(named - known), sorted(named & seen)) == ([], []), "gone, or read by the list after all"


# ---- the repairs: each is one of the warnings or of the inputs' repairs, which the list reads ----

INPUTS = {"disabled_entity", "missing_entity", "no_hourly_forecast", "no_run_time", "no_statistics"}
NO_PANEL = {"setup_failed"}                                                  # nothing is loaded: there is no page
PACKAGE = ROOT


def test_a_repair_is_raised_only_where_the_list_reads_them():
    """`check_repairs` raises the inputs' repairs (`Read.lacks`) and the warnings (`Read.warnings`)."""
    raises = {(p.name, f.name) for p in PACKAGE.rglob("*.py") for f in ast.walk(ast.parse(p.read_text()))
              if isinstance(f, ast.FunctionDef | ast.AsyncFunctionDef)
              and any(isinstance(n, ast.Attribute) and n.attr == "async_create_issue" for n in ast.walk(f))}
    assert {f for _, f in raises} == {"check_repairs", "_setup_failed"}, raises


def test_every_repair_is_a_warning_with_its_words_or_an_inputs():
    kinds = set(json.loads((PACKAGE / "strings.json").read_text())["issues"])
    for kind in kinds - INPUTS - NO_PANEL:
        assert f"panel.warn.{kind.removesuffix('_measured')}" in messages.EN, kind       # `Warn.repair`: one sentence
    assert INPUTS | NO_PANEL <= kinds
