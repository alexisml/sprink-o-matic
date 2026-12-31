"""Shared fixtures: one made-up site, used by every test."""
import re

import pytest
from sprink_o_matic.core import messages, trace
from sprink_o_matic.core.model import Settings

GENERIC = {
    "site": {"latitude": -30.0, "longitude": -60.0, "elevation_m": 10},
    "tariff": {"fixed": 100, "flat": [[5, 50], [10, 100]],
               "blocks": [[15, 10], [20, 30], [25, 40], [30, 50], [50, 60], ["inf", 70]],
               "whole_block_from": 15},
    "zones": [
        {"key": "lawn", "name": "Lawn", "valve": 1, "area_m2": 300, "estimate_lpm": 25,
         "watch_extreme": True, "due_mm": 9},
        {"key": "verge", "name": "Verge", "valve": 2, "area_m2": 200, "estimate_lpm": 25,
         "due_mm": 7},
    ],
    "budget": {"summer": 3000, "winter": 1500, "year": 15000,
               "et0_normal": [4.5, 3.8, 2.8, 1.8, 1.1, 0.8, 0.9, 1.2, 1.9, 2.6, 3.4, 4.2]},
    # a tank (F-227: unlimited is the default), counted by its button alone unless a test gives it more
    "supply": {"type": "tank"},
    "tank": {"capacity_l": 2000, "reserve_l": 1000, "house_lph": 20},
    # the soak has its own tests; the rest test one thing at a time. A 14-minute run maximum, as an install
    # updated from a 15-minute controller limit gets (Q-95): the passes the night tests count on
    "waits": {"soak_min": 0, "block_max_min": 14},
    # the absolute maximum per night (D-58), as an install stores it once: its default, 10 mm x 500 m2 x 1.2
    "night": {"max_l": 6000},
}


def shard(items: list, part: str) -> list:
    """Every n-th item from the k-th, for `part` = "k/n" with k from 0: the n parts are the whole list, each item
    once. A slow test's neighbours are often slow too (one test, many parameters), so the parts take alike."""
    k, n = (int(x) for x in part.split("/"))
    if not 0 <= k < n:
        raise pytest.UsageError(f"--shard {part}: k/n needs 0 <= k < n")
    return items[k::n]


def pytest_addoption(parser):
    parser.addoption("--shard", metavar="k/n", help="run only the k-th (from 0) of n parts of the tests, as CI does")


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    if part := config.getoption("--shard"):
        kept = shard(items, part)
        config.hook.pytest_deselected(items=[i for i in items if i not in set(kept)])
        items[:] = kept


# a figure put in a sentence as text: a number, money, a clock, a date, alone or before its unit
BARE = re.compile(r"[\d.,: -]*\d|\d{4}-\d\d-\d\d.*|.*(\$ ?[\d?]|\d ?(L|mm|min|%)(?!\w)).*")


@pytest.fixture(autouse=True)
def no_bare_figure_reaches_the_panel(monkeypatch):
    """Every test that asks what the panel gets also holds this: a figure in a sentence says what it is, or the panel
    couldn't write it as its user's profile says (D-90)."""
    marked = messages.marked

    def checked(x):
        said = marked(x)
        assert isinstance(x, messages.Figure) or said is not x or not BARE.fullmatch(x), f"a bare figure: {x!r}"
        return said
    monkeypatch.setattr(messages, "marked", checked)


UNIT = re.compile(r"\$|\d[ -]?(mm|L|min|m2|m²|km/h|%)(?!\w)")


@pytest.fixture(autouse=True)
def the_traces_have_bare_numbers(monkeypatch):
    """Every test that decides or waters a night also holds this: what a check found has no unit and no currency; the
    names of its inputs do (D-90)."""
    made = trace.Step.__init__

    def checked(self, *a, **kw):
        made(self, *a, **kw)
        assert not UNIT.search(f"{self.text} {self.effect}"), f"not bare: {self}"
    monkeypatch.setattr(trace.Step, "__init__", checked)


def plain(got):
    """What the panel gets with its marked figures as the plain text has them, for a test of what is said."""
    if isinstance(got, dict):
        return {k: plain(v) for k, v in got.items()}
    if isinstance(got, (list, tuple)):
        return [plain(v) for v in got]
    kinds = {"m": lambda v: str(messages.money(float(x) if (x := v.split("@")[0]) else None)), "p": "{}%".format,
             "w": lambda v: v.replace("T", " ")}
    return re.sub(r"⟦(\w):([^⟧]*)⟧", lambda m: kinds.get(m[1], str)(m[2]), got) if isinstance(got, str) else got


@pytest.fixture
def settings() -> Settings:
    """Made-up settings for a made-up site."""
    return Settings.from_dict(GENERIC)
