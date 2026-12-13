"""Isolated AI-healing demo that never touches the user's production weather database.

Usage:
    python -m scripts.healing_demo --provider ollama
    python -m scripts.healing_demo --provider gemini
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import tempfile

from pipeline.config import Settings
from pipeline.run import execute


def main():
    parser=argparse.ArgumentParser(description='Real model mapping test in a new isolated database')
    parser.add_argument('--provider',choices=['ollama','gemini'],required=True)
    args=parser.parse_args()
    root=Path(tempfile.mkdtemp(prefix='dd-healing-demo-'))
    settings=Settings(data_dir=root/'data',healing_enabled=True,ai_provider=args.provider)
    source=Path('tests/fixtures/normal.json')
    if not source.exists():
        raise SystemExit('Run from the project root')
    print('Isolated demo directory:',root)
    print('Seeding baseline data...')
    print(json.dumps(execute(settings,source),indent=2))
    p=json.loads(source.read_text(encoding='utf-8'))
    p['hourly']['t_air']=p['hourly'].pop('temperature_2m')
    p['hourly_units']['t_air']=p['hourly_units'].pop('temperature_2m')
    drift=root/'cryptic_rename.json'
    drift.write_text(json.dumps(p),encoding='utf-8')
    print('Testing cryptic rename with a REAL',args.provider,'model...')
    try:
        print(json.dumps(execute(settings,drift),indent=2))
    except Exception as exc:
        print('FAILED/ESCALATED:',type(exc).__name__,str(exc)[:300])
        print('Evidence retained under:',settings.data_dir)
        raise SystemExit(1)
    print('Validated AI repair. Audit and data retained under:',settings.data_dir)


if __name__=='__main__':
    main()
