"""Silver Parquet and gold DuckDB. Replays are idempotent by natural key."""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
import os
import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from pipeline.config import Settings


def open_db(settings: Settings):
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = duckdb.connect(str(settings.db_path))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS weather_hourly (
            location_id VARCHAR NOT NULL,
            ts_utc TIMESTAMPTZ NOT NULL,
            temperature_c DOUBLE NOT NULL,
            relative_humidity_pct DOUBLE NOT NULL,
            precipitation_mm DOUBLE NOT NULL,
            wind_speed_kmh DOUBLE NOT NULL,
            source_run_id VARCHAR NOT NULL,
            ingested_at TIMESTAMPTZ NOT NULL,
            PRIMARY KEY (location_id, ts_utc)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS pipeline_runs (
            run_id VARCHAR PRIMARY KEY,
            started_at TIMESTAMPTZ NOT NULL,
            finished_at TIMESTAMPTZ NOT NULL,
            status VARCHAR NOT NULL,
            rows_processed INTEGER NOT NULL,
            raw_path VARCHAR,
            parquet_path VARCHAR,
            error_message VARCHAR
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS drift_events (
            run_id VARCHAR NOT NULL,
            kind VARCHAR NOT NULL,
            path VARCHAR NOT NULL,
            expected VARCHAR,
            observed VARCHAR,
            blocking BOOLEAN NOT NULL,
            fingerprint VARCHAR,
            recorded_at TIMESTAMPTZ NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS healing_attempts (
            run_id VARCHAR PRIMARY KEY,
            origin VARCHAR NOT NULL,
            patch_json VARCHAR NOT NULL,
            recorded_at TIMESTAMPTZ NOT NULL
        )
    """)
    return conn


def record_heal(conn, run_id: str, origin: str, patch: dict):
    import json
    conn.execute("INSERT INTO healing_attempts VALUES (?, ?, ?, ?)",
                 [run_id, origin, json.dumps(patch, sort_keys=True), datetime.now(timezone.utc)])


def record_drift_events(conn, run_id: str, events: list[dict],
                        schema_fingerprint: str | None) -> None:
    for d in events:
        conn.execute("""
            INSERT INTO drift_events VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, [run_id, d["kind"], d["path"], d["expected"], d["observed"],
              d["blocking"], schema_fingerprint, datetime.now(timezone.utc)])


def write_parquet(settings: Settings, run_id: str, table: pa.Table) -> Path:
    folder = settings.data_dir / "silver" / f"location={settings.location_id}" / (
        f"ingest_date={datetime.now(timezone.utc):%Y-%m-%d}"
    )
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / f"{run_id}.parquet"
    partial = folder / f".{run_id}.partial.parquet"
    try:
        pq.write_table(table, str(partial), compression="zstd")
        os.replace(partial, final)
    finally:
        partial.unlink(missing_ok=True)
    return final


def record_run(conn, run_id: str, started_at: datetime, status: str,
               rows: int, raw_path: Path | None, parquet_path: Path | None,
               error_message: str | None = None) -> None:
    conn.execute("""
        INSERT INTO pipeline_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, [run_id, started_at, datetime.now(timezone.utc), status, rows,
          str(raw_path) if raw_path else None,
          str(parquet_path) if parquet_path else None, error_message])


def load_table(conn, table: pa.Table) -> None:
    """Transactional small-batch upsert. One conflict key for each hourly forecast."""
    sql = """
        INSERT INTO weather_hourly (
            location_id, ts_utc, temperature_c, relative_humidity_pct,
            precipitation_mm, wind_speed_kmh, source_run_id, ingested_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (location_id, ts_utc) DO UPDATE SET
            temperature_c = EXCLUDED.temperature_c,
            relative_humidity_pct = EXCLUDED.relative_humidity_pct,
            precipitation_mm = EXCLUDED.precipitation_mm,
            wind_speed_kmh = EXCLUDED.wind_speed_kmh,
            source_run_id = EXCLUDED.source_run_id,
            ingested_at = EXCLUDED.ingested_at
    """
    rows = [tuple(row[name] for name in (
        "location_id", "ts_utc", "temperature_c", "relative_humidity_pct",
        "precipitation_mm", "wind_speed_kmh", "source_run_id", "ingested_at"
    )) for row in table.to_pylist()]
    # Daily batches have ~72 rows; executemany is appropriate at this scale.
    conn.executemany(sql, rows)
