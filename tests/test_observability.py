"""Milestone 5 pure/offline tests: no Docker/network/Telegram secrets required."""
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
import pytest
from prometheus_client import generate_latest

from pipeline.config import Settings
from observability.metrics import create_registry, publish_outcome, run_and_publish
from notify.relay import format_alert, send_telegram


def audit():
    return dict(last_run_drift_events=0, last_success_at=12345.0,
                successful_runs=2, failed_runs=1, drift_events=1,
                healing_attempts=1, ai_repairs=1, stored_weather_rows=24)


def test_registry_has_last_success_failure_and_durable_totals():
    registry = create_registry(success=True, rows=24, duration=1.2,
        timestamp=12345.0, healed=True, quarantined=False,
        audit=audit(), quarantine_count=2)
    output = generate_latest(registry).decode('utf-8')
    assert 'dd_pipeline_last_run_failed 0.0' in output
    assert 'dd_pipeline_last_run_rows 24.0' in output
    assert 'dd_pipeline_audited_failed_runs 1.0' in output
    assert 'dd_pipeline_last_run_healed 1.0' in output
    assert 'dd_pipeline_stored_weather_rows 24.0' in output


def test_metric_push_is_off_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv('DD_PUSHGATEWAY_URL', raising=False)
    with patch('observability.metrics.push_to_gateway') as push:
        assert publish_outcome(Settings(data_dir=tmp_path), result={'status': 'success'},
            error=None, started_at=datetime.now(timezone.utc), elapsed_seconds=1) is False
        push.assert_not_called()


def test_metric_push_includes_stable_grouping_key_only(tmp_path):
    settings = Settings(data_dir=tmp_path, location_id='hyderabad')
    with patch('observability.metrics.audit_snapshot', return_value=audit()), \
         patch('observability.metrics.push_to_gateway') as push:
        assert publish_outcome(settings, result={'status': 'success', 'rows_processed': 24},
            error=None, started_at=datetime.now(timezone.utc), elapsed_seconds=0.3,
            gateway='http://pushgateway:9091')
        args, kwargs = push.call_args
        assert args[0] == 'http://pushgateway:9091'
        assert kwargs['job'] == 'data_detective_pipeline'
        assert kwargs['grouping_key'] == {'location': 'hyderabad'}


def test_metrics_failure_does_not_break_successful_run(tmp_path):
    settings = Settings(data_dir=tmp_path)
    with patch('observability.metrics.audit_snapshot', return_value=audit()), \
         patch('observability.metrics.push_to_gateway', side_effect=OSError('offline')):
        assert publish_outcome(settings, result={'status': 'success', 'rows_processed': 24},
            error=None, started_at=datetime.now(timezone.utc), elapsed_seconds=1,
            gateway='http://pushgateway:9091') is False


def test_instrumentation_preserves_pipeline_exceptions(tmp_path, monkeypatch):
    monkeypatch.delenv('DD_PUSHGATEWAY_URL', raising=False)
    def broken():
        raise RuntimeError('source down')
    with pytest.raises(RuntimeError, match='source down'):
        run_and_publish(Settings(data_dir=tmp_path), broken)


def test_format_alert_no_html_interpretation():
    text = format_alert({'status': 'firing', 'alerts': [
        {'labels': {'alertname': 'DDPipelineLastRunFailed', 'location': 'hyderabad'},
         'annotations': {'summary': 'ETL failed'}}]})
    assert 'DDPipelineLastRunFailed' in text
    assert 'ETL failed' in text
    assert 'FIRING' in text


def test_telegram_message_uses_post_and_json_not_url_query():
    called = []
    def handle(req):
        called.append(req)
        return httpx.Response(200, json={'ok': True})
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        send_telegram('check', 'private-token', '123', client=client)
    assert called[0].method == 'POST'
    assert called[0].url.path.endswith('/sendMessage')
    assert called[0].content.find(b'check') >= 0


def test_telegram_api_failure_is_propagated_for_alertmanager_retry():
    with httpx.Client(transport=httpx.MockTransport(
            lambda req: httpx.Response(502))) as client:
        with pytest.raises(httpx.HTTPStatusError):
            send_telegram('check', 'private-token', '123', client=client)


def test_ai_alert_only_on_ai_healing():
    text = generate_latest(create_registry(success=True, rows=24, duration=1,
        timestamp=12345, healed=True, ai_healed=False, quarantined=False,
        audit=audit(), quarantine_count=0)).decode()
    assert 'dd_pipeline_last_run_ai_healed 0.0' in text
    text = generate_latest(create_registry(success=True, rows=24, duration=1,
        timestamp=12345, healed=True, ai_healed=True, quarantined=False,
        audit=audit(), quarantine_count=0)).decode()
    assert 'dd_pipeline_last_run_ai_healed 1.0' in text


def test_last_failure_metric_is_one():
    output = generate_latest(create_registry(success=False, rows=0, duration=2,
        timestamp=12345, healed=False, quarantined=True,
        audit=audit(), quarantine_count=1)).decode()
    assert 'dd_pipeline_last_run_failed 1.0' in output
    assert 'dd_pipeline_last_run_quarantined 1.0' in output


def test_scheduled_run_publishes_actual_nested_etl_outcome(tmp_path):
    """Scheduled runs wrap the ETL result; they must not appear as failures."""
    settings = Settings(data_dir=tmp_path, location_id='hyderabad')
    scheduled = {
        'catchup_past_days': 9,
        'last_success_at': None,
        'result': {
            'status': 'success', 'rows_processed': 24,
            'healed': True, 'healing_origin': 'ai',
        },
    }
    with patch('observability.metrics.audit_snapshot', return_value=audit()), \
         patch('observability.metrics.push_to_gateway') as push:
        assert publish_outcome(
            settings, result=scheduled, error=None,
            started_at=datetime.now(timezone.utc), elapsed_seconds=0.3,
            gateway='http://pushgateway:9091',
        )
        output = generate_latest(push.call_args.kwargs['registry']).decode()
        assert 'dd_pipeline_last_run_success 1.0' in output
        assert 'dd_pipeline_last_run_failed 0.0' in output
        assert 'dd_pipeline_last_run_rows 24.0' in output
        assert 'dd_pipeline_last_run_healed 1.0' in output
        assert 'dd_pipeline_last_run_ai_healed 1.0' in output
