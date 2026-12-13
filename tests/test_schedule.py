"""Milestone 4 scheduler and catch-up regression tests (offline)."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch
import pytest

from filelock import Timeout
from pipeline.config import Settings
from pipeline.schedule import (
    MAX_PAST_DAYS, CatchupWindowExceeded, plan_past_days, run_once, last_success_at,
    lock_for,
)
from pipeline.run import execute

FIXTURE = Path(__file__).parent / 'fixtures' / 'normal.json'
UTC = timezone.utc


def at(day):
    return datetime(2026, 12, day, 1, 0, tzinfo=UTC)


def test_new_install_uses_single_past_day():
    assert plan_past_days(None, at(6)) == 1


def test_same_day_rerun_uses_single_past_day():
    assert plan_past_days(at(6), at(6)) == 1


def test_two_day_outage_requests_complete_backfill():
    assert plan_past_days(at(4), at(6)) == 3


def test_timezone_offset_is_normalized_to_utc():
    ist = timezone(timedelta(hours=5, minutes=30))
    assert plan_past_days(datetime(2026, 12, 6, 5, 15, tzinfo=ist), at(6)) == 2


def test_at_max_window_is_capped():
    now = datetime(2026, 12, 6, tzinfo=UTC)
    assert plan_past_days(now - timedelta(days=92), now) == MAX_PAST_DAYS


def test_too_long_downtime_is_not_silent():
    now = datetime(2026, 12, 6, tzinfo=UTC)
    with pytest.raises(CatchupWindowExceeded):
        plan_past_days(now - timedelta(days=93), now)


def test_naive_dates_are_rejected():
    with pytest.raises(ValueError):
        plan_past_days(None, datetime(2026, 12, 6))


def test_empty_store_has_no_watermark(tmp_path):
    assert last_success_at(Settings(data_dir=tmp_path)) is None
    assert not (tmp_path / 'gold' / 'weather.duckdb').exists()


def test_runner_ingests_and_records_a_real_success(tmp_path):
    s = Settings(data_dir=tmp_path / 'store')
    output = run_once(s, FIXTURE, now=at(6))
    assert output['catchup_past_days'] == 1
    assert output['result']['rows_processed'] == 24
    assert last_success_at(s) is not None
    assert run_once(s, FIXTURE, now=at(6))['result']['rows_processed'] == 24


def test_runner_passes_catchup_parameter_without_network(tmp_path):
    s = Settings(data_dir=tmp_path / 'store')
    observed = []
    def fake_run(settings, fixture, *, past_days):
        observed.append((settings, fixture, past_days))
        return {'status': 'success'}
    with patch('pipeline.schedule.last_success_at', return_value=at(3)):
        output = run_once(s, now=at(6), execute_fn=fake_run)
    assert output['catchup_past_days'] == 4
    assert observed[0] == (s, None, 4)


def test_runner_rejects_overlapping_run(tmp_path):
    s = Settings(data_dir=tmp_path / 'store')
    with lock_for(s):
        with pytest.raises(RuntimeError, match='already active'):
            run_once(s, FIXTURE, now=at(6))


def test_runner_releases_lock_after_failed_execute(tmp_path):
    s = Settings(data_dir=tmp_path / 'store')
    def broken(*args, **kwargs):
        raise ValueError('test failure')
    with pytest.raises(ValueError, match='test failure'):
        run_once(s, FIXTURE, now=at(6), execute_fn=broken)
    # A subsequent run must be able to acquire the lock.
    with lock_for(s):
        pass


def test_weather_fetch_uses_explicit_catchup_days():
    import httpx
    from pipeline.extract import fetch_weather
    calls = []
    def handle(request):
        calls.append(request)
        return httpx.Response(200, json={'hourly': {}})
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        fetch_weather(Settings(data_dir=Path('unused')), client, past_days=6)
    assert calls[0].url.params['past_days'] == '6'
    assert calls[0].url.params['timezone'] == 'UTC'


def test_weather_fetch_rejects_unsupported_history():
    import httpx
    from pipeline.extract import fetch_weather
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={})
    )) as client:
        with pytest.raises(ValueError, match='between 1 and 92'):
            fetch_weather(Settings(data_dir=Path('unused')), client, past_days=93)
