"""Regression: DuckDB TIMESTAMPTZ should display in UTC on Windows."""
from pathlib import Path

from pipeline.config import Settings
from pipeline.inspect import main
from pipeline.run import execute

FIXTURE = Path(__file__).parent / "fixtures" / "normal.json"


def test_inspect_reads_timestamptz_in_utc(tmp_path, monkeypatch, capsys):
    execute(Settings(data_dir=tmp_path), FIXTURE)
    monkeypatch.setenv("DATA_DETECTIVE_DATA_DIR", str(tmp_path))
    main()
    out = capsys.readouterr().out
    assert "Unique weather rows: 24" in out
    assert "Timestamp range (UTC):" in out
    assert "+00:00" in out
    assert "Drift events: 0" in out
