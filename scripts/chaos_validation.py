"""Safe, offline M7 chaos rehearsal in an isolated temporary directory.

Exercises genuine pipeline functions while avoiding the real weather API,
Docker volumes, active database, Telegram, and Ollama. Will not modify main data.
"""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import duckdb

from ops.snapshot import create_snapshot, restore_snapshot, verify_snapshot
from pipeline.config import Settings
from pipeline.run import execute
from pipeline.schedule import lock_for, run_once
from pipeline.transform import ContractError


def exercise(*, fixture: Path | None = None) -> dict:
    fixture = (fixture or Path(__file__).resolve().parents[1] / 'tests' / 'fixtures' / 'normal.json').resolve()
    if not fixture.is_file():
        raise FileNotFoundError(f'Cannot locate the offline fixture: {fixture}')
    findings: list[dict] = []
    with tempfile.TemporaryDirectory(prefix='dd-m7-chaos-') as folder:
        root = Path(folder)
        settings = Settings(data_dir=root / 'data', healing_enabled=False, ai_provider='off')

        first = execute(settings, fixture)
        replay = execute(settings, fixture)
        with duckdb.connect(str(settings.db_path), read_only=True) as con:
            rows = con.execute('SELECT COUNT(*) FROM weather_hourly').fetchone()[0]
        assert first['status'] == replay['status'] == 'success' and rows == 24
        findings.append({'scenario': 'duplicate_replay', 'result': 'PASS', 'unique_rows': rows})

        payload = json.loads(fixture.read_text(encoding='utf-8'))
        del payload['hourly']['temperature_2m']
        broken = root / 'broken.json'
        broken.write_text(json.dumps(payload), encoding='utf-8')
        try:
            execute(settings, broken)
        except ContractError:
            pass
        else:
            raise AssertionError('Corrupted schema was accepted')
        quarantine = list((settings.data_dir / 'quarantine').rglob('*.reason.json'))
        assert len(quarantine) == 1
        findings.append({'scenario': 'blocking_schema_quarantine', 'result': 'PASS',
                         'quarantine_count': len(quarantine)})

        # Simulates an upstream transport outage BEFORE any raw payload was saved.
        with patch('pipeline.run.fetch_weather', side_effect=ConnectionError('controlled offline outage')):
            try:
                execute(settings)
            except ConnectionError:
                pass
            else:
                raise AssertionError('Failed upstream transport was reported as success')
        with duckdb.connect(str(settings.db_path), read_only=True) as con:
            rows_after_outage = con.execute('SELECT COUNT(*) FROM weather_hourly').fetchone()[0]
            failures = con.execute("SELECT COUNT(*) FROM pipeline_runs WHERE status = 'failed'").fetchone()[0]
        assert rows_after_outage == 24 and failures == 2
        findings.append({'scenario': 'api_outage_audited_without_data_loss', 'result': 'PASS',
                         'failed_runs': failures})

        # Nonblocking locking must refuse a second scheduler writer.
        with lock_for(settings):
            try:
                run_once(settings, fixture)
            except RuntimeError as err:
                assert 'already active' in str(err)
            else:
                raise AssertionError('Scheduler allowed overlapping writers')
        findings.append({'scenario': 'single_writer_enforcement', 'result': 'PASS'})

        recovered = execute(settings, fixture)
        assert recovered['status'] == 'success'
        findings.append({'scenario': 'recovery_after_failure', 'result': 'PASS'})

        archive = root / 'snapshot.zip'
        created = create_snapshot(settings.data_dir, archive)
        verified = verify_snapshot(archive)
        destination = root / 'restored-data'
        restored = restore_snapshot(archive, destination)
        with duckdb.connect(str(destination / 'gold' / 'weather.duckdb'), read_only=True) as con:
            restored_rows = con.execute('SELECT COUNT(*) FROM weather_hourly').fetchone()[0]
            restored_failures = con.execute("SELECT COUNT(*) FROM pipeline_runs WHERE status = 'failed'").fetchone()[0]
        assert created['files'] == verified['files'] == restored['files']
        assert restored_rows == 24 and restored_failures == 2
        findings.append({'scenario': 'backup_integrity_and_isolated_restore', 'result': 'PASS',
                         'unique_rows': restored_rows, 'restored_audited_failures': restored_failures})

    return {'status': 'PASS', 'isolated': True, 'network_requests': 0,
            'real_database_modified': False, 'checks': findings}


def main() -> int:
    try:
        print(json.dumps(exercise(), indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({'status': 'FAIL', 'error': f'{type(exc).__name__}: {exc}'}, indent=2))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
