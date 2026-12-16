"""Milestone 7 backup and restore invariants, run fully offline."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import zipfile

import pytest
from filelock import Timeout

from ops.snapshot import create_snapshot, restore_snapshot, verify_snapshot
from pipeline.config import Settings
from pipeline.schedule import lock_for


def small_data(tmp_path: Path) -> Path:
    root = tmp_path / 'data'
    for name, content in (
        ('gold/weather.duckdb', b'demo db for archive-format checks'),
        ('bronze/raw.json', b'{"hourly":{}}'),
        ('silver/raw.parquet', b'demo parquet'),
        ('quarantine/reason.json', b'{"reason":"test"}'),
        ('locks/etl.lock', b''),
        ('.env', b'DD_TELEGRAM_BOT_TOKEN=do-not-archive'),
    ):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return root


def test_snapshot_round_trip_and_verify(tmp_path):
    root = small_data(tmp_path)
    archive = tmp_path / 'backup.zip'
    created = create_snapshot(root, archive)
    assert created['integrity'] == 'verified'
    assert created['files'] == 4
    assert verify_snapshot(archive)['files'] == 4
    output = restore_snapshot(archive, tmp_path / 'fresh-restore')
    assert output['integrity'] == 'verified'
    assert (tmp_path / 'fresh-restore/gold/weather.duckdb').read_bytes() == (root / 'gold/weather.duckdb').read_bytes()


def test_secret_lock_and_undefined_trees_never_enter_backup(tmp_path):
    root = small_data(tmp_path)
    (root / 'private.txt').write_text('not part of data trees')
    archive = tmp_path / 'backup.zip'
    create_snapshot(root, archive)
    with zipfile.ZipFile(archive) as zf:
        names = zf.namelist()
    assert 'locks/etl.lock' not in names
    assert '.env' not in names
    assert 'private.txt' not in names
    assert 'manifest.json' in names


def test_refuse_archive_inside_live_data(tmp_path):
    root = small_data(tmp_path)
    with pytest.raises(ValueError, match='outside'):
        create_snapshot(root, root / 'gold/archive.zip')


def test_refuse_existing_archive_overwrite(tmp_path):
    root = small_data(tmp_path)
    archive = tmp_path / 'backup.zip'
    create_snapshot(root, archive)
    with pytest.raises(FileExistsError, match='overwrite'):
        create_snapshot(root, archive)


def test_refuse_restore_into_existing_path(tmp_path):
    root = small_data(tmp_path)
    archive = tmp_path / 'backup.zip'
    create_snapshot(root, archive)
    with pytest.raises(FileExistsError, match='already exists'):
        restore_snapshot(archive, root)


def test_detect_modified_payload_even_when_zip_crc_is_valid(tmp_path):
    root = small_data(tmp_path)
    original = tmp_path / 'good.zip'
    create_snapshot(root, original)
    forged = tmp_path / 'changed.zip'
    with zipfile.ZipFile(original) as src, zipfile.ZipFile(forged, 'w') as dst:
        for entry in src.namelist():
            contents = src.read(entry)
            if entry == 'bronze/raw.json':
                contents = b'changed raw content'
            dst.writestr(entry, contents)
    with pytest.raises(ValueError, match='size|Checksum'):
        verify_snapshot(forged)


def test_reject_zip_slip_even_with_manifest(tmp_path):
    file_bytes = b'should never escape'
    malicious = tmp_path / 'malicious.zip'
    entry = '../escape.txt'
    manifest = {'format_version': 1, 'files': [
        {'path': entry, 'size': len(file_bytes), 'sha256': hashlib.sha256(file_bytes).hexdigest()}
    ]}
    with zipfile.ZipFile(malicious, 'w') as archive:
        archive.writestr(entry, file_bytes)
        archive.writestr('manifest.json', json.dumps(manifest))
    with pytest.raises(ValueError, match='Invalid archive member'):
        restore_snapshot(malicious, tmp_path / 'new')
    assert not (tmp_path / 'escape.txt').exists()


def test_reject_duplicate_archive_member(tmp_path):
    duplicate = tmp_path / 'duplicate.zip'
    with zipfile.ZipFile(duplicate, 'w') as archive:
        archive.writestr('gold/weather.duckdb', 'a')
        archive.writestr('gold/weather.duckdb', 'b')
        archive.writestr('manifest.json', '{}')
    with pytest.raises(ValueError, match='Duplicate archive'):
        verify_snapshot(duplicate)


def test_reject_backup_while_scheduler_lock_held(tmp_path):
    root = small_data(tmp_path)
    with lock_for(Settings(data_dir=root)):
        with pytest.raises(RuntimeError, match='active'):
            create_snapshot(root, tmp_path / 'backup.zip')


def test_missing_gold_database_cannot_be_backed_up(tmp_path):
    root = small_data(tmp_path)
    (root / 'gold/weather.duckdb').unlink()
    with pytest.raises(ValueError, match='No DuckDB'):
        create_snapshot(root, tmp_path / 'backup.zip')


def test_no_symlinks_in_archived_data(tmp_path):
    root = small_data(tmp_path)
    target = tmp_path / 'secret.txt'
    target.write_text('not for archive')
    symlink = root / 'bronze/link.txt'
    try:
        symlink.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip('Symlink creation requires privileges on this host')
    with pytest.raises(ValueError, match='Symlink'):
        create_snapshot(root, tmp_path / 'backup.zip')
