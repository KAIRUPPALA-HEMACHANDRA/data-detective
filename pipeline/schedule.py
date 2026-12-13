"""Scheduled, single-writer ingestion with bounded missed-day coverage.

Run manually: python -m pipeline.schedule --once
Dry run:      python -m pipeline.schedule --plan
The container cron invokes --once daily at 00:30 UTC.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Callable

import duckdb
from filelock import FileLock, Timeout

from pipeline.config import Settings
from pipeline.run import execute
from observability.metrics import run_and_publish


MAX_PAST_DAYS = 92  # Official limit of the Open-Meteo Forecast API.


class CatchupWindowExceeded(RuntimeError):
    """Source cannot cover the whole downtime window using the Forecast API."""


def last_success_at(settings: Settings) -> datetime | None:
    """Return the last *successful* ingestion instant, or None on fresh setup.

    Never use the maximum timestamp in weather_hourly as the cursor: it
    contains future forecast timestamps and isn't an ingestion watermark.
    """
    if not settings.db_path.is_file():
        return None
    with duckdb.connect(str(settings.db_path), read_only=True) as con:
        try:
            value = con.execute(
                "SELECT MAX(finished_at) FROM pipeline_runs WHERE status = 'success'"
            ).fetchone()[0]
        except duckdb.CatalogException:
            # An old or partially-created database without pipeline_runs.
            return None
        return value


def plan_past_days(last_success: datetime | None, now: datetime) -> int:
    """Fetch enough complete previous UTC days after downtime.

    Open-Meteo past_days=1 covers yesterday; a day's rollover is accounted
    for. More than 92 days of downtime must be explicitly escalated, not
    silently represented as a successful catch-up.
    """
    if now.tzinfo is None:
        raise ValueError('now must be timezone-aware')
    if last_success is None:
        return 1
    if last_success.tzinfo is None:
        raise ValueError('last_success must be timezone-aware')
    days = (now.astimezone(timezone.utc).date() -
            last_success.astimezone(timezone.utc).date()).days
    if days > MAX_PAST_DAYS:
        raise CatchupWindowExceeded(
            f'{days} days since last successful run; Forecast API supports '
            f'only {MAX_PAST_DAYS} past days. Manual historical recovery required.'
        )
    return min(MAX_PAST_DAYS, max(1, days + 1))


def lock_for(settings: Settings) -> FileLock:
    lockdir = settings.data_dir / 'locks'
    lockdir.mkdir(parents=True, exist_ok=True)
    return FileLock(str(lockdir / 'etl.lock'), timeout=0)


def run_once(settings: Settings, fixture: Path | None = None,
             now: datetime | None = None,
             execute_fn: Callable | None = None) -> dict:
    """Guard the entire sequence: watermark → catchup choice → ingestion.

    Injectable clock and execute_fn make the scheduler testable offline.
    """
    now = now or datetime.now(timezone.utc)
    execute_fn = execute_fn or execute
    try:
        with lock_for(settings):
            last = last_success_at(settings)
            past_days = plan_past_days(last, now)
            result = execute_fn(settings, fixture, past_days=past_days)
            return {'catchup_past_days': past_days,
                    'last_success_at': last.isoformat() if last else None,
                    'result': result}
    except Timeout as exc:
        raise RuntimeError('A pipeline run is already active; refusing overlap') from exc


def main() -> int:
    p = argparse.ArgumentParser(description='Data Detective scheduler runner')
    group = p.add_mutually_exclusive_group()
    group.add_argument('--plan', action='store_true', help='Read-only catch-up plan')
    group.add_argument('--once', action='store_true', help='Run one scheduled ingestion (default)')
    p.add_argument('--fixture', type=Path, help='Local fixture for a safe offline test')
    args = p.parse_args()
    settings = Settings.from_env()
    try:
        if args.plan:
            last = last_success_at(settings)
            print(json.dumps({'last_success_at': last.isoformat() if last else None,
                              'planned_past_days': plan_past_days(last, datetime.now(timezone.utc)),
                              'source': 'open-meteo forecast past_days'}, indent=2))
            return 0
        print(json.dumps(run_and_publish(
            settings, lambda: run_once(settings, args.fixture)
        ), indent=2))
        return 0
    except Exception as exc:
        print(f'SCHEDULED ETL FAILED: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
