"""Export a real, audited AI repair into a reviewable PR; never export raw data.

Default behavior is local-only:
    python -m scripts.repair_pr --export --data-dir <isolated-demo-data>
After you have reviewed the JSON and authenticated `gh`:
    python -m scripts.repair_pr --submit --data-dir <isolated-demo-data>

--submit creates a DRAFT pull request; it never merges one. Requires an
existing clean Git repository on the designated default branch and `gh auth`.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

import duckdb

from healer.agent import _validate
from healer.approved import REPO_ROOT, validate_document
from healer.patch import Patch
from pipeline.config import Settings
from pipeline.schema import detect_drift, fingerprint


def find_raw(settings: Settings, run_id: str) -> Path:
    candidates = list((settings.data_dir / 'bronze').rglob(run_id + '.json'))
    if len(candidates) != 1:
        raise ValueError('Expected exactly one raw bronze payload for the audited AI run')
    raw = candidates[0]
    if raw.stat().st_size > 1_000_000:
        raise ValueError('Raw payload exceeds safe size for local revalidation')
    return raw


def export_approved_candidate(settings: Settings, *, run_id: str | None = None,
                              target_dir: Path | None = None) -> Path:
    """Use only a successful AI-healed audit and independently revalidate it.

    Revalidation uses the local raw payload but ONLY fingerprint and data-only
    patch operations are written into the Git-tracked review artifact.
    """
    if not settings.db_path.is_file():
        raise ValueError('No DuckDB audit at this data directory; run the AI demo first')
    target = target_dir or REPO_ROOT / 'repairs' / 'approved'
    target.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(settings.db_path), read_only=True) as con:
        query = '''SELECT h.run_id, h.patch_json
                   FROM healing_attempts h
                   JOIN pipeline_runs r ON r.run_id = h.run_id
                   WHERE h.origin = 'ai' AND r.status = 'success' '''
        params: list[str] = []
        if run_id is not None:
            query += ' AND h.run_id = ?'
            params.append(run_id)
        query += ' ORDER BY h.recorded_at DESC LIMIT 1'
        row = con.execute(query, params).fetchone()
        if row is None:
            raise ValueError('No validated AI repair in this database; use an isolated AI demo')
        selected_run, raw_patch = row
        candidates = con.execute(
            'SELECT DISTINCT fingerprint FROM drift_events WHERE run_id = ? AND blocking = true',
            [selected_run],
        ).fetchall()
        if len(candidates) != 1 or not candidates[0][0]:
            raise ValueError('Audited AI repair has no unique blocking schema fingerprint')
        recorded_fingerprint = candidates[0][0]
        raw = find_raw(settings, selected_run)
        payload = json.loads(raw.read_text(encoding='utf-8'))
        if fingerprint(payload) != recorded_fingerprint:
            raise ValueError('Raw payload fingerprint does not match immutable audit')
        if not any(d.blocking for d in detect_drift(payload)):
            raise ValueError('Source input no longer demonstrates a blocking drift')
        patch = Patch.from_dict(json.loads(raw_patch))
        # This is required even though the audit says it was accepted.
        _validate(payload, patch, settings, con, selected_run, strict_overlap=True)

    doc = {
        'format_version': 1,
        'schema_fingerprint': recorded_fingerprint,
        'validated_ai_run_id': selected_run,
        'patch': patch.as_dict(),
    }
    path = target / (recorded_fingerprint + '.json')
    validate_document(doc, filename=path.name)
    data = json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + '\n'
    if path.exists():
        if path.read_text(encoding='utf-8') != data:
            raise ValueError('Existing rule differs; refusing to overwrite approved candidate')
        return path
    # Local write only. No GitHub network call happens here.
    tmp = path.with_suffix('.partial')
    try:
        with tmp.open('x', encoding='utf-8') as fp:
            fp.write(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def _run(*args: str, cwd: Path = REPO_ROOT, capture: bool = True) -> str:
    result = subprocess.run(args, cwd=str(cwd), text=True, check=True,
                            stdout=subprocess.PIPE if capture else None,
                            stderr=subprocess.PIPE if capture else None)
    return result.stdout.strip() if capture else ''


def submit_draft_pr(path: Path, *, base: str = 'main') -> None:
    """Explicit opt-in only, GitHub CLI login remains on user's machine."""
    if path.parent.resolve() != (REPO_ROOT / 'repairs' / 'approved').resolve():
        raise ValueError('Only a file in the tracked approved-repairs directory may be submitted')
    if _run('git', 'rev-parse', '--show-toplevel').replace('\\', '/').lower() != str(REPO_ROOT).replace('\\', '/').lower():
        raise ValueError('Run from the expected Git repository root')
    if _run('git', 'branch', '--show-current') != base:
        raise ValueError(f'Switch to the {base} branch before submission')
    if 'github.com' not in _run('git', 'remote', 'get-url', 'origin').lower():
        raise ValueError('origin must point to GitHub')
    relative = path.relative_to(REPO_ROOT).as_posix()
    changes = _run('git', 'status', '--porcelain', '-uall').splitlines()
    if changes != [f'?? {relative}']:
        raise ValueError('Working tree must have ONLY the new, untracked proposal; commit other work first')
    _run('gh', 'auth', 'status')  # CLI must already be authenticated; no token passed.
    branch = 'repair/' + path.stem[:16]
    _run('git', 'switch', '-c', branch)
    _run('git', 'add', '--', relative)
    _run('git', 'commit', '-m', f'propose reviewed AI mapping {path.stem[:12]}')
    _run('git', 'push', '--set-upstream', 'origin', branch, capture=False)
    body = (
        '## Data Detective — AI repair proposal\n\n'
        '- [x] Source repair was recorded as a **successful AI-validated** run in local DuckDB.\n'
        '- [x] Exporter revalidated the data-only patch against the original local payload.\n'
        '- [ ] Human reviewer checks mapping semantics, units, and scope.\n'
        '- [ ] GitHub CI passes (including approved-rule validation and ETL tests).\n'
        '- [ ] Reviewer decides whether to merge; **no automatic merging**.\n\n'
        '**Safety:** Raw weather records, tokens, and local DuckDB files are NOT included.\n'
        'A merged rule matches only its exact SHA256 schema fingerprint, and remains\n'
        'subject to runtime independent validation and historical overlap.\n'
    )
    with tempfile.TemporaryDirectory(prefix='dd-pr-body-') as tmp:
        body_file = Path(tmp) / 'pr.md'
        body_file.write_text(body, encoding='utf-8')
        output = _run('gh', 'pr', 'create', '--draft', '--base', base,
                      '--head', branch, '--title',
                      f'AI repair mapping proposal: {path.stem[:12]}',
                      '--body-file', str(body_file))
    print('Draft PR created:', output)


def main() -> int:
    parser = argparse.ArgumentParser(description='Review-gated repair proposal exporter')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--export', action='store_true', help='Write a local JSON candidate only')
    mode.add_argument('--submit', action='store_true', help='Create a draft PR using authenticated gh')
    parser.add_argument('--data-dir', type=Path, help='Path to isolated AI-healing demo data')
    parser.add_argument('--run-id', help='Select an exact successful AI-healing run ID')
    parser.add_argument('--base', default='main', help='Default branch for the PR')
    args = parser.parse_args()
    defaults = Settings.from_env()
    settings = Settings(data_dir=args.data_dir.resolve(), healing_enabled=True) if args.data_dir else defaults
    try:
        exported = export_approved_candidate(settings, run_id=args.run_id)
        print('Validated AI mapping exported:', exported.relative_to(REPO_ROOT))
        print('This file contains only a schema fingerprint and bounded data-only operations.')
        if args.submit:
            submit_draft_pr(exported, base=args.base)
        else:
            print('Local-only export finished. No GitHub branch, commit, or PR was created.')
    except (ValueError, OSError, duckdb.Error, subprocess.CalledProcessError) as exc:
        print(f'REPAIR PR ERROR: {type(exc).__name__}: {exc}')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
