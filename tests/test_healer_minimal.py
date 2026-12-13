"""Regression checks for minimal AI proposals and operation necessity."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from healer.agent import _prompt
from healer.providers import PATCH_SCHEMA
from pipeline.run import execute
from pipeline.config import Settings
from pipeline.schema import detect_drift
from pipeline.transform import ContractError

FIXTURE = Path(__file__).parent / 'fixtures' / 'normal.json'


def drift_payload():
    payload = json.loads(FIXTURE.read_text(encoding='utf-8'))
    payload['hourly']['t_air'] = payload['hourly'].pop('temperature_2m')
    payload['hourly_units']['t_air'] = payload['hourly_units'].pop('temperature_2m')
    return payload


def test_prompt_scopes_examples_and_disambiguates_target():
    payload = drift_payload()
    prompt = _prompt(payload, detect_drift(payload), '')
    evidence = json.loads(prompt.split('EVIDENCE:\n', 1)[1])
    assert evidence['missing_canonical_fields'] == ['temperature_2m']
    assert evidence['relevant_observed_units']['t_air'] == '°C'
    assert 'hourly.t_air' in evidence['relevant_samples']
    assert 'hourly.time' not in evidence['relevant_samples']
    assert 'WITHOUT hourly.' in prompt
    assert 'never invent a unit conversion' in prompt


def test_json_schema_requires_bare_canonical_mapping_target():
    target_schema = PATCH_SCHEMA['properties']['mappings']['items']['properties']['target']
    assert 'temperature_2m' in target_schema['enum']
    assert 'hourly.temperature_2m' not in target_schema['enum']
    assert PATCH_SCHEMA['properties']['numeric_casts']['items']['enum']


def test_irrelevant_cast_ai_proposal_rejected_and_quarantined(tmp_path):
    settings = Settings(data_dir=tmp_path/'store', healing_enabled=True)
    execute(settings, FIXTURE)
    payload = drift_payload()
    candidate_path = tmp_path/'drift.json'
    candidate_path.write_text(json.dumps(payload), encoding='utf-8')

    class BadModel:
        def propose(self, prompt):
            return {
                'mappings':[{'source':'hourly.t_air','target':'temperature_2m'}],
                'numeric_casts':['relative_humidity_2m'],
                'unit_conversions':[],
            }

    with pytest.raises(ContractError, match='AI repair rejected'):
        execute(settings, candidate_path, llm=BadModel())
    assert len(list((settings.data_dir/'quarantine').rglob('*.reason.json'))) == 1


def test_irrelevant_unit_conversion_rejected(tmp_path):
    settings = Settings(data_dir=tmp_path/'store', healing_enabled=True)
    execute(settings, FIXTURE)
    payload = drift_payload()
    candidate_path = tmp_path/'drift.json'
    candidate_path.write_text(json.dumps(payload), encoding='utf-8')

    class BadModel:
        def propose(self, prompt):
            return {
                'mappings':[{'source':'hourly.t_air','target':'temperature_2m'}],
                'numeric_casts':[],
                'unit_conversions':['temperature_2m'],
            }

    with pytest.raises(ContractError, match='AI repair rejected'):
        execute(settings, candidate_path, llm=BadModel())
    assert len(list((settings.data_dir/'quarantine').rglob('*.reason.json'))) == 1
