import json
from pathlib import Path

from pipeline.schema import detect_drift, fingerprint

FIXTURE = Path(__file__).parent / "fixtures" / "normal.json"


def payload():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def blocking_kinds(p):
    return {d.kind for d in detect_drift(p) if d.blocking}


def test_normal_has_no_drift():
    assert detect_drift(payload()) == []


def test_added_field_is_nonblocking():
    p = payload()
    p["hourly"]["extra_data"] = [1] * len(p["hourly"]["time"])
    assert not blocking_kinds(p)
    assert detect_drift(p)[0].kind == "added_field"


def test_schema_fingerprint_does_not_depend_on_values():
    p = payload()
    before = fingerprint(p)
    p["hourly"]["temperature_2m"][0] = 20.0
    assert fingerprint(p) == before


def test_missing_field_blocks():
    p = payload()
    del p["hourly"]["temperature_2m"]
    assert "missing_field" in blocking_kinds(p)


def test_nesting_change_detected():
    p = payload()
    p["hourly"]["measurements"] = {"temperature_2m": p["hourly"].pop("temperature_2m")}
    assert "nesting_change" in blocking_kinds(p)


def test_numeric_string_type_change_detected():
    p = payload()
    p["hourly"]["temperature_2m"][0] = "22.0"
    assert "value_type_change" in blocking_kinds(p)


def test_null_value_detected():
    p = payload()
    p["hourly"]["temperature_2m"][0] = None
    assert "null_value" in blocking_kinds(p)


def test_unit_change_detected():
    p = payload()
    p["hourly_units"]["temperature_2m"] = "°F"
    assert "unit_change" in blocking_kinds(p)
