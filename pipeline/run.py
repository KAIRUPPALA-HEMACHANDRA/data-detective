"""Entry point: python -m pipeline.run [--fixture tests/fixtures/normal.json]."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import uuid

from pipeline.config import Settings
from observability.metrics import run_and_publish
from pipeline.extract import fetch_weather, parse_json_bytes, preserve_raw
from pipeline.transform import build_table
from pipeline.load import load_table, open_db, record_run, record_drift_events, record_heal, write_parquet
from healer.agent import heal
from healer.providers import select_provider, LLMProvider
from pipeline.schema import detect_drift, fingerprint, reject_blocking
from pipeline.quarantine import quarantine_raw


def execute(settings: Settings, fixture: Path | None = None, llm: LLMProvider | None = None,
            *, past_days: int = 1) -> dict:
    run_id = uuid.uuid4().hex
    started_at = datetime.now(timezone.utc)
    raw_path = None
    parquet_path = None
    conn = None
    events: list[dict] = []
    schema_fingerprint = None
    healing = None
    try:
        body = fixture.read_bytes() if fixture else fetch_weather(settings, past_days=past_days)
        raw_path = preserve_raw(settings, run_id, body)
        payload = parse_json_bytes(body)
        schema_fingerprint = fingerprint(payload)
        drift_objects = detect_drift(payload)
        events = [d.as_dict() for d in drift_objects]
        if any(d.blocking for d in drift_objects) and settings.healing_enabled:
            conn = open_db(settings)
            provider = llm if llm is not None else select_provider(settings.ai_provider)
            healing = heal(payload, drift_objects, settings, conn, run_id, provider)
            payload = healing.payload
        else:
            reject_blocking(drift_objects)
        table = build_table(payload, settings.location_id, run_id)
        parquet_path = write_parquet(settings, run_id, table)
        if conn is None:
            conn = open_db(settings)
        conn.begin()
        try:
            load_table(conn, table)
            record_drift_events(conn, run_id, events, schema_fingerprint)
            if healing is not None:
                record_heal(conn, run_id, healing.origin, healing.patch.as_dict())
            record_run(conn, run_id, started_at, "success", len(table), raw_path, parquet_path)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        result = {
            "status": "success", "run_id": run_id, "rows_processed": len(table),
            "raw_path": str(raw_path), "parquet_path": str(parquet_path),
            "database_path": str(settings.db_path),
            "healed": healing is not None,
            "healing_origin": healing.origin if healing is not None else None,
        }
        return result
    except Exception as exc:
        # Preserve every raw payload even after schema/quality rejection.
        # Network errors have no raw payload and are recorded as failed runs only.
        reason = f"{type(exc).__name__}: {exc}"[:1000]
        if raw_path is not None and raw_path.exists():
            try:
                quarantine_raw(settings, run_id, raw_path, reason=reason,
                               drifts=events, schema_fingerprint=schema_fingerprint)
            except Exception as quarantine_error:
                print(f"QUARANTINE FAILED ({run_id}): {quarantine_error}", file=sys.stderr)
        try:
            if conn is None:
                conn = open_db(settings)
            # If an earlier transaction is active, rollback before recording failure.
            # Any write failure in the success path already rolls back above.
            conn.begin()
            record_drift_events(conn, run_id, events, schema_fingerprint)
            record_run(conn, run_id, started_at, "failed", 0, raw_path,
                       parquet_path, reason)
            conn.commit()
        except Exception as audit_error:
            try:
                conn.rollback()
            except Exception:
                pass
            print(f"AUDIT FAILED ({run_id}): {audit_error}", file=sys.stderr)
        raise
    finally:
        if conn is not None:
            conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Data Detective ETL with schema drift quarantine")
    parser.add_argument("--fixture", type=Path, help="Offline test JSON instead of live API")
    args = parser.parse_args()
    try:
        from pipeline.schedule import lock_for
        settings = Settings.from_env()
        def locked_execution():
            with lock_for(settings):
                return execute(settings, args.fixture)
        result = run_and_publish(settings, locked_execution)
    except Exception as exc:
        print(f"ETL FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
