"""Read-only M7 release preflight; does not start containers or mutate DuckDB."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import subprocess
import sys
from urllib.request import urlopen

import duckdb
from pipeline.config import Settings
from healer.approved import validate_directory

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_DIRECTORIES = ('pipeline', 'healer', 'notify', 'observability', 'ops')
REQUIRED_FILES = ('.github/workflows/ci-cd.yml', 'Dockerfile', 'compose.yaml', 'requirements.txt')


def _git_files() -> list[str]:
    proc = subprocess.run(['git', 'ls-files', '-z'], cwd=str(ROOT), capture_output=True,
                          check=True, text=False)
    return [p.decode('utf-8', errors='replace') for p in proc.stdout.split(b'\x00') if p]


def assess(data_dir: Path, *, monitoring: bool = False) -> dict:
    results: list[dict] = []

    def record(name: str, passed: bool, detail: str = ''):
        results.append({'check': name, 'status': 'PASS' if passed else 'FAIL', 'detail': detail})

    for name in REQUIRED_DIRECTORIES:
        record(f'source directory {name}', (ROOT / name).is_dir())
    for name in REQUIRED_FILES:
        record(f'source file {name}', (ROOT / name).is_file())

    try:
        tracked = _git_files()
        bad = [name for name in tracked if
               name == '.env' or
               (name.startswith('.env.') and name != '.env.m5.example') or
               name.startswith('data/') and name != 'data/.gitkeep' or
               name.startswith('.venv/') or
               name.endswith(('.duckdb', '.parquet', '.sqlite', '.log', '.zip'))]
        record('Git tracked paths exclude local secrets/data', not bad,
               ', '.join(bad) if bad else f'{len(tracked)} tracked files')
    except (OSError, subprocess.CalledProcessError) as exc:
        record('Git tracked paths exclude local secrets/data', False, f'{type(exc).__name__}: {exc}')

    approved = ROOT / 'repairs' / 'approved'
    try:
        count = validate_directory(approved)
        record('All approved rules validate', True, f'{count} rules')
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        record('All approved rules validate', False, str(exc)[:300])

    database = data_dir / 'gold' / 'weather.duckdb'
    if not database.is_file():
        record('Operational DuckDB exists', False, f'not found: {database}')
    else:
        try:
            with duckdb.connect(str(database), read_only=True) as con:
                count = con.execute('SELECT COUNT(*) FROM weather_hourly').fetchone()[0]
                successes = con.execute("SELECT COUNT(*) FROM pipeline_runs WHERE status = 'success'").fetchone()[0]
                record('DuckDB readable with real data', count > 0 and successes > 0,
                       f'weather_rows={count}, successful_runs={successes}')
        except (OSError, duckdb.Error) as exc:
            record('DuckDB readable with real data', False, str(exc)[:300])

    if monitoring:
        for name, url in (('Prometheus', 'http://127.0.0.1:9090/-/healthy'),
                          ('Alertmanager', 'http://127.0.0.1:9093/-/healthy'),
                          ('Grafana', 'http://127.0.0.1:3000/api/health')):
            try:
                with urlopen(url, timeout=3) as response:
                    good = response.status == 200
                record(f'{name} HTTP health', good)
            except Exception as exc:
                record(f'{name} HTTP health', False, f'{type(exc).__name__}: {exc}')

    return {'status': 'PASS' if all(r['status'] == 'PASS' for r in results) else 'FAIL',
            'checks': results, 'readonly': True}


def main() -> int:
    parser = argparse.ArgumentParser(description='Read-only Data Detective v1 release preflight')
    parser.add_argument('--data-dir', type=Path, default=Settings.from_env().data_dir)
    parser.add_argument('--monitoring', action='store_true', help='Also check live local HTTP health endpoints')
    args = parser.parse_args()
    report = assess(args.data_dir.resolve(), monitoring=args.monitoring)
    print(json.dumps(report, indent=2))
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
