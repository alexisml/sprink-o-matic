"""Soil and sprinkler types (F-235, D-60): suggestions in words, and nothing the integration does reads them."""
import datetime as dt

import pytest
from sprink_o_matic.core import fields as F
from sprink_o_matic.core import soil
from sprink_o_matic.core.messages import render
from sprink_o_matic.core.model import SOILS, SPRINKLERS, Settings, Site

from ..conftest import GENERIC
from .test_sim import run


def _with(site_soil=None, **zones) -> dict:
    """The example's settings, with the general soil and each zone's (soil, sprinkler)."""
    data = {**GENERIC, "site": {**GENERIC["site"], "soil": site_soil}}
    data["zones"] = [{**z, **dict(zip(("soil", "sprinkler"), zones.get(z["key"], ()), strict=False))}
                     for z in GENERIC["zones"]]
    return data


def _lines(data: dict) -> list[str]:
    return [render(m) for m in soil.says(data)]


def test_with_no_soil_set_the_whole_table_is_said():
    intro, *rows = _lines(_with())
    assert "suggestion" in intro.lower() and "flat ground" in intro and "60" in intro
    assert "spray heads that give about 38 mm an hour and rotors that give 25" in intro     # the rates they hold for
    assert rows == ["Clay: about 6–8 min with spray heads, 13 min with rotors.",
                    "Clay loam: about 12 min with spray heads, 19 min with rotors.",
                    "Loam: about 15 min with spray heads, 27 min with rotors.",
                    "Sandy loam: about 18 min with spray heads, 33 min with rotors.",
                    "Sand: about 26 min with spray heads, 60 min with rotors."]
    assert _lines({}) == _lines(_with(None, lawn=(None, "rotor"))) == [intro, *rows]      # no zones yet; no soil


def test_each_zone_gets_the_row_of_its_soil_and_one_figure_with_its_sprinkler_type():
    """D-50: a zone's own soil, else the general one."""
    assert _lines(_with("clay_loam", lawn=("sand", "rotor")))[1:] == [
        "Lawn (sand): about 60 min with rotors.",
        "Verge (clay loam): about 12 min with spray heads, 19 min with rotors."]
    assert _lines(_with("clay", lawn=(None, "spray"), verge=(None, "rotor")))[1:] == [
        "Lawn (clay): about 6–8 min with spray heads.", "Verge (clay): about 13 min with rotors."]


def test_a_zone_with_no_soil_leaves_the_whole_table_beside_the_others():
    lines = _lines(_with(None, lawn=("loam", "spray")))
    assert lines[1] == "Lawn (loam): about 15 min with spray heads." and len(lines) == 2 + len(SOILS)


def test_every_soil_has_a_figure_for_every_sprinkler_type():
    assert tuple(soil.LONGEST_RUN) == SOILS and all(tuple(v) == SPRINKLERS for v in soil.LONGEST_RUN.values())


def test_the_soil_set_is_kept_beside_home_assistants_location():
    home = Site(1.0, 2.0, 3.0)
    s = Settings.from_dict(F.resolve({**GENERIC, "site": {"soil": "clay"}}, home))
    assert (s.site.latitude, s.site.elevation_m, s.site.soil) == (1.0, 3.0, "clay")
    assert s.zone_setting("lawn", "soil") == "clay" and "soil" not in F.site_source({"site": {"soil": "clay"}})


@pytest.mark.parametrize("soils", SOILS)
def test_nothing_the_integration_does_changes_with_them(soils):
    first = dt.date(2026, 1, 10)
    plain, set_ = (run(Settings.from_dict(d), first, 8) for d in (
        GENERIC, _with(soils, lawn=("clay", "rotor"), verge=(None, "spray"))))
    assert plain.days == set_.days and plain.totals == set_.totals
