"""Review-gated, schema-fingerprint-scoped, data-only repairs.

Files enter repairs/approved/ only through a human-reviewed GitHub PR. A file
never grants itself authority: the existing repair validator runs again for
EVERY future payload, with strict historical-overlap checks.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
from typing import Any

from healer.patch import Patch
from pipeline.schema import fingerprint
from pipeline.transform import ContractError

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_APPROVED_DIR = REPO_ROOT / 'repairs' / 'approved'
SHA256_RE = re.compile(r'[0-9a-f]{64}\Z')
RUN_RE = re.compile(r'[0-9a-f]{32}\Z')
MAX_DOCUMENT_SIZE = 10_000


def validate_document(doc: Any, *, filename: str | None = None) -> Patch:
    """Validate a versioned, minimal mapping document. No code, URLs or payload data."""
    if not isinstance(doc, dict) or set(doc) != {
        'format_version', 'schema_fingerprint', 'validated_ai_run_id', 'patch'
    }:
        raise ContractError('Approved document has unexpected/missing fields')
    if type(doc['format_version']) is not int or doc['format_version'] != 1:
        raise ContractError('Unsupported approved document version')
    value = doc['schema_fingerprint']
    if not isinstance(value, str) or not SHA256_RE.fullmatch(value):
        raise ContractError('Invalid SHA256 schema fingerprint')
    if not isinstance(doc['validated_ai_run_id'], str) or not RUN_RE.fullmatch(doc['validated_ai_run_id']):
        raise ContractError('Invalid validated AI run identifier')
    if filename is not None and filename != f'{value}.json':
        raise ContractError('Approval filename must match fingerprint')
    return Patch.from_dict(doc['patch'])


def load_approved_patch(payload: dict, *, directory: Path | None = None) -> Patch | None:
    """Only exact shape+units matches can select an approved mapping."""
    root = directory or Path(os.getenv('DD_APPROVED_REPAIRS_DIR', str(DEFAULT_APPROVED_DIR)))
    path = root / (fingerprint(payload) + '.json')
    if not path.is_file():
        return None
    if path.stat().st_size > MAX_DOCUMENT_SIZE or path.is_symlink():
        raise ContractError('Approved repair file is unsafe or oversized')
    try:
        doc = json.loads(path.read_text(encoding='utf-8'))
    except (ValueError, UnicodeError) as exc:
        raise ContractError('Invalid approved repair JSON') from exc
    return validate_document(doc, filename=path.name)


def validate_directory(directory: Path = DEFAULT_APPROVED_DIR) -> int:
    if not directory.is_dir():
        raise ContractError(f'Approved repair directory is missing: {directory}')
    count = 0
    for path in sorted(directory.iterdir()):
        if path.name == '.gitkeep':
            continue
        if path.suffix != '.json' or not path.is_file() or path.is_symlink():
            raise ContractError(f'Unexpected approved repair entry: {path.name}')
        if path.stat().st_size > MAX_DOCUMENT_SIZE:
            raise ContractError(f'Approved repair file exceeds size limit: {path.name}')
        try:
            doc = json.loads(path.read_text(encoding='utf-8'))
        except (ValueError, UnicodeError) as exc:
            raise ContractError(f'Invalid JSON in {path.name}') from exc
        validate_document(doc, filename=path.name)
        count += 1
    return count
