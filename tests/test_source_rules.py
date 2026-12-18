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
        stdlib = "__future__|\\.|dataclasses|datetime|enum|math|statistics|string|types|typing"
        assert not re.search(rf"^\s*(from|import)\s+(?!{stdlib})", src, re.M), f


def test_single_choke_points():
    """Only the actuator moves valves and only the notifier sends; inputs.py may
    call one read-only service, weather.get_forecasts. Nothing else calls a service."""
    calls = {f.name: re.findall(r"async_call\(\s*(\"[^\"]*\"),\s*(\"[^\"]*\")", f.read_text())
             for f in SOURCES if "async_call(" in f.read_text()}
    assert set(calls) <= {"actuator.py", "notifier.py", "inputs.py"}, calls
    assert calls.get("inputs.py") == [('"weather"', '"get_forecasts"')]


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
    want = {"inputs": {i.key for i in input_table.GLOBAL}, "zone": {i.key for i in input_table.ZONE}}
    files = [CODE / "strings.json"] + [CODE / "translations" / f"{lang}.json" for lang in ("en", "es", "es-419")]
    for f in files:
        doc = json.loads(f.read_text())
        for flow in ("config", "options"):
            for step, keys in want.items():
                s = doc[flow]["step"][step]
                assert set(s["data"]) == keys, (f.name, flow, step)
                assert set(s["data_description"]) == keys, (f.name, flow, step)
                assert all(v.strip() for v in s["data_description"].values()), (f.name, flow, step)
