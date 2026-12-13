"""Push low-cardinality, restart-safe ETL gauges to Prometheus Pushgateway.

Data is derived from the durable DuckDB audit tables instead of per-process
Counters (which reset every time a short-lived job exits).

No network operations happen unless DD_PUSHGATEWAY_URL is set. Telemetry errors
are logged and never turn a successful ETL into a failed ETL.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
import sys
from time import monotonic
from typing import Any

from prometheus_client import CollectorRegistry, Gauge, push_to_gateway
from pipeline.config import Settings


def audit_snapshot(settings: Settings) -> dict[str, float]:
    """Read totals after an ETL transaction closes. Do not create/modify the DB."""
    defaults = {
        'successful_runs': 0, 'failed_runs': 0, 'drift_events': 0,
        'healing_attempts': 0, 'ai_repairs': 0, 'last_success_at': 0,
        'last_run_drift_events': 0, 'last_run_audited_failure': 0,
        'stored_weather_rows': 0, 'latest_run_id': None,
    }
    if not settings.db_path.is_file():
        return defaults
    import duckdb
    with duckdb.connect(str(settings.db_path), read_only=True) as db:
        successes, failures, latest_success = db.execute('''
            SELECT
                COALESCE(SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END), 0),
                COALESCE(MAX(CASE WHEN status = 'success' THEN epoch(finished_at) END), 0)
            FROM pipeline_runs
        ''').fetchone()
        defaults['successful_runs'] = float(successes)
        defaults['failed_runs'] = float(failures)
        defaults['last_success_at'] = float(latest_success)
        defaults['drift_events'] = float(db.execute(
            'SELECT COUNT(*) FROM drift_events').fetchone()[0])
        defaults['healing_attempts'] = float(db.execute(
            'SELECT COUNT(*) FROM healing_attempts').fetchone()[0])
        defaults['stored_weather_rows'] = float(db.execute(
            'SELECT COUNT(*) FROM weather_hourly').fetchone()[0])
        defaults['ai_repairs'] = float(db.execute(
            "SELECT COUNT(*) FROM healing_attempts WHERE origin = 'ai'").fetchone()[0])
        latest = db.execute('''
            SELECT run_id, status FROM pipeline_runs
            ORDER BY finished_at DESC, run_id DESC LIMIT 1
        ''').fetchone()
        if latest:
            defaults['latest_run_id'] = latest[0]
            defaults['last_run_audited_failure'] = float(latest[1] == 'failed')
            defaults['last_run_drift_events'] = float(db.execute(
                'SELECT COUNT(*) FROM drift_events WHERE run_id = ?',
                [latest[0]],
            ).fetchone()[0])
    return defaults


def create_registry(
    *, success: bool, rows: int, duration: float, timestamp: float,
    healed: bool, ai_healed: bool = False, quarantined: bool = False, audit: dict[str, float] | None = None,
    quarantine_count: int,
) -> CollectorRegistry:
    """Construct a fresh registry for each push; no run-ID labels (no churn)."""
    registry = CollectorRegistry()
    assert audit is not None
    values = {
        'dd_pipeline_last_run_timestamp_seconds': (timestamp, 'UTC time of latest attempted run'),
        'dd_pipeline_last_run_failed': (float(not success), '1 if most recent attempt failed'),
        'dd_pipeline_last_run_success': (float(success), '1 if most recent attempt succeeded'),
        'dd_pipeline_last_run_rows': (rows, 'Records processed by the latest attempt'),
        'dd_pipeline_last_run_duration_seconds': (max(0.0, duration), 'Latest run duration in seconds'),
        'dd_pipeline_last_run_healed': (float(healed), 'Latest run completed a validated healing'),
        'dd_pipeline_last_run_ai_healed': (float(healed and ai_healed), 'Latest run completed a validated AI healing'),
        'dd_pipeline_last_run_quarantined': (float(quarantined), 'Latest run quarantined raw data'),
        'dd_pipeline_last_run_drift_events': (audit['last_run_drift_events'], 'Drift events for latest audited run'),
        'dd_pipeline_last_success_timestamp_seconds': (audit['last_success_at'], 'UTC time of latest audited successful run'),
        'dd_pipeline_audited_successful_runs': (audit['successful_runs'], 'Total successful runs in durable audit'),
        'dd_pipeline_audited_failed_runs': (audit['failed_runs'], 'Total failed runs in durable audit'),
        'dd_pipeline_audited_drift_events': (audit['drift_events'], 'Total drift events in durable audit'),
        'dd_pipeline_audited_healing_attempts': (audit['healing_attempts'], 'Total validated healing records'),
        'dd_pipeline_audited_ai_repairs': (audit['ai_repairs'], 'Total validated AI healing records'),
        'dd_pipeline_quarantined_payloads': (quarantine_count, 'Total preserved quarantine reason files'),
        'dd_pipeline_stored_weather_rows': (audit['stored_weather_rows'], 'Unique timestamps in the gold weather table'),
    }
    for name, (value, description) in values.items():
        Gauge(name, description, registry=registry).set(float(value))
    return registry


def publish_outcome(
    settings: Settings, *, result: dict[str, Any] | None,
    error: Exception | None, started_at: datetime, elapsed_seconds: float,
    gateway: str | None = None,
) -> bool:
    """Return True for a successful push, False when disabled or unavailable.

    Never raises. Preserve the actual ETL result and exception semantics.
    """
    url = gateway if gateway is not None else os.getenv('DD_PUSHGATEWAY_URL', '').strip()
    if not url:
        return False
    try:
        # Scheduler returns {"catchup_past_days": ..., "result": <ETL outcome>}
        # while direct ETL returns the outcome itself. Normalize both before
        # deriving success, rows and healing metrics.
        outcome = result
        if isinstance(result, dict) and isinstance(result.get('result'), dict):
            outcome = result['result']
        # Important: never include secrets, run IDs, or high-cardinality fields in labels.
        try:
            audit = audit_snapshot(settings)
        except Exception as audit_exc:
            print(f'MONITORING WARNING: audit snapshot unavailable ({type(audit_exc).__name__})',
                  file=sys.stderr)
            audit = dict(last_run_drift_events=0, last_success_at=0,
                         successful_runs=0, failed_runs=0, drift_events=0,
                         healing_attempts=0, ai_repairs=0, stored_weather_rows=0, latest_run_id=None)
        quarantine_dir = settings.data_dir / 'quarantine'
        files = list(quarantine_dir.rglob('*.reason.json')) if quarantine_dir.is_dir() else []
        last_run_quarantine = bool(audit.get('latest_run_id') and any(
            p.name == f"{audit['latest_run_id']}.reason.json" for p in files
        ))
        finished = datetime.now(timezone.utc)
        success = error is None and bool(outcome and outcome.get('status') == 'success')
        registry = create_registry(
            success=success,
            rows=int(outcome.get('rows_processed', 0)) if outcome else 0,
            duration=elapsed_seconds,
            timestamp=finished.timestamp(),
            healed=bool(outcome and outcome.get('healed')),
            ai_healed=bool(outcome and outcome.get('healing_origin') == 'ai'),
            quarantined=bool(error is not None and last_run_quarantine),
            audit=audit,
            quarantine_count=len(files),
        )
        push_to_gateway(url, job='data_detective_pipeline',
                        grouping_key={'location': settings.location_id}, registry=registry)
        return True
    except Exception as exc:
        print(f'MONITORING WARNING: Pushgateway export failed: {type(exc).__name__}: {exc}',
              file=sys.stderr)
        return False


def run_and_publish(settings: Settings, execute_fn):
    """Wrap a CLI run, while retaining the original exception and return value."""
    start = datetime.now(timezone.utc)
    elapsed_start = monotonic()
    result = None
    error = None
    try:
        result = execute_fn()
        return result
    except Exception as exc:
        error = exc
        raise
    finally:
        publish_outcome(settings, result=result, error=error,
                        started_at=start, elapsed_seconds=monotonic() - elapsed_start)
