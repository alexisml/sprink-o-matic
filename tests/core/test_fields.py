"""The settings table (F-226, D-45): every setting is in it, and its checks and overrides."""
import copy
import math

import pytest
from sprink_o_matic.core import fields as F
from sprink_o_matic.core import input_table
from sprink_o_matic.core.model import Settings, Site

from tests.conftest import GENERIC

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
    ("waits.gust_kmh", "inf", "out_of_range"),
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
    (lambda d: d["waits"].update(block_max_min=2, run_min=3), "invalid_settings"),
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


@pytest.mark.parametrize(("changes", "says"), [
    ({"waits.gusts": 30}, "waits.gusts: waits.gusts: no such setting"),
    ({"zones.*.kc": 1}, "zones.*.kc: name the zone by its key"),
    ({"zones.pool.kc": 1}, "zones.pool.kc: no zone pool"),
    ({"budget.reading_day": 31, "waits.gust_kmh": -2},
     "budget.reading_day: at most 28; waits.gust_kmh: at least 0 km/h"),
    ({"window.start.sun": "sunset"}, "window.start.at: a clock time or a sunrise or sunset: exactly one"),
])
def test_a_refused_override_names_each_path(changes, says):
    with pytest.raises(ValueError, match="^" + says.replace("*", r"\*")):
        F.override(GENERIC, changes)


def test_a_refusal_carries_its_problems():
    """`Refused` is a ValueError (its text as before) with each problem, for callers that put it in words."""
    with pytest.raises(F.Refused) as err:
        F.override(GENERIC, {"budget.reading_day": 31, "zones.lawn.key": "grass"})
    assert [(p.path, p.code) for p in err.value.problems] == [("budget.reading_day", "out_of_range"),
                                                              ("zones.lawn.key", "bad_key")]
    assert isinstance(err.value, ValueError) and str(err.value).startswith("budget.reading_day: at most 28")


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
    assert [(p.path, p.detail) for p in F.check(data)] == [
        ("zones.lawn.area_m2", "above 0 m²"), ("budget.reading_day", "at most 28")]


@pytest.mark.parametrize("rows", ["15 10\ninf inf", "15 inf\ninf 10", "inf 1e300"])
@pytest.mark.parametrize("path", ["tariff.flat", "tariff.blocks"])
def test_a_price_without_end_is_refused(path, rows):
    f = F.field(path)
    p = F.check_value(f, F.parse(f, rows))
    assert p.code == "bad_rows" and "each price a number up to" in p.detail


@pytest.mark.parametrize(("path", "value", "says"), [
    ("tariff.fixed", 2e12, "at most 1e+12"), ("zones.*.estimate_lpm", 0.005, "at least 0.01 L/min")])
def test_a_number_no_bill_or_zone_has_is_refused(path, value, says):
    assert F.check_value(F.field(path), value).detail == says


def test_a_zone_of_one_slow_dripper_is_taken():
    assert F.check_value(F.field("zones.*.estimate_lpm"), 1 / 60) is None                  # 1 L an hour


def test_a_price_lost_by_the_store_is_shown_to_be_typed_again():
    """An infinite price is stored as null: the form opens, and asks for that number."""
    f = F.field("tariff.blocks")
    assert F.format_value(f, [[15, 10], ["inf", None]]) == "15 10\ninf ?"
    with pytest.raises(ValueError, match="a number"):
        F.parse(f, "inf ?")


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
    ({"zones.lawn.key": "grass"}, "zones.lawn.key: a zone's key can't be changed"),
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
    assert [(p.path, p.code) for p in F.check(data, None)] == [("zones.verge.name", "duplicate_name")]


def test_malformed_zones_and_a_missing_name_are_refused_not_a_crash():
    """Review of F-225: pasted YAML can be anything; each is refused with a reason."""
    assert [p.code for p in F.check(["x"], None)] == ["bad_value"]
    data = copy.deepcopy(GENERIC)
    assert [p.code for p in F.check({**data, "zones": ["x"]}, None)] == ["bad_value"]
    assert [p.code for p in F.check({**data, "zones": {"a": 1}}, None)] == ["bad_value"]
    data["zones"][1]["name"] = "  "
    assert [(p.path, p.code) for p in F.check(data, None)] == [("zones.verge.name", "missing_name")]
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
    assert F.check(data, None)
