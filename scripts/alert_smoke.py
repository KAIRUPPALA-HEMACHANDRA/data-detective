"""Synthetic alert, isolated from real pipeline storage and metric grouping key.

Use from the ETL container with monitoring active:
    python -m scripts.alert_smoke --push
    python -m scripts.alert_smoke --clear
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import os
from prometheus_client import push_to_gateway, delete_from_gateway
from observability.metrics import create_registry

JOB = 'data_detective_pipeline'
GROUP = {'location': 'm5-alert-smoke'}


def main():
    p = argparse.ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--push', action='store_true')
    group.add_argument('--clear', action='store_true')
    args = p.parse_args()
    url = os.getenv('DD_PUSHGATEWAY_URL', '').strip()
    if not url:
        raise SystemExit('DD_PUSHGATEWAY_URL is empty. Configure .env before running this smoke test.')
    if args.clear:
        delete_from_gateway(url, job=JOB, grouping_key=GROUP)
        print('Synthetic alert metric group removed; real pipeline metrics unchanged.')
        return
    now = datetime.now(timezone.utc).timestamp()
    audit = dict(last_run_drift_events=0, last_success_at=now, successful_runs=0,
                 failed_runs=0, drift_events=0, healing_attempts=0, ai_repairs=0,
                 stored_weather_rows=0)
    metrics = create_registry(success=False, rows=0, duration=1, timestamp=now,
                              healed=False, quarantined=False, audit=audit,
                              quarantine_count=0)
    push_to_gateway(url, job=JOB, grouping_key=GROUP, registry=metrics)
    print('Synthetic failure pushed for location=m5-alert-smoke. No ETL/database changes.')


if __name__ == '__main__':
    main()
