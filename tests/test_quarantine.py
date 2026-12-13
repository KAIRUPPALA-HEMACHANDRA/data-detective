from pathlib import Path
import json
import pytest
import duckdb
from pipeline.config import Settings
from pipeline.run import execute
from pipeline.transform import ContractError

FIXTURE = Path(__file__).parent / "fixtures" / "normal.json"


@pytest.mark.parametrize("mutation,expected_kind", [
    ("missing", "missing_field"),
    ("unit", "unit_change"),
    ("type", "value_type_change"),
    ("nested", "nesting_change"),
])
def test_bad_payload_is_quarantined_and_audited(tmp_path, mutation, expected_kind):
    p = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if mutation == "missing":
        del p["hourly"]["temperature_2m"]
    elif mutation == "unit":
        p["hourly_units"]["temperature_2m"] = "°F"
    elif mutation == "type":
        p["hourly"]["temperature_2m"][0] = "25.0"
    else:
        p["hourly"]["temperature"] = {"temperature_2m": p["hourly"].pop("temperature_2m")}
    fixture = tmp_path / "bad.json"
    fixture.write_text(json.dumps(p), encoding="utf-8")
    settings = Settings(data_dir=tmp_path / "store")
    with pytest.raises(ContractError, match="Blocking schema drift"):
        execute(settings, fixture)
    reasons = list((settings.data_dir / "quarantine").rglob("*.reason.json"))
    assert len(reasons) == 1
    contents = json.loads(reasons[0].read_text(encoding="utf-8"))
    assert contents["status"] == "quarantined"
    assert any(d["kind"] == expected_kind for d in contents["drifts"])
    quarantined = reasons[0].with_name(reasons[0].name.replace(".reason.json", ".json"))
    assert quarantined.read_bytes() == fixture.read_bytes()
    with duckdb.connect(str(settings.db_path), read_only=True) as conn:
        assert conn.execute("SELECT COUNT(*) FROM weather_hourly").fetchone()[0] == 0
        assert conn.execute("SELECT status FROM pipeline_runs").fetchone()[0] == "failed"
        assert conn.execute("SELECT COUNT(*) FROM drift_events WHERE kind=?", [expected_kind]).fetchone()[0] == 1


def test_harmless_added_field_is_loaded_and_audited(tmp_path):
    p = json.loads(FIXTURE.read_text(encoding="utf-8"))
    p["hourly"]["new_field"] = [123] * len(p["hourly"]["time"])
    fixture = tmp_path / "added.json"
    fixture.write_text(json.dumps(p), encoding="utf-8")
    settings = Settings(data_dir=tmp_path / "store")
    assert execute(settings, fixture)["rows_processed"] == 24
    with duckdb.connect(str(settings.db_path), read_only=True) as conn:
        assert conn.execute("SELECT COUNT(*) FROM weather_hourly").fetchone()[0] == 24
        assert conn.execute("SELECT kind FROM drift_events").fetchone()[0] == "added_field"


def test_out_of_range_quality_failure_is_quarantined(tmp_path):
    p = json.loads(FIXTURE.read_text(encoding="utf-8"))
    p["hourly"]["relative_humidity_2m"][0] = 101
    fixture = tmp_path / "bad_quality.json"
    fixture.write_text(json.dumps(p), encoding="utf-8")
    settings = Settings(data_dir=tmp_path / "store")
    with pytest.raises(ContractError):
        execute(settings, fixture)
    assert len(list((settings.data_dir / "quarantine").rglob("*.reason.json"))) == 1
    with duckdb.connect(str(settings.db_path), read_only=True) as conn:
        assert conn.execute("SELECT COUNT(*) FROM weather_hourly").fetchone()[0] == 0
