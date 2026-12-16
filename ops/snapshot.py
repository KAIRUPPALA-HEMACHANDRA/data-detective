"""Offline-safe, verified data snapshots: create, verify, restore.

Security design:
- Backup obtains the same advisory file lock as ETL, so cooperating processes
  cannot modify DuckDB/data while an archive is being created.
- Only expected data trees are archived, never .env, credentials, lock files,
  or model artifacts.
- Restore is to a *new* directory only. In-place replacement is unsupported.
- All entries are verified against a SHA-256 manifest before extraction; zip
  traversal, unexpected files and duplicate entry paths are rejected.

This does NOT back up Docker named volumes (Grafana, Prometheus, Alertmanager,
Pushgateway); use their native snapshot mechanisms if those are critical.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sys
import tempfile
import zipfile

from filelock import Timeout
from pipeline.config import Settings
from pipeline.schedule import lock_for

DATA_TREES = ("bronze", "silver", "gold", "quarantine")
MANIFEST = "manifest.json"
MAX_ENTRIES = 100000
MAX_UNCOMPRESSED = 5 * 1024**3  # guard unexpected zip bombs (5 GiB)


def _digest(path: Path) -> tuple[str, int]:
    checksum = hashlib.sha256()
    size = 0
    with path.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            checksum.update(block)
            size += len(block)
    return checksum.hexdigest(), size


def _valid_member(name: str) -> bool:
    """Limit archive paths to relative POSIX files below the four data trees."""
    if not name or '\\' in name or '\x00' in name or ':' in name:
        return False
    path = PurePosixPath(name)
    return (not path.is_absolute() and len(path.parts) >= 2
            and path.parts[0] in DATA_TREES
            and all(x not in ('', '.', '..') for x in name.split('/'))
            and not name.endswith('/'))


def create_snapshot(data_dir: Path, archive: Path) -> dict:
    """Create atomic archive while holding the shared ETL/scheduler lock."""
    data_dir = data_dir.resolve()
    archive = archive.resolve()
    if not data_dir.is_dir():
        raise ValueError(f'Data directory missing: {data_dir}')
    if archive.is_relative_to(data_dir):
        raise ValueError('Archive must be outside the active data directory')
    if archive.exists():
        raise FileExistsError(f'Archive already exists; refusing overwrite: {archive}')
    archive.parent.mkdir(parents=True, exist_ok=True)
    settings = Settings(data_dir=data_dir)
    try:
        with lock_for(settings):
            files: list[tuple[Path, str]] = []
            for tree in DATA_TREES:
                root = data_dir / tree
                if root.is_symlink():
                    raise ValueError(f'Symlinked data tree is not permitted: {root}')
                if root.exists():
                    for candidate in sorted(root.rglob('*')):
                        if candidate.is_symlink():
                            raise ValueError(f'Symlink in data tree is not permitted: {candidate}')
                        if candidate.is_file():
                            relative = candidate.relative_to(data_dir).as_posix()
                            if not _valid_member(relative):
                                raise ValueError(f'Unexpected data path: {relative}')
                            files.append((candidate, relative))
            if not files or not any(rel.startswith('gold/') and rel.endswith('.duckdb')
                                    for _, rel in files):
                raise ValueError('No DuckDB database in gold/; refusing empty/incomplete backup')
            if len(files) > MAX_ENTRIES:
                raise ValueError('Too many files for a single backup')
            entries = []
            partial = archive.with_name(archive.name + '.partial')
            if partial.exists():
                raise FileExistsError(f'Old partial snapshot exists: {partial}')
            try:
                total = 0
                with zipfile.ZipFile(partial, 'x', compression=zipfile.ZIP_DEFLATED,
                                     compresslevel=6, allowZip64=True) as zf:
                    for path, name in files:
                        digest, size = _digest(path)
                        total += size
                        if total > MAX_UNCOMPRESSED:
                            raise ValueError('Snapshot exceeds configured 5 GiB safety limit')
                        zf.write(path, name)
                        entries.append({'path': name, 'size': size, 'sha256': digest})
                    manifest = {'format_version': 1, 'files': entries}
                    zf.writestr(MANIFEST, json.dumps(manifest, indent=2, sort_keys=True) + '\n')
                # An integrity check catches damaged/incomplete archive before promotion.
                verify_snapshot(partial)
                if archive.exists():
                    raise FileExistsError(f'Archive appeared concurrently: {archive}')
                os.replace(partial, archive)
                return {'archive': str(archive), 'files': len(entries), 'bytes': total,
                        'integrity': 'verified'}
            finally:
                partial.unlink(missing_ok=True)
    except Timeout as exc:
        raise RuntimeError('ETL/scheduler active: stop it or retry backup after completion') from exc


def verify_snapshot(archive: Path) -> dict:
    """Verify all files, checksums and member names; extract nothing."""
    archive = archive.resolve()
    if not archive.is_file():
        raise FileNotFoundError(archive)
    with zipfile.ZipFile(archive, 'r') as zf:
        members = zf.infolist()
        names = [item.filename for item in members]
        if len(names) != len(set(names)):
            raise ValueError('Duplicate archive members are forbidden')
        if MANIFEST not in names or len(names) > MAX_ENTRIES + 1:
            raise ValueError('Missing manifest or too many entries')
        for item in members:
            if item.filename != MANIFEST and (not _valid_member(item.filename) or item.is_dir()):
                raise ValueError(f'Invalid archive member: {item.filename}')
            # UNIX symlink and other special file types can be encoded in external_attr.
            if item.create_system == 3:
                mode = (item.external_attr >> 16) & 0o170000
                if mode not in (0, 0o100000):
                    raise ValueError(f'Special file in archive: {item.filename}')
        if sum(item.file_size for item in members) > MAX_UNCOMPRESSED + 10000000:
            raise ValueError('Snapshot exceeds safety limit')
        manifest = json.loads(zf.read(MANIFEST).decode('utf-8'))
        if (manifest.get('format_version') != 1 or not isinstance(manifest.get('files'), list)):
            raise ValueError('Unsupported snapshot manifest')
        records = manifest['files']
        if not records or len(records) != len(names) - 1:
            raise ValueError('Manifest/file count mismatch')
        expected = set(names) - {MANIFEST}
        observed = set()
        total = 0
        for entry in records:
            if not isinstance(entry, dict):
                raise ValueError('Malformed manifest entry')
            name, size, sha = entry.get('path'), entry.get('size'), entry.get('sha256')
            if not isinstance(name, str) or not _valid_member(name) or name in observed:
                raise ValueError(f'Invalid or duplicate manifest path: {name}')
            if not isinstance(size, int) or isinstance(size, bool) or size < 0:
                raise ValueError('Invalid recorded file size')
            if not isinstance(sha, str) or len(sha) != 64 or any(c not in '0123456789abcdef' for c in sha):
                raise ValueError('Invalid recorded checksum')
            observed.add(name)
            info = zf.getinfo(name)
            if info.file_size != size:
                raise ValueError(f'Incorrect size for {name}')
            digest = hashlib.sha256()
            read_size = 0
            with zf.open(info, 'r') as fp:
                while chunk := fp.read(1024 * 1024):
                    read_size += len(chunk)
                    digest.update(chunk)
            if read_size != size or digest.hexdigest() != sha:
                raise ValueError(f'Checksum mismatch for {name}')
            total += size
        if observed != expected or not any(x.startswith('gold/') and x.endswith('.duckdb') for x in observed):
            raise ValueError('Archive has missing, unexpected, or no database files')
        return {'archive': str(archive), 'files': len(records), 'bytes': total,
                'integrity': 'verified'}


def restore_snapshot(archive: Path, destination: Path) -> dict:
    """Restore into a NEW directory, never overwrite existing operational data."""
    destination = destination.resolve()
    if destination.exists():
        raise FileExistsError(f'Destination already exists; restore requires a new folder: {destination}')
    verified = verify_snapshot(archive)
    parent = destination.parent
    parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.dd-restore-', dir=str(parent)))
    try:
        with zipfile.ZipFile(archive, 'r') as zf:
            for name in zf.namelist():
                if name == MANIFEST:
                    continue
                if not _valid_member(name):
                    raise ValueError('Unexpected archive path during restore')
                target = stage / Path(*PurePosixPath(name).parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(name) as source, target.open('xb') as dest:
                    shutil.copyfileobj(source, dest, length=1024*1024)
        # A post-extraction pass verifies the filesystem, not only ZIP CRC.
        with zipfile.ZipFile(archive, 'r') as zf:
            manifest = json.loads(zf.read(MANIFEST))
        for item in manifest['files']:
            target = stage / Path(*PurePosixPath(item['path']).parts)
            digest, size = _digest(target)
            if digest != item['sha256'] or size != item['size']:
                raise ValueError('Restored file verification failed')
        os.replace(stage, destination)
        return {**verified, 'restored_to': str(destination)}
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def main() -> int:
    p = argparse.ArgumentParser(description='Data Detective data backup/restore (offline, integrity verified)')
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--create', type=Path, metavar='ARCHIVE')
    mode.add_argument('--verify', type=Path, metavar='ARCHIVE')
    mode.add_argument('--restore', type=Path, metavar='ARCHIVE')
    p.add_argument('--data-dir', type=Path, default=Settings.from_env().data_dir,
                   help='Active data folder for --create; defaults to DATA_DETECTIVE_DATA_DIR or ./data')
    p.add_argument('--destination', type=Path, help='NEW directory required for --restore')
    args = p.parse_args()
    try:
        if args.create:
            result = create_snapshot(args.data_dir, args.create)
        elif args.verify:
            result = verify_snapshot(args.verify)
        else:
            if args.destination is None:
                p.error('--restore requires --destination')
            result = restore_snapshot(args.restore, args.destination)
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, RuntimeError, ValueError, zipfile.BadZipFile, json.JSONDecodeError) as exc:
        print(f'SNAPSHOT ERROR: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
