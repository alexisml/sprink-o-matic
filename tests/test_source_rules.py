"""Rules on the source itself.

- core/ imports nothing from Home Assistant and does no I/O;
- only actuator.py and notifier.py may call HA services; inputs.py reads the forecast;
- code is English (no accented letters); other languages are data files;
- every entity key has a translation in every language.
"""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
CODE = ROOT / "custom_components" / "sprink_o_matic"
CORE = CODE / "core"
SOURCES = sorted(CODE.rglob("*.py"))


def test_core_is_pure():
    for f in CORE.glob("*.py"):
        src = f.read_text()
        assert not re.search(r"^\s*(from|import)\s+homeassistant", src, re.M), f
        for io in ("open(", "socket", "urllib", "requests", "subprocess", "os.environ"):
            assert io not in src, (f.name, io)
        stdlib = "__future__|\\.|dataclasses|datetime|enum|heapq|math|re\\b|statistics|string|types|typing"
        assert not re.search(rf"^\s*(from|import)\s+(?!{stdlib})", src, re.M), f


def test_single_choke_points():
    """Only the actuator moves valves and only the notifier sends; inputs.py may
    call one read-only service, weather.get_forecasts. Nothing else calls a service."""
    calls = {f.name: re.findall(r"async_call\(\s*(\"[^\"]*\"),\s*(\"[^\"]*\")", f.read_text())
             for f in SOURCES if "async_call(" in f.read_text()}
    assert set(calls) <= {"actuator.py", "notifier.py", "inputs.py"}, calls
    assert calls.get("inputs.py") == [('"weather"', '"get_forecasts"')]


def test_actions_are_registered_in_one_place():
    """actions.py checks who calls; the simulator's action is registered for administrators."""
    plain = [f.name for f in SOURCES if re.search(r"services\s*\.async_register\(", f.read_text())]
    admin = [f.name for f in SOURCES if "async_register_admin_service(" in f.read_text()]
    assert (plain, admin) == (["actions.py"], ["simulate.py"])


def test_code_is_english_only():
    """Other languages live in messages/<lang>.json and translations/<lang>.json only."""
    for f in SOURCES:
        foreign = [c for c in f.read_text() if not c.isascii() and (c.isalpha() or c in "¿¡")]
        assert not foreign, (f.name, foreign[:5])


def test_every_entity_key_has_a_translation():
    names = json.loads((CODE / "strings.json").read_text())["entity"]
    for lang in ("en", "es", "es-419"):
        t = json.loads((CODE / "translations" / f"{lang}.json").read_text())
        assert {p: set(v) for p, v in t["entity"].items()} == {p: set(v) for p, v in names.items()}, lang


def test_every_input_has_a_label_and_a_help_text_in_every_language():
    """F-223: the form explains each input; the input table decides which exist."""
    from custom_components.sprink_o_matic.core import input_table
    want = {"inputs": {i.key for i in input_table.GLOBAL} | {"notify_action", "notify_data"},     # D-51
            "zone": {i.key for i in input_table.ZONE}}
    files = [CODE / "strings.json"] + [CODE / "translations" / f"{lang}.json" for lang in ("en", "es", "es-419")]
    for f in files:
        doc = json.loads(f.read_text())
        for flow in ("config", "options"):
            for step, keys in want.items():
                s = doc[flow]["step"][step]
                assert set(s["data"]) == keys, (f.name, flow, step)
                assert set(s["data_description"]) == keys, (f.name, flow, step)
                assert all(v.strip() for v in s["data_description"].values()), (f.name, flow, step)


def test_the_simulator_cannot_reach_a_valve_or_send():
    """F-217: simulate.py and history.py import nothing that moves a valve or sends, not even through
    another module (the runtime imports the actuator). Checked in a fresh interpreter."""
    import subprocess
    import sys
    code = ("import sys; import custom_components.sprink_o_matic.simulate, custom_components.sprink_o_matic.history;"
            "print(sorted(m for m in sys.modules if m.startswith('custom_components.sprink_o_matic.')"
            " and m.rsplit('.', 1)[-1] in ('actuator', 'notifier', 'runtime')))")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


def test_the_action_and_its_errors_read_in_every_language():
    import yaml
    fields = set(yaml.safe_load((CODE / "services.yaml").read_text())["simulate"]["fields"])
    raised = set(re.findall(r'_(?:invalid|failed)\("(\w+)"', (CODE / "simulate.py").read_text()))
    en = json.loads((CODE / "strings.json").read_text())
    for f in [CODE / "strings.json"] + [CODE / "translations" / f"{lang}.json" for lang in ("en", "es", "es-419")]:
        doc = json.loads(f.read_text())
        assert set(doc["services"]["simulate"]["fields"]) == fields, f.name
        assert set(doc["exceptions"]) >= raised, f.name
        for k, v in doc["exceptions"].items():
            blanks = re.compile(r"{(\w+)}")
            assert set(blanks.findall(v["message"])) == set(blanks.findall(en["exceptions"][k]["message"])), k


def test_only_history_reads_the_recorders_statistics():
    """One reader of the station's past (history.py) for the runtime and the simulator, so they can't drift."""
    pkg = pathlib.Path(__file__).parent.parent / "custom_components" / "sprink_o_matic"
    readers = sorted(p.name for p in pkg.rglob("*.py") if "statistics_during_period" in p.read_text())
    assert readers == ["history.py"]


def test_the_days_timings_are_defined_once():
    """The hourly balance's minute, the minute step's second and the new day's time live in core/clock.py;
    the runtime schedules by them and the simulator replays by them (a second copy could drift)."""
    pkg = pathlib.Path(__file__).parent.parent / "custom_components" / "sprink_o_matic"
    found = sorted(f"{p.relative_to(pkg)}: {m.group(0).strip()}" for p in pkg.rglob("*.py")
                   for m in re.finditer(r"^(HOURLY_AT_MINUTE|MINUTE_AT_SECOND|NEW_DAY_AT|NEW_DAY|MINUTE_AT) *=.*$"
                                        r"|time_change\(.*second=[1-9]|time\(0, 0, 10\)", p.read_text(), re.M))
    assert [f.split(":")[0] for f in found] == ["core/clock.py"] * 3, found
