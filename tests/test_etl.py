import json
from pathlib import Path
import pytest
import duckdb

from pipeline.config import Settings
from pipeline.run import execute
from pipeline.transform import ContractError

FIXTURE = Path(__file__).parent / "fixtures" / "normal.json"


def test_offline_end_to_end_replay_is_idempotent(tmp_path):
    settings = Settings(data_dir=tmp_path)
    first = execute(settings, FIXTURE)
    second = execute(settings, FIXTURE)
    assert first["rows_processed"] == 24
    assert second["rows_processed"] == 24
    assert Path(first["raw_path"]).exists()
    assert Path(first["parquet_path"]).exists()
    with duckdb.connect(str(settings.db_path), read_only=True) as conn:
        count = conn.execute("SELECT COUNT(*) FROM weather_hourly").fetchone()[0]
        runs = conn.execute("SELECT COUNT(*) FROM pipeline_runs WHERE status = 'success'").fetchone()[0]
        assert count == 24  # not 48
        assert runs == 2


def test_bad_schema_is_audited_and_raw_is_kept(tmp_path):
    settings = Settings(data_dir=tmp_path / "data")
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    del payload["hourly"]["temperature_2m"]
    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ContractError):
        execute(settings, broken)
    assert len(list((settings.data_dir / "bronze").rglob("*.json"))) == 1
    with duckdb.connect(str(settings.db_path), read_only=True) as conn:
        assert conn.execute("SELECT COUNT(*) FROM weather_hourly").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM pipeline_runs WHERE status='failed'").fetchone()[0] == 1


def test_unit_change_is_not_silently_loaded(tmp_path):
    settings = Settings(data_dir=tmp_path / "data")
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    payload["hourly_units"]["temperature_2m"] = "°F"
    broken = tmp_path / "fahrenheit.json"
    broken.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ContractError, match="Blocking schema drift"):
        execute(settings, broken)
    with duckdb.connect(str(settings.db_path), read_only=True) as conn:
        assert conn.execute("SELECT COUNT(*) FROM weather_hourly").fetchone()[0] == 0
