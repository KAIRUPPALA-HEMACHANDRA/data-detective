"""Milestone 6: PR-approved mappings are data-only, fingerprint-scoped and reviewed."""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from healer.approved import validate_document, load_approved_patch, validate_directory
from healer.patch import Patch
from pipeline.config import Settings
from pipeline.run import execute
from pipeline.schema import fingerprint
from pipeline.transform import ContractError
from scripts.repair_pr import export_approved_candidate

FIXTURE = Path(__file__).parent / 'fixtures' / 'normal.json'


def _payload():
    return json.loads(FIXTURE.read_text(encoding='utf-8'))


def _drift():
    payload = _payload()
    payload['hourly']['t_air'] = payload['hourly'].pop('temperature_2m')
    payload['hourly_units']['t_air'] = payload['hourly_units'].pop('temperature_2m')
    return payload


def _doc(payload, patch=None):
    return {
        'format_version': 1,
        'schema_fingerprint': fingerprint(payload),
        'validated_ai_run_id': 'a' * 32,
        'patch': patch or {
            'mappings': [{'source': 'hourly.t_air', 'target': 'temperature_2m'}],
            'numeric_casts': [],
            'unit_conversions': [],
        },
    }


def test_validated_document_has_strict_patch():
    doc = _doc(_drift())
    assert isinstance(validate_document(doc, filename=doc['schema_fingerprint'] + '.json'), Patch)


def test_rejects_unexpected_code_or_metadata():
    doc = _doc(_drift())
    doc['python_code'] = 'print(1)'
    with pytest.raises(ContractError):
        validate_document(doc)


def test_rejects_bad_sha256():
    doc = _doc(_drift())
    doc['schema_fingerprint'] = 'not-a-hash'
    with pytest.raises(ContractError):
        validate_document(doc)


def test_rejects_wrong_filename():
    with pytest.raises(ContractError):
        validate_document(_doc(_drift()), filename='other.json')


def test_rejects_invalid_run_identifier():
    doc = _doc(_drift())
    doc['validated_ai_run_id'] = '../../../etc/passwd'
    with pytest.raises(ContractError):
        validate_document(doc)


def test_missing_approved_file_returns_none(tmp_path):
    assert load_approved_patch(_drift(), directory=tmp_path) is None


def test_exact_fingerprint_loads_but_other_schema_does_not(tmp_path):
    p = _drift()
    doc = _doc(p)
    (tmp_path / (doc['schema_fingerprint'] + '.json')).write_text(json.dumps(doc), encoding='utf-8')
    assert load_approved_patch(p, directory=tmp_path) is not None
    p['hourly_units']['t_air'] = 'Fahrenheit'
    assert load_approved_patch(p, directory=tmp_path) is None


def test_invalid_reviewed_file_fails_closed(tmp_path):
    doc = _doc(_drift())
    doc['patch']['mappings'][0]['target'] = 'unapproved_target'
    (tmp_path / (doc['schema_fingerprint'] + '.json')).write_text(json.dumps(doc), encoding='utf-8')
    with pytest.raises(ContractError):
        load_approved_patch(_drift(), directory=tmp_path)


def test_rejects_unexpected_file_in_approved_directory(tmp_path):
    (tmp_path / 'readme.txt').write_text('anything', encoding='utf-8')
    with pytest.raises(ContractError):
        validate_directory(tmp_path)


def test_empty_approved_directory_is_valid(tmp_path):
    (tmp_path / '.gitkeep').touch()
    assert validate_directory(tmp_path) == 0


class _ValidFakeModel:
    def __init__(self):
        self.calls = 0

    def propose(self, prompt):
        self.calls += 1
        return _doc(_drift())['patch']


class _FailIfCalledModel:
    def propose(self, prompt):
        raise AssertionError('Merged approved repair must not invoke an LLM')


def _seed_validated_ai(tmp_path):
    settings = Settings(data_dir=tmp_path / 'data', healing_enabled=True)
    execute(settings, FIXTURE)
    payload = _drift()
    fixture = tmp_path / 'drift.json'
    fixture.write_text(json.dumps(payload), encoding='utf-8')
    model = _ValidFakeModel()
    result = execute(settings, fixture, llm=model)
    assert model.calls == 1 and result['healing_origin'] == 'ai'
    return settings, fixture, result


def test_audited_ai_patch_exports_without_raw_data(tmp_path):
    settings, fixture, result = _seed_validated_ai(tmp_path)
    target = tmp_path / 'approved'
    path = export_approved_candidate(settings, target_dir=target)
    doc = json.loads(path.read_text(encoding='utf-8'))
    assert doc['validated_ai_run_id'] == result['run_id']
    assert doc['schema_fingerprint'] == fingerprint(_drift())
    assert set(doc) == {'format_version', 'schema_fingerprint', 'validated_ai_run_id', 'patch'}
    assert 'utc_offset_seconds' not in path.read_text(encoding='utf-8')
    # Second export is idempotent.
    assert export_approved_candidate(settings, target_dir=target) == path


def test_new_ai_mapping_is_rejected_without_successful_audit(tmp_path):
    settings = Settings(data_dir=tmp_path / 'data', healing_enabled=True)
    execute(settings, FIXTURE)
    with pytest.raises(ValueError, match='No validated AI repair'):
        export_approved_candidate(settings, target_dir=tmp_path / 'approved')


def test_export_does_not_trust_tampered_raw_payload(tmp_path):
    settings, fixture, result = _seed_validated_ai(tmp_path)
    raw_files = list((settings.data_dir / 'bronze').rglob(result['run_id'] + '.json'))
    assert len(raw_files) == 1
    raw_files[0].write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError, match='fingerprint'):
        export_approved_candidate(settings, target_dir=tmp_path / 'approved')


def test_merged_approved_patch_revalidates_and_skips_llm(tmp_path, monkeypatch):
    settings, fixture, result = _seed_validated_ai(tmp_path)
    target = tmp_path / 'approved'
    export_approved_candidate(settings, target_dir=target)
    monkeypatch.setenv('DD_APPROVED_REPAIRS_DIR', str(target))
    reviewed = execute(settings, fixture, llm=_FailIfCalledModel())
    assert reviewed['status'] == 'success'
    assert reviewed['healing_origin'] == 'approved'
    with duckdb.connect(str(settings.db_path), read_only=True) as con:
        assert con.execute("SELECT COUNT(*) FROM healing_attempts WHERE origin='approved'").fetchone()[0] == 1
