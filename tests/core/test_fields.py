"""The settings table (F-226, D-45): every setting is in it, and its checks and overrides."""
import contextlib
import copy
import json
import math
import pathlib
import random
import re
import signal

import pytest
from sprink_o_matic.core import fields as F
from sprink_o_matic.core import input_table, messages
from sprink_o_matic.core.model import Settings, Site

from tests.conftest import GENERIC

ES = json.loads((pathlib.Path(F.__file__).parents[1] / "messages" / "es.json").read_text())

HOME = Site(-30.0, -60.0, 10.0)


def test_every_setting_is_in_the_table_and_nothing_else():
    assert {f.path for f in F.FIELDS} == F.model_paths()


def test_every_row_is_in_a_group_and_its_key_is_unique():
    assert {f.group for f in F.FIELDS} == set(F.GROUPS)
    keys = [f.key for f in F.FIELDS]
    assert len(keys) == len(set(keys))
    assert all(f.key.replace("_", "").isalnum() for f in F.FIELDS)


def test_required_rows_are_those_without_a_default_but_the_site():
    """The site has no default in the model: Home Assistant's location stands in for it (F-222)."""
    for f in F.FIELDS:
        if f.group == "site":
            assert not f.required and f.nullable
        elif f.required:
            assert F.default(f) is None, f.path
        elif not f.nullable:
            assert F.default(f) is not None, f.path


def test_what_must_be_set_is_never_behind_the_advanced_switch():
    """F-232: a required row, a setting's or an input's, always shows; each input is on a page there is."""
    rows = [*F.FIELDS, *input_table.GLOBAL, *input_table.ZONE]
    assert not [r for r in rows if r.required and r.advanced]
    assert {i.page for i in input_table.GLOBAL} <= {*F.GROUPS, "inputs"}


def test_defaults_come_from_the_model():
    assert F.default(F.field("waits.gust_kmh")) == 25.0
    assert F.default(F.field("budget.summer_months")) == [1, 2, 3, 11, 12]
    assert F.default(F.field("window.start.at")) == "00:05:00" and F.default(F.field("window.start.sun")) is None
    assert [F.default(F.field(f"window.end.{k}")) for k in ("at", "sun", "offset_min", "latest")] == [
        None, "sunrise", -15.0, "07:00:00"]                     # 2026.12.0's window (F-220)
    assert F.default(F.field("zones.lawn.kc")) == 0.7
    assert F.default(F.field("tariff.fixed")) is None


def test_each_override_mark_has_its_zone_row_and_model_field():
    """D-50: a general row marked for zones has a zone row of the same name (empty: the general value),
    and the model resolves it (Settings.zone_setting)."""
    from sprink_o_matic.core import model
    marked = {f.name: f.path.split(".")[0] for f in F.FIELDS if f.zone_override}
    assert marked == model.OVERRIDES == {"soil": "site", "wind_mean_kmh": "waits", "gust_kmh": "waits",
                                         "rest_nights": "waits", "trust": "probes"}
    for name in marked:
        row = F.field(f"zones.*.{name}")
        assert row.nullable and not row.zone_override and F.default(row) is None


def test_the_stored_example_passes_every_row():
    data = copy.deepcopy(GENERIC)
    for f in F.FIELDS:
        for zone in ([z["key"] for z in data["zones"]] if f.per_zone else [None]):
            value = F.get(data, f.path, zone)
            if value is not None:
                assert F.check_value(f, F.parse(f, value)) is None, f.path
    assert F.check(data) == []


@pytest.mark.parametrize(("path", "raw", "code"), [
    ("budget.reading_day", 29, "out_of_range"),
    ("budget.reading_day", 0, "out_of_range"),
    ("budget.reading_day", 2.5, "bad_value"),
    ("waits.gust_kmh", -1, "out_of_range"),
    ("waits.gust_kmh", "fast", "bad_value"),
    ("waits.gust_kmh", "inf", "bad_value"),
    ("tank.capacity_l", 0, "out_of_range"),
    ("supply.type", "pond", "bad_value"),
    ("zones.lawn.area_m2", 0, "out_of_range"),
    ("zones.lawn.key", "Front Lawn", "bad_key"),
    ("budget.et0_normal", "1, 2, 3", "twelve_numbers"),
    ("budget.et0_normal", [1] * 11 + [25], "out_of_range"),
    ("budget.summer_months", [0, 13], "bad_value"),
    ("tariff.blocks", "10 5\n5 6", "bad_rows"),
    ("tariff.blocks", "10 5 4", "bad_value"),
    ("tariff.flat", [[5, -1]], "bad_rows"),
    ("supply_meter", "tank", "bad_value"),
    ("window.start.at", "25:00", "bad_value"),
    ("window.start.at", 1290, "bad_value"),             # 21:30 unquoted, as YAML reads it
    ("window.end.sun", "noon", "bad_value"),
    ("window.end.offset_min", -721, "out_of_range"),
    ("zones.lawn.watch_extreme", "yes", "bad_value"),
])
def test_a_bad_value_is_refused_with_its_reason(path, raw, code):
    data = copy.deepcopy(GENERIC)
    before = copy.deepcopy(data)
    f = F.field(path)
    problem = F.apply(data, f, raw, path.split(".")[1] if f.per_zone else None)
    assert problem and problem.code == code and problem.path == path
    assert data == before


def test_empty_removes_a_setting_so_its_default_applies():
    data = copy.deepcopy(GENERIC)
    assert F.apply(data, F.field("waits.soak_min"), None) is None
    assert "soak_min" not in data["waits"]
    assert F.apply(data, F.field("zones.*.due_mm"), "", "lawn") is None
    assert "due_mm" not in data["zones"][0]
    assert Settings.from_dict(data).waits.soak_min == 30.0


def test_typed_rows_months_and_monthly_numbers():
    data = copy.deepcopy(GENERIC)
    assert F.apply(data, F.field("tariff.flat"), "") is None and data["tariff"]["flat"] == []   # none: a value
    assert F.apply(data, F.field("tariff.blocks"), "15 10\n50: 60\ninf, 70") is None
    assert data["tariff"]["blocks"] == [[15.0, 10.0], [50.0, 60.0], ["inf", 70.0]]
    assert F.format_value(F.field("tariff.blocks"), data["tariff"]["blocks"]) == "15 10\n50 60\ninf 70"
    assert F.apply(data, F.field("budget.summer_months"), ["12", "1", "2"]) is None
    assert data["budget"]["summer_months"] == [1, 2, 12]
    assert F.apply(data, F.field("budget.et0_normal"), "1 2 3 4 5 6 7 8 9 10 11 12") is None
    assert F.format_value(F.field("budget.et0_normal"), data["budget"]["et0_normal"]).startswith("1, 2, 3")
    assert F.apply(data, F.field("window.start.at"), "1:30") is None
    assert data["window"]["start"] == {"at": "01:30:00"}           # a change to an edge starts from the default
    assert Settings.from_dict(data).tariff.blocks[-1][0] == math.inf


@pytest.mark.parametrize(("change", "code"), [
    (lambda d: d["zones"][1].update(key="lawn"), "duplicate_key"),
    (lambda d: d.update(zones=[]), "no_zones"),
    (lambda d: d["zones"][0].update(dose_min_mm=12, dose_max_mm=10), "dose_order"),
    (lambda d: d["zones"][0].update(soaked_pct=22, dry_pct=40), "probe_points_order"),
    (lambda d: d["zones"][0].update(soaked_pct=30, dry_pct=30), "probe_points_order"),
    (lambda d: d["tariff"].update(blocks=[[15, 10], [50, 60]]), "last_block_inf"),
    (lambda d: d["tariff"].update(blocks=[]), "last_block_inf"),
    (lambda d: d.update(window={"start": {"at": "21:00", "sun": "sunset"}}), "window_edge"),
    (lambda d: d.update(window={"end": {"offset_min": -30, "latest": "07:00"}}), "window_edge"),
    (lambda d: d["zones"][0].update(estimate_lpm=0), "out_of_range"),
    (lambda d: d["waits"].update(block_max_min=2, run_min=3), "out_of_range"),
    (lambda d: d["waits"].update(block_max_min=2), "out_of_range"),                  # the default shortest run
    (lambda d: d["waits"].update(gusts=2), "unknown"),
])
def test_checks_across_settings(change, code):
    data = copy.deepcopy(GENERIC)
    change(data)
    assert [p.code for p in F.check(data)] == [code]


def test_overrides_by_dotted_path():
    out = F.override(GENERIC, {"waits.gust_kmh": 30, "zones.verge.kc": "0.9", "budget.reading_day": None})
    s = Settings.from_dict(out)
    assert s.waits.gust_kmh == 30 and s.zone("verge").kc == 0.9 and s.budget.reading_day == 1
    assert GENERIC["waits"].get("gust_kmh") is None                     # the input is left alone


@pytest.mark.parametrize("stored", [None, {"at": "22:00"}, {"at": "22:00", "offset_min": 10}], ids=str)
@pytest.mark.parametrize("changes", [
    {"window.start.at": None, "window.start.sun": "sunset"}, {"window.start.sun": "sunset", "window.start.at": None}],
    ids=["emptied first", "emptied last"])
def test_a_clock_time_emptied_for_a_sun_event_stays_empty(stored, changes):
    """The default edge's 00:05 came back between the two."""
    settings = GENERIC | ({"window": {"start": stored}} if stored else {})
    start = F.override(settings, changes)["window"]["start"]
    assert start == {"sun": "sunset"} | ({"offset_min": 10} if stored and "offset_min" in stored else {})


def test_a_clock_time_emptied_alone_gives_the_default_one_and_mends_no_other_edge():
    settings = GENERIC | {"window": {"start": {"at": "22:00", "offset_min": 10}}}
    assert F.override(settings, {"window.start.at": None})["window"]["start"] == {"at": "00:05:00", "offset_min": 10}
    broken = GENERIC | {"window": {"end": {"offset_min": 10}}}
    with pytest.raises(F.Refused, match="window.end.at"):
        F.override(broken, {"window.start.at": None})


@pytest.mark.parametrize(("changes", "says"), [
    ({"waits.gusts": 30}, "waits.gusts: no such setting"),
    ({"zones.*.kc": 1}, "zones.*.kc: names no zone of these settings"),
    ({"zones.pool.kc": 1}, "zones.pool.kc: names no zone of these settings"),
    ({"budget.reading_day": 31, "waits.gust_kmh": -2},
     r"budget.reading_day: out of range \(from 1 to 28\); waits.gust_kmh: out of range \(from 0 to 200 km/h\)"),
    ({"waits.block_max_min": 2}, r"waits.block_max_min: out of range \(from 3 to 120 min\)"),
    ({"window.start.sun": "sunset"}, "window.start.at: a clock time or a sunrise or sunset: exactly one"),
])
def test_a_refused_override_names_each_path(changes, says):
    with pytest.raises(ValueError, match="^" + says.replace("*", r"\*")):
        F.override(GENERIC, changes)


def test_a_refusal_carries_its_problems():
    """`Refused` is a ValueError (its text in English) with each problem, for callers that put it in words."""
    with pytest.raises(F.Refused) as err:
        F.override(GENERIC, {"budget.reading_day": 31, "zones.lawn.key": "grass"})
    assert [(p.path, p.code) for p in err.value.problems] == [("budget.reading_day", "out_of_range"),
                                                              ("zones.lawn.key", "bad_key")]
    assert isinstance(err.value, ValueError) and \
        str(err.value).startswith("budget.reading_day: out of range (from 1 to 28); ")


def test_an_override_with_new_only_is_refused_only_for_what_it_adds():
    """`new_only` checks the whole as a form save does (new_problems): a stored value a newer check refuses
    doesn't refuse an unrelated change, but a change that adds a problem still is refused."""
    stored = copy.deepcopy(GENERIC)
    stored["waits"]["gust_kmh"] = 250                              # loads; the row refuses it now
    with pytest.raises(F.Refused):
        F.override(stored, {"budget.summer": 50})
    assert F.override(stored, {"budget.summer": 50}, new_only=True)["budget"]["summer"] == 50
    with pytest.raises(F.Refused) as err:
        F.override(stored, {"waits.wind_mean_kmh": -1}, new_only=True)
    assert [p.path for p in err.value.problems] == ["waits.wind_mean_kmh"]


def test_the_site_defaults_to_home_assistants_location():
    data = {k: v for k, v in copy.deepcopy(GENERIC).items() if k != "site"}
    home = HOME
    assert Settings.from_dict(F.resolve(data, home)).site == home
    assert F.site_source(data) == dict.fromkeys(("latitude", "longitude", "elevation_m"), "home")
    data["site"] = {"elevation_m": 5}
    assert Settings.from_dict(F.resolve(data, home)).site == Site(HOME.latitude, HOME.longitude, 5.0)
    assert F.site_source(data)["elevation_m"] == "settings"
    assert F.site_far(data, home) is None


def test_a_site_far_from_home_is_flagged():
    home = Site(-30.0, -60.0)                                   # the shared made-up site (tests/conftest.py)
    assert F.distance_km(home, Site(-30.0, -59.8)) == pytest.approx(19.26, abs=0.1)
    assert F.site_far({"site": {"latitude": -30.0, "longitude": -59.8}}, home) == pytest.approx(19.26, abs=0.1)
    assert F.site_far({"site": {"latitude": -30.02, "longitude": -60.0}}, home) is None          # 2.2 km


# ---- review fixes ----

def _random_settings(rng):
    """GENERIC with arbitrary valid floats in every number, row and monthly field."""
    data = copy.deepcopy(GENERIC)
    for f in F.FIELDS:
        zones = [z["key"] for z in data["zones"]] if f.per_zone else [None]
        for zone in zones:
            if f.kind == "number" and f.path not in ("waits.block_max_min", "waits.run_min", "zones.*.dose_min_mm",
                                                     "zones.*.dose_max_mm", "zones.*.estimate_lpm"):
                low, high = (f.low if f.low is not None else 0), (f.high if f.high is not None else 1e7)
                F.apply(data, f, rng.uniform(low + 1e-9, high), zone)
    data["tariff"]["blocks"] = [[rng.uniform(0, 1e7) * (i + 1), rng.uniform(0, 1e3)] for i in range(3)] + [
        ["inf", rng.uniform(0, 1e3)]]
    data["tariff"]["blocks"][:3] = sorted(data["tariff"]["blocks"][:3])
    data["tariff"]["flat"] = [[1234567.0, 61.2345678]]
    data["budget"]["et0_normal"] = [rng.uniform(0, 20) for _ in range(12)]
    data["budget"]["rain_normal"] = [rng.uniform(0, 1000) for _ in range(12)]
    for z in data["zones"]:                                   # F-221: soaked reads above dry
        z["soaked_pct"], z["dry_pct"] = sorted((z["soaked_pct"], z["dry_pct"]), reverse=True)
        z["soaked_pct"] += 1e-6 if z["soaked_pct"] == z["dry_pct"] else 0
    assert F.check(data) == [], F.check(data)
    return data


def test_rows_and_monthly_numbers_round_trip_exactly():
    import random
    rng = random.Random(7)
    for _ in range(200):
        data = _random_settings(rng)
        for path in ("tariff.blocks", "tariff.flat", "budget.et0_normal", "budget.rain_normal"):
            f = F.field(path)
            value = F.get(data, path)
            assert F.parse(f, F.format_value(f, value)) == F.parse(f, value), path
    f = F.field("budget.et0_normal")
    assert F.format_value(f, [3.1415926, 2.0] + [1] * 10).startswith("3.1415926, 2, 1")


def test_only_what_differs_from_the_default_is_stored():
    data = copy.deepcopy(GENERIC)
    data["waits"] |= {"gust_kmh": 25.0, "soak_min": 0}               # the default, and not
    data["zones"][0] |= {"kc": 0.7, "watch_extreme": False}
    data["window"] = {"start": "00:05:00", "latest_end": "07:00:00", "before_sunrise_min": 15}
    out = F.minimal(data)
    assert out["waits"] == {"soak_min": 0, "block_max_min": 14}
    assert "kc" not in out["zones"][0] and "watch_extreme" not in out["zones"][0] and out["zones"][0]["key"] == "lawn"
    assert "window" not in out and out["tariff"] == data["tariff"]
    assert Settings.from_dict(out) == Settings.from_dict(data)
    assert F.minimal(out) == out


def test_check_holds_every_value_to_its_row():
    """The YAML route too: a value out of its row's range is refused, not only the cross checks."""
    data = copy.deepcopy(GENERIC)
    data["zones"][0]["area_m2"] = 0
    data["budget"]["reading_day"] = 31
    assert messages.render(F.refusal(F.check(data))) == (
        "zones.lawn.area_m2: out of range (from 0.01 to 100000 m²); budget.reading_day: out of range (from 1 to 28)")


@pytest.mark.parametrize("rows", ["15 10\ninf inf", "15 inf\ninf 10", "inf 1e300"])
@pytest.mark.parametrize("path", ["tariff.flat", "tariff.blocks"])
def test_a_price_without_end_is_refused(path, rows):
    f = F.field(path)
    p = F.check_value(f, F.parse(f, rows))
    assert p.code == "bad_rows" and "each price a number up to" in messages.render(F.reason(p))


@pytest.mark.parametrize(("path", "value", "says"), [
    ("tariff.fixed", 2e12, "from 0 to 1e+12"), ("zones.*.estimate_lpm", 0.005, "from 0.01 to")])
def test_a_number_no_bill_or_zone_has_is_refused(path, value, says):
    assert says in messages.render(F.reason(F.check_value(F.field(path), value)))


def _numbers(value, as_):
    """The same settings with each number through `as_`."""
    if isinstance(value, dict):
        return {k: _numbers(v, as_) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_numbers(v, as_) for v in value]
    return as_(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else value


@pytest.mark.parametrize("raw, stored", [(8, "8"), (8.0, "8"), ("8", "8"), ("8.0", "8"), (8.5, "8.5"), (0.0, "0"),
                                         (-0.0, "0"), (-15.0, "-15"), (2.0 ** 60, "1.152921504606847e+18")])
def test_a_whole_number_is_stored_as_it_was_typed(raw, stored):
    """Home Assistant's forms send 8.0 for 8. One too long for a page stays as it is, to be refused by its range."""
    assert json.dumps(F.parse(F.field("waits.gust_kmh"), raw)) == stored


def test_whole_numbers_are_whole_in_lists_rows_and_defaults_too():
    assert json.dumps(F.parse(F.field("tariff.blocks"), [[15.0, 10.5], ["inf", 60.0]])) == '[[15, 10.5], ["inf", 60]]'
    assert json.dumps(F.parse(F.field("budget.et0_normal"), [1.0] * 11 + [2.5])) == json.dumps([1] * 11 + [2.5])
    assert json.dumps(F.default(F.field("window.end.offset_min"))) == "-15"


def test_settings_stored_with_decimals_load_the_same_and_are_stored_whole():
    """What earlier releases stored: every number a decimal one."""
    old = {**_numbers(GENERIC, float), "site": GENERIC["site"]}
    assert "due_mm" in str(old) and old != str(GENERIC)
    before, after = F.resolve(old, HOME), F.resolve(GENERIC, HOME)
    assert json.dumps(before) == json.dumps(after)
    assert Settings.from_dict(before) == Settings.from_dict(old) == Settings.from_dict(GENERIC)
    assert json.dumps(F.minimal(old)) == json.dumps(F.minimal(GENERIC))              # a save, whichever part it changes
    assert not re.search(r"\.0\b", json.dumps(F.minimal(old)))


@pytest.mark.parametrize("raw", [5e-324, -1e-10, "1e-300"])
def test_a_number_next_to_zero_is_zero(raw):
    """A real garden has none, and a need divided by one is infinite."""
    assert F.parse(F.field("tank.fill_lpm"), raw) == 0 == F.parse(F.field("waits.gust_kmh"), raw)
    assert F.parse(F.field("tariff.flat"), [["inf", raw]]) == [["inf", 0]]
    weight = F.field("zones.*.weight")
    assert F.check_value(weight, F.parse(weight, raw)).code == "out_of_range"           # above 0


def test_a_zone_of_one_slow_dripper_is_taken():
    assert F.check_value(F.field("zones.*.estimate_lpm"), 1 / 60) is None                  # 1 L an hour


def test_a_price_lost_by_the_store_is_shown_to_be_typed_again():
    """An infinite price is stored as null: the form opens, and asks for that number."""
    f = F.field("tariff.blocks")
    assert F.format_value(f, [[15, 10], ["inf", None]]) == "15 10\ninf ?"
    with pytest.raises(ValueError, match="a number"):
        F.parse(f, "inf ?")


@pytest.mark.parametrize(("change", "says"), [
    (lambda d: d["waits"].update(gust_kmh="windy"), "waits.gust_kmh: un número"),
    (lambda d: d["waits"].update(gust_kmh=float("inf")), "waits.gust_kmh: un número"),
    (lambda d: d["budget"].update(reading_day=1.5), "budget.reading_day: un número entero"),
    (lambda d: d["budget"].update(summer_months=[13]), "budget.summer_months: meses de 1 a 12"),
    (lambda d: d.update(window={"start": {"at": 1290}}), "window.start.at: las horas van entre comillas"),
    (lambda d: d.update(window={"start": {"at": "late"}}), "window.start.at: una hora, como H:MM"),
    (lambda d: d["tariff"].update(blocks="15"), "tariff.blocks: cada fila dos números: hasta dónde"),
    (lambda d: d["tariff"].update(blocks=5), "tariff.blocks: cada fila dos números: hasta dónde"),
    (lambda d: d["tariff"].update(blocks=[[15, 10], [5, 60], ["inf", 9]]), "tariff.blocks: el límite de cada fila"),
    (lambda d: d["tariff"].update(blocks=[[15, -1], ["inf", 9]]), "tariff.blocks: ningún número negativo"),
    (lambda d: d["zones"][0].update(name=["Lawn"]), "zones.lawn.name: un texto"),
    (lambda d: d.update(zones=[*d["zones"], d["zones"][0] | {"name": "Pots"}]),
     "zones: claves de zona usadas dos veces: lawn"),
    (lambda d: d.update(zones=5), "zones: una lista de zonas"),
    (lambda d: d.update(waits=5), "waits: un mapa de sus ajustes"),
    (lambda d: d["waits"].update(gusts=2), "waits.gusts: no existe ese ajuste"),
])
def test_a_refused_value_says_what_it_should_be_in_spanish_too(change, says):
    data = copy.deepcopy(GENERIC)
    change(data)
    assert messages.render(F.refusal(F.check(data)), ES).startswith(says)


def test_a_price_of_zero_is_fine():
    data = copy.deepcopy(GENERIC)
    data["tariff"] = {"fixed": 0, "flat": [], "blocks": [["inf", 0]]}
    assert F.check(data) == []


def test_problems_already_stored_are_not_new():
    old = copy.deepcopy(GENERIC)
    old["window"] = {"start": {"at": "06:00:00", "sun": "sunset"}}
    new = copy.deepcopy(old)
    new["zones"][0] |= {"dose_min_mm": 12, "dose_max_mm": 10}
    assert [p.code for p in F.new_problems(old, old)] == []
    assert [p.code for p in F.new_problems(old, new)] == ["dose_order"]


@pytest.mark.parametrize(("changes", "says"), [
    ({"zones.lawn.key": "grass"}, "zones.lawn.key: a zone's key: .* it can't be changed"),
    ({"zones.lawn.name": {"a": 1}}, "zones.lawn.name: text"),
    ({"zones.lawn.name": ["Lawn"]}, "zones.lawn.name: text"),
])
def test_an_override_doesnt_rename_a_zone_or_take_a_dict_as_text(changes, says):
    with pytest.raises(ValueError, match="^" + says):
        F.override(GENERIC, changes)


# ---- F-225: zone keys by number ----

def test_zone_keys_are_numbered_and_no_number_is_given_twice():
    assert [F.zone_number(k) for k in ("zone_3", "zone_12", "lawn", "zone_", "zone_x", None)] == [3, 12, 0, 0, 0, 0]
    assert F.next_zone_key([{"key": "lawn"}], 0) == ("zone_1", 1)
    assert F.next_zone_key([{"key": "zone_2"}], 0) == ("zone_3", 3)
    assert F.next_zone_key([{"key": "lawn"}], 4) == ("zone_5", 5)        # zone_4 removed since: not given again


def test_a_pasted_zone_without_a_key_is_numbered_and_a_new_key_refused():
    data = {"zones": [{"key": "lawn", "name": "Lawn"}, {"name": "Back"}, {"key": "", "name": "Side"}]}
    out, used, problems = F.number_zones(data, {"lawn"}, 2)
    assert [z["key"] for z in out["zones"]] == ["lawn", "zone_3", "zone_4"] and used == 4 and not problems
    assert data["zones"][1] == {"name": "Back"}                                # a copy
    renamed = {"zones": [{"key": "front", "name": "Lawn"}]}
    _, _, problems = F.number_zones(renamed, {"lawn"}, 0)
    assert [(p.path, p.code) for p in problems] == [("zones.front.key", "key_given")]
    out, used, problems = F.number_zones(renamed, None, 0)                    # a new entry: kept
    assert out == renamed and used == 0 and not problems
    assert F.number_zones({"zones": [{"key": "zone_7"}]}, None, 0)[1] == 7          # a kept number counts


def test_two_zones_with_one_name_are_refused():
    data = copy.deepcopy(GENERIC)
    data["zones"][1]["name"] = " lawn"
    assert [(p.path, p.code) for p in F.check(data)] == [("zones.verge.name", "duplicate_name")]


def test_malformed_zones_and_a_missing_name_are_refused_not_a_crash():
    """Review of F-225: pasted YAML can be anything; each is refused with a reason."""
    assert [p.code for p in F.check(["x"])] == ["bad_value"]
    data = copy.deepcopy(GENERIC)
    assert [p.code for p in F.check({**data, "zones": ["x"]})] == ["bad_value"]
    assert [p.code for p in F.check({**data, "zones": {"a": 1}})] == ["bad_value"]
    data["zones"][1]["name"] = "  "
    assert [(p.path, p.code) for p in F.check(data)] == [("zones.verge.name", "missing_name")]
    _, _, problems = F.number_zones({"zones": [{"key": ["a"]}, {"key": {"b": 1}}]}, {"lawn"}, 0)
    assert [(p.path, p.code) for p in problems] == [("zones.1.key", "bad_key"), ("zones.2.key", "bad_key")]
    assert F.number_zones(["x"], {"lawn"}, 0) == (["x"], 0, [])


@pytest.mark.parametrize("change", [
    {"tariff": 5}, {"tariff": {"fixed": 0, "flat": [], "blocks": [[]]}}, {"zones.0.dose_min_mm": [1]},
    {"zones.0.soaked_pct": "a"}])
def test_odd_pasted_values_are_refused_not_a_crash(change):
    data = copy.deepcopy(GENERIC)
    for k, v in change.items():
        if k.startswith("zones."):
            _, i, name = k.split(".")
            data["zones"][int(i)][name] = v
        else:
            data[k] = v
    assert F.check(data)


# ---- anything pasted as YAML -----------------------------------------------------------------------------

MALFORMED = {"empty": "", "null": None, "an empty list": [], "a list": [[1]], "a mapping": {"a": 1}, "a word": "x y",
             "yes": True, "no number": math.nan, "past every number": 10 ** 400}


def _fits(f: F.Field, value) -> bool:
    """The malformed values that are some row's own: none where none is a value, a name of any text."""
    return (value is None and f.nullable) or (value in ("", []) and f.kind == "rows") or \
        (value == [] and f.kind == "months") or (value is True and f.kind == "boolean") or \
        (value == "x y" and f.kind == "text")


def _pasted(f: F.Field, value, key="lawn") -> tuple[dict, str]:
    """The example with one value put at a row's place, and its path."""
    data = copy.deepcopy(GENERIC)
    data["zones"][0]["key"] = key
    *above, name = f.path.split(".")
    node = data["zones"][0] if f.per_zone else data
    for part in above if not f.per_zone else ():
        node = node.setdefault(part, {})
    node[name] = value
    return data, f"zones.{key}.{name}" if f.per_zone else f.path


def _refused(data: dict, *paths: str) -> None:
    """Refused, naming each path with a sentence in both languages, and nothing of Python's in either."""
    problems = F.check(data)
    assert set(paths) <= {p.path for p in problems}, (paths, problems)
    en, es = messages.render(F.refusal(problems)), messages.render(F.refusal(problems), ES)
    assert en != es
    for said in (en, es):
        assert all(f"{p}: " in said for p in paths), said
        assert not re.search(r"Error|__|argument|NoneType|problem\.|options\.|[{}]", said), said


@pytest.mark.parametrize("said", MALFORMED)
@pytest.mark.parametrize("f", F.FIELDS, ids=lambda f: f.path)
def test_a_malformed_value_anywhere_is_refused_by_its_place(f, said):
    value = MALFORMED[said]
    data, path = _pasted(f, value)
    if f.kind == "key":                             # a zone with no usable key is told by its place in the list
        path = "zones.x y.key" if said == "a word" else "zones.1.key"
    if _fits(f, value):
        across = {"last_block_inf", "window_edge"} | ({"required"} if path == "tank.capacity_l" else set())
        plain, problems = F.read(data)
        assert path not in {p.path for p in problems if p.code not in across}
        assert problems or Settings.from_dict(F.resolve(plain, HOME))             # what is taken, the model loads
    else:
        _refused(data, path)


@pytest.mark.parametrize("f", [f for f in F.FIELDS if f.per_zone and f.kind != "key"], ids=lambda f: f.path)
def test_a_zones_key_with_a_dot_is_refused_with_the_zones_other_problems(f):
    data, path = _pasted(f, [[1]], key="front.lawn")
    _refused(data, path, "zones.front.lawn.key")


@pytest.mark.parametrize("f", [f for f in F.FIELDS if f.required and f.kind != "key"], ids=lambda f: f.path)
def test_a_required_setting_left_out_is_named(f):
    data, path = _pasted(f, None)
    del (data["zones"][0] if f.per_zone else data[f.path.split(".")[0]])[f.name]
    _refused(data, path)
    assert [p.path for p in F.check(data)] == [path]


SECTIONS = sorted({f.path.split(".")[0] for f in F.FIELDS if "." in f.path} - {"zones"})


@pytest.mark.parametrize("section", [*SECTIONS, "window.start", "window.end"])
def test_a_section_that_is_no_mapping_is_refused(section):
    *above, name = section.split(".")
    for value in (5, True, None, [], [1]) if above else (5, True, None, [], [1], "", "x"):
        data = copy.deepcopy(GENERIC)
        node = data.setdefault(above[0], {}) if above else data
        node[name] = value
        _refused(data, section)


@pytest.mark.parametrize("section", ["budget", "tariff"])
def test_a_required_section_left_out_names_each_setting_of_it(section):
    data = {k: v for k, v in GENERIC.items() if k != section}
    _refused(data, *(f.path for f in F.FIELDS if f.required and f.path.startswith(f"{section}.")))


@pytest.mark.parametrize("name", ["aera_m2", "waits.gust_kmh", 7])
@pytest.mark.parametrize("section", ["", *SECTIONS, "zones", "window.start"])
def test_a_misspelt_name_is_refused_where_it_is(section, name):
    data = copy.deepcopy(GENERIC)
    node = data["zones"][1] if section == "zones" else data
    for part in section.split(".") if section not in ("", "zones") else ():
        node = node.setdefault(part, {})
    node[name] = 2
    _refused(data, {"": "", "zones": "zones.verge."}.get(section, f"{section}.") + str(name))


@pytest.mark.parametrize("name", ["latest_end", "before_sunrise_min"])
@pytest.mark.parametrize("value", ["x", None, [], {"a": 1}, 10 ** 400])
def test_the_old_windows_names_are_refused_like_the_rest(name, value):
    data = {**GENERIC, "window": {name: value}}
    _refused(data, f"window.{name}")


# ---- stored settings that don't load ---------------------------------------------------------------------

STORED = MALFORMED | {"a decimal": 1.5, "a long text": "x" * 500, "zero": 0, "below zero": -5}


def _opens(data) -> list[F.Problem]:
    """What can't be used is left out, so that nothing is left that no field can show; the rest stays."""
    before = repr(data)
    plain, _, out = F.usable(data, 0)
    assert repr(data) == before                                   # a copy: nothing stored changes
    assert not [p for p in F.check(plain) if p.code == "unknown"]
    for f in F.FIELDS:
        for zone in [z["key"] for z in plain.get("zones") or []] if f.per_zone else [None]:
            shown = F.format_value(f, F.shown(plain, f, zone))
            assert f.kind == "months" or not isinstance(shown, (list, dict))
            assert shown in (None, "") or f.kind != "choice" or shown in f.choices
            assert shown in (None, "") or f.kind != "time" or F.parse(f, shown)
    for table in (messages.EN, ES):
        assert not re.search(r"Error|__|problem\.|options\.|[{}]", messages.render(F.refusal(out), table).split("(")[0])
    return out


@pytest.mark.parametrize("said", STORED)
@pytest.mark.parametrize("f", F.FIELDS, ids=lambda f: f.path)
def test_what_is_stored_at_any_setting_is_shown_or_left_out_and_named(f, said):
    data, path = _pasted(f, STORED[said])
    refused = {p.path for p in F.check(data) if p.code == "bad_value"
               and (f.nullable or STORED[said] not in (None, "", []))}
    left = {p.path: p for p in _opens(data)}
    if f.kind == "key":
        assert list(left) == ([] if said == "a long text" else ["zones.zone_1.key"])
    else:
        assert refused == set(left)                             # what is only out of range, or missing, stays
        assert all("(stored: " in messages.render(p.why) and len(messages.render(p.why)) < 200 for p in left.values())
        assert F.usable(data, 0)[0]["zones"][1] == GENERIC["zones"][1]       # and nothing else goes


@pytest.mark.parametrize("value", STORED.values(), ids=STORED)
@pytest.mark.parametrize("section", ["", *SECTIONS, "zones", "window.start", "window.end"])
def test_a_section_of_any_shape_is_left_out_whole(section, value):
    data = copy.deepcopy(GENERIC)
    *above, name = section.split(".")
    if section:
        (data.setdefault(above[0], {}) if above else data)[name] = value
    _opens(data if section else value)


def test_what_a_newer_release_stored_is_left_out_by_its_name():
    data = copy.deepcopy(GENERIC)
    data |= {"later": {"a": 1}, 7: 1, "tank.x": 1}
    data["waits"] |= {"later.on": 3}
    data["zones"][1] |= {"later": True}
    assert {p.path for p in _opens(data)} == {"later", "7", "tank.x", "waits.later.on", "zones.verge.later"}
    assert F.usable(data, 0)[0] == GENERIC


def test_a_price_lost_stays_for_its_field_and_rows_of_anything_else_go():
    data = copy.deepcopy(GENERIC)
    data["tariff"]["flat"] = [[5, None], [10, 100]]
    assert F.usable(data, 0) == (data, 0, [])
    data["tariff"]["fixed"] = None
    assert not F.unusable(data) and [p.path for p in F.check(data)] == ["tariff.fixed", "tariff.flat"]
    data["tariff"]["flat"] = [["x", None], [10, 100]]
    assert [p.path for p in _opens(data)] == ["tariff.flat"]


def test_a_name_that_starts_like_another_is_the_one_taken_out():
    data = copy.deepcopy(GENERIC)
    data["zones"] = [z | {"key": k} for z, k in zip(data["zones"], ("a", "a_b"), strict=True)]
    data["zones"][1] |= {"later": 1}
    plain, _, out = F.usable(data, 0)
    assert [p.path for p in out] == ["zones.a_b.later"] and "later" not in plain["zones"][1]


def test_zones_that_arent_zones_go_and_those_without_a_key_are_numbered():
    data = copy.deepcopy(GENERIC)
    lawn, verge = data["zones"]
    data["zones"] = [lawn, "x", verge | {"key": 3}, verge | {"key": None}, None]
    plain, used, out = F.usable(data, 4)
    assert [z["key"] for z in plain["zones"]] == ["lawn", "zone_5", "zone_6"] and used == 6
    assert [p.path for p in out] == ["zones.zone_5.key", "zones.zone_6.key", "zones"]
    assert "(stored: ['x', None])" in messages.render(out[-1].why)


@contextlib.contextmanager
def _within(seconds: float):
    """Fails instead of hanging: what never ends here would stop Home Assistant whole."""
    def late(*_):
        raise AssertionError(f"not done in {seconds} s")
    was = signal.signal(signal.SIGALRM, late)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, was)


NAMES = ["zones", "key", "name", "tank", "home", "window", "start", "at", "waits", "gust_kmh", "later", "zones.lawn",
         "zones.1", "a.b", "", 7, "latest_end"]
ODD = [[], {}, None, "x", 5, [1], [{"key": "lawn"}], [{"key": "a", "zones": []}], [{}, "x"], {"zones": [{"key": "a"}]},
       {"zones": {"zones": [{"zones": []}]}}, {"at": {"at": "21:00"}}, {"key": {"key": "a"}}]


def _mappings(node):
    """Every mapping of the settings, at every depth, and one five deeper than any."""
    if isinstance(node, dict):
        yield node
        for v in list(node.values()):
            yield from _mappings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _mappings(v)


def _deep() -> dict:
    data = copy.deepcopy(GENERIC)
    data["later"] = {"a": {"b": {"c": {"d": {}}}}}
    data["window"] = {"start": {"at": "22:00"}, "end": {"sun": "sunrise"}}
    data["tank"] = {"reserve_l": 1, "deep": {"er": {}}}
    return data


@pytest.mark.parametrize("name", NAMES, ids=repr)
def test_a_known_or_unknown_name_anywhere_is_left_out_and_it_ends(name):
    """Any name, misplaced in any part and at any depth, with any value under it."""
    for value in ODD:
        for i in range(len(list(_mappings(_deep())))):
            data = _deep()
            list(_mappings(data))[i][name] = copy.deepcopy(value)
            with _within(5):
                _opens(data)


@pytest.mark.parametrize("seed", range(40))
def test_settings_of_any_shape_open_and_it_ends(seed):
    """Whole trees of known and unknown names, repeated and misplaced at every depth."""
    rng = random.Random(seed)

    def tree(depth: int):
        kind = rng.random() if depth else 1
        if kind < 0.5:
            return {rng.choice(NAMES + SECTIONS): tree(depth - 1) for _ in range(rng.randrange(5))}
        if kind < 0.7:
            return [tree(depth - 1) for _ in range(rng.randrange(4))]
        return copy.deepcopy(rng.choice(ODD))
    for _ in range(50):
        data = {rng.choice(NAMES + SECTIONS): tree(rng.randrange(6)) for _ in range(rng.randrange(1, 8))}
        with _within(5):
            _opens(data if rng.random() < 0.5 else _deep() | data)


def test_only_what_is_named_goes_when_a_section_has_a_list_of_zones():
    data = copy.deepcopy(GENERIC)
    data["waits"]["zones"] = [{"key": "lawn"}]
    data["zones"][0]["zones"] = []
    assert {p.path for p in _opens(data)} == {"waits.zones", "zones.lawn.zones"}
    assert F.usable(data, 0)[0] == GENERIC


# ---- a number that is none, or that nothing has (inf, NaN, 1e308) ------------------------------------------

ABSURD = {"inf": math.inf, "-inf": -math.inf, "nan": math.nan, "'inf'": "inf", "'Infinity'": "Infinity", "'nan'": "nan",
          "'1e999'": "1e999", "1e308": 1e308, "-1e308": -1e308, "'1e308'": "1e308", "10**400": 10 ** 400}
NUMBERS = [f for f in F.FIELDS if f.kind in ("number", "integer", "monthly", "rows")]


def _with_number(f: F.Field, value):
    """The value where a row has one: itself, one of the twelve, or a step's end or price."""
    if f.kind == "monthly":
        return [[*[1.0] * 11, value]]
    if f.kind == "rows":
        return [[[value, 1.0], ["inf", 1.0]], [[1.0, value], ["inf", 1.0]]]
    return [value]


@pytest.mark.parametrize("value", ABSURD.values(), ids=ABSURD)
@pytest.mark.parametrize("f", NUMBERS, ids=lambda f: f.path)
def test_a_number_nothing_has_is_refused_by_its_name_at_every_field(f, value):
    for raw in _with_number(f, value):
        data, path = _pasted(f, raw)
        problem, = [p for p in F.check(data) if p.path == path]
        assert messages.render(F.reason(problem))
        assert F.apply(copy.deepcopy(GENERIC), f, raw, "lawn" if f.per_zone else None).path == path
        with _within(5):
            plain = _opens(data)
        kept = [f.path] if problem.code != "bad_value" else []        # Save names it, and its field shows it
        assert [p.path for p in plain] == ([] if kept else [path])


@pytest.mark.parametrize(("flow", "loads"), [
    (F.FLOW_MIN_LPM, True), (0.005, True), (F.FLOW_LOADS_LPM, True), (0.00001, False), (0, False), (-5, False),
    (1001, False)])
def test_a_flow_stored_under_the_later_minimum_loads_and_no_other_out_of_range(flow, loads):
    data, path = _pasted(F.field("zones.*.estimate_lpm"), flow)
    assert (not F.unusable(data)) is loads and [p.path for p in F.check(data)] == [path] * (flow != F.FLOW_MIN_LPM)


@pytest.mark.parametrize(("decimals", "fine"), [(-1, False), (0, True), (3, True), (4, False), (None, True)])
def test_money_has_no_decimals_to_three(decimals, fine):
    data, path = _pasted(F.field("home.decimals"), decimals)
    assert [p.path for p in F.check(data)] == ([] if fine else [path])


def test_every_number_has_a_range_with_two_ends():
    assert [f.path for f in NUMBERS if f.low is None or f.high is None] == []


@pytest.mark.parametrize("f", [f for f in F.FIELDS if f.kind == "integer"], ids=lambda f: f.path)
def test_a_whole_number_too_long_for_a_page_is_no_integer(f):
    """Home Assistant can't send an integer past 64 bits, and its field shows what is stored."""
    data, path = _pasted(f, 1e30)
    assert isinstance(F.get(F.usable(data, 0)[0], f.path, "lawn" if f.per_zone else None), float)


def test_no_summer_month_is_the_winter_budget_all_year():
    data = copy.deepcopy(GENERIC)
    data["budget"]["summer_months"] = []
    plain, problems = F.read(data)
    assert not problems and F.minimal(plain)["budget"]["summer_months"] == []
    assert Settings.from_dict(plain).budget.summer_months == frozenset()


@pytest.mark.parametrize(("path", "value"), [
    ("tank", 5), ("tank.capacity_l", None), ("tank.capacity_l", ""), ("tank.capacity_l", "big"),
    ("tariff.blocks", "dear"),
    ("window.start.at", "25:99"), ("window.start.at", ""), ("window.end.sun", "dusk"), ("window.end.sun", ""),
    ("waits.block_max_min", 1e6), ("waits.run_min", "x"),
    ("zones.*.dose_min_mm", 1e6), ("zones.*.dose_max_mm", 0), ("zones.*.soaked_pct", "wet"), ("zones.*.dry_pct", 1e6),
    ("zones", 5), ("zones", []), ("budget", 5), ("tariff", "dear")])
def test_a_value_refused_itself_is_named_once_and_compared_with_nothing(path, value):
    data = copy.deepcopy(GENERIC) | {"supply": {"type": "tank"}, "tank": {"capacity_l": 1000}}
    data["zones"][0] |= {"dose_min_mm": 5, "dose_max_mm": 9, "soaked_pct": 40, "dry_pct": 20}
    data["window"] = {"start": {"at": "22:00"}, "end": {"at": "06:00"}}
    data["waits"] = data.get("waits", {}) | {"run_min": 5, "block_max_min": 30}
    assert not F.check(data)
    if ".sun" in path:
        data["window"]["end"] = {"offset_min": -30}
    place = data
    *above, name = path.split(".")
    for part in above:
        place = place["zones"][0] if part == "zones" else place if part == "*" else place[part]
    place[name] = value
    assert [p.path for p in F.check(data)] == [path.replace("*", data["zones"][0]["key"] if above else "")]


def test_what_is_left_out_is_named_with_what_was_stored():
    shown, _, out = F.usable(copy.deepcopy(GENERIC) | {"tank": {"capacity_l": "lots"}}, 0)
    assert "capacity_l" not in shown["tank"]
    assert [(p.path, messages.render(p.why)) for p in out] == [("tank.capacity_l", "a number (stored: lots)")]


def test_a_list_of_no_months_is_as_empty_as_no_value():
    data, path = _pasted(F.field("budget.et0_normal"), [""])
    assert [(p.path, p.code) for p in F.check(data)] == [(path, "required")]


def test_two_zones_of_one_name_load_as_earlier_forms_stored_them():
    data = copy.deepcopy(GENERIC)
    data["zones"][1]["name"] = data["zones"][0]["name"]
    assert not F.unusable(data) and [p.code for p in F.check(data)] == ["duplicate_name"]


def test_two_zones_of_one_key_are_both_read():
    data = copy.deepcopy(GENERIC)
    data["zones"][1] |= {"key": "lawn", "dose_min_mm": "x", "soaked_pct": "y", "dry_pct": 5}
    _refused(data, "zones.lawn.dose_min_mm", "zones.lawn.soaked_pct")


def test_what_is_taken_is_kept_as_it_was_read():
    """Text where a form's field would take it: read once, so the model never meets it."""
    data = copy.deepcopy(GENERIC)
    data["zones"][0]["valve"] = "3"
    data["budget"]["summer_months"] = "10, 11, 12"
    data["tariff"]["blocks"] = "15 10\ninf 70"
    data["window"] = {"start": "1:30", "end": {"at": "6:00"}}
    before = copy.deepcopy(data)
    plain, problems = F.read(data)
    s = Settings.from_dict(plain)
    assert not problems and data == before
    assert s.zones[0].valve == 3 and s.budget.summer_months == {10, 11, 12} and len(s.tariff.blocks) == 2
    assert (s.window.start.at.isoformat(), s.window.end.at.isoformat()) == ("01:30:00", "06:00:00")


@pytest.mark.parametrize(("place", "page", "bears"), [
    (("budget", "summer"), "budget", True), (("zones", 0, "area_m2"), "zones", True),
    (("tank", "reserve_l"), "tank", True), (("waits", "gust_kmh"), "waits", True),
    (("home", "card_1"), "home", False), (("entities", "gust"), "inputs", True),
    (("notices", "summary"), "budget", False), (("nobody", "knows"), None, True)])
def test_a_problem_knows_its_page_and_whether_watering_rests_on_it(place, page, bears):
    p = F.Problem(".".join(map(str, place)), "required", at=place)
    assert F.page_of(p) == page
    assert F.bears_on_watering([p]) is bears
    harmless = F.Problem("home.card_1", "required", at=("home", "card_1"))
    assert F.bears_on_watering([harmless, p]) is bears and not F.bears_on_watering([])
