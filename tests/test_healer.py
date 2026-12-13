"""Milestone 3: deterministic repairs, constrained model proposals and escalation."""
from copy import deepcopy
import json
from pathlib import Path
import pytest
import duckdb
from healer.agent import heal
from healer.patch import Patch, apply_patch
from pipeline.config import Settings
from pipeline.run import execute
from pipeline.transform import ContractError

FIXTURE = Path(__file__).parent / 'fixtures' / 'normal.json'


def fixture_payload():
    return json.loads(FIXTURE.read_text(encoding='utf-8'))


def save(tmp_path, p):
    path=tmp_path/'drift.json'
    path.write_text(json.dumps(p),encoding='utf-8')
    return path


def db_count(settings):
    with duckdb.connect(str(settings.db_path),read_only=True) as conn:
        return conn.execute('select count(*) from weather_hourly').fetchone()[0]


class FakeLLM:
    def __init__(self, proposals):
        self.proposals=list(proposals)
        self.prompts=[]

    def propose(self,prompt):
        self.prompts.append(prompt)
        return self.proposals[min(len(self.prompts)-1,len(self.proposals)-1)]


def patch(mappings=(),casts=(),conversions=()):
    return {'mappings':list(mappings),'numeric_casts':list(casts),'unit_conversions':list(conversions)}


def test_strict_patch_rejects_extra_fields():
    with pytest.raises(ContractError):
        Patch.from_dict({**patch(), 'python_code':'print(1)'})


def test_patch_never_mutates_source():
    p=fixture_payload()
    original=deepcopy(p)
    p['hourly']['temp_2m']=p['hourly'].pop('temperature_2m')
    p['hourly_units']['temp_2m']=p['hourly_units'].pop('temperature_2m')
    unchanged=deepcopy(p)
    repaired=apply_patch(p,Patch.from_dict(patch([{'source':'hourly.temp_2m','target':'temperature_2m'}])))
    assert repaired['hourly']==original['hourly']
    assert repaired['hourly_units']==original['hourly_units']
    assert p==unchanged


def test_known_alias_heals_without_ai(tmp_path):
    s=Settings(data_dir=tmp_path/'store',healing_enabled=True)
    p=fixture_payload()
    p['hourly']['temp_2m']=p['hourly'].pop('temperature_2m')
    p['hourly_units']['temp_2m']=p['hourly_units'].pop('temperature_2m')
    result=execute(s,save(tmp_path,p))
    assert result['healed'] and result['healing_origin']=='rules'
    assert db_count(s)==24


def test_numeric_strings_heal_without_ai(tmp_path):
    s=Settings(data_dir=tmp_path/'store',healing_enabled=True)
    p=fixture_payload()
    p['hourly']['temperature_2m']=[str(x) for x in p['hourly']['temperature_2m']]
    result=execute(s,save(tmp_path,p))
    assert result['healed'] and result['healing_origin']=='rules'


def test_unit_conversion_is_verified_against_history(tmp_path):
    s=Settings(data_dir=tmp_path/'store',healing_enabled=True)
    execute(s,FIXTURE)
    p=fixture_payload()
    p['hourly']['temperature_2m']=[x*9/5+32 for x in p['hourly']['temperature_2m']]
    p['hourly_units']['temperature_2m']='°F'
    result=execute(s,save(tmp_path,p))
    assert result['healed'] and result['healing_origin']=='rules'
    assert db_count(s)==24


def test_undeclared_unit_change_never_loads(tmp_path):
    s=Settings(data_dir=tmp_path/'store',healing_enabled=True)
    execute(s,FIXTURE)
    p=fixture_payload()
    p['hourly']['temperature_2m']=[x*9/5+32 for x in p['hourly']['temperature_2m']]
    # Unit metadata still claims Celsius.
    with pytest.raises(ContractError):
        execute(s,save(tmp_path,p))
    assert db_count(s)==24


def test_cryptic_rename_uses_ai_and_overlap(tmp_path):
    s=Settings(data_dir=tmp_path/'store',healing_enabled=True)
    execute(s,FIXTURE)
    p=fixture_payload()
    p['hourly']['t_air']=p['hourly'].pop('temperature_2m')
    p['hourly_units']['t_air']=p['hourly_units'].pop('temperature_2m')
    fake=FakeLLM([patch([{'source':'hourly.t_air','target':'temperature_2m'}])])
    result=execute(s,save(tmp_path,p),llm=fake)
    assert result['healed'] and result['healing_origin']=='ai'
    assert len(fake.prompts)==1
    assert db_count(s)==24
    with duckdb.connect(str(s.db_path),read_only=True) as conn:
        assert conn.execute('select count(*) from healing_attempts where origin=?',['ai']).fetchone()[0]==1


def test_bad_ai_proposal_is_rejected_with_quarantine(tmp_path):
    s=Settings(data_dir=tmp_path/'store',healing_enabled=True)
    execute(s,FIXTURE)
    p=fixture_payload()
    # The units claim temperature but actually values come from humidity.
    p['hourly']['t_air']=p['hourly'].pop('temperature_2m')
    p['hourly']['t_air']=p['hourly']['relative_humidity_2m']
    p['hourly_units']['t_air']=p['hourly_units'].pop('temperature_2m')
    fake=FakeLLM([patch([{'source':'hourly.t_air','target':'temperature_2m'}])])
    with pytest.raises(ContractError,match='AI repair rejected'):
        execute(s,save(tmp_path,p),llm=fake)
    assert len(fake.prompts)==3
    assert db_count(s)==24
    assert len(list((s.data_dir/'quarantine').rglob('*.reason.json')))==1


def test_ai_requires_historical_overlap(tmp_path):
    s=Settings(data_dir=tmp_path/'store',healing_enabled=True)
    p=fixture_payload()
    p['hourly']['t_air']=p['hourly'].pop('temperature_2m')
    p['hourly_units']['t_air']=p['hourly_units'].pop('temperature_2m')
    fake=FakeLLM([patch([{'source':'hourly.t_air','target':'temperature_2m'}])])
    with pytest.raises(ContractError,match='AI repair rejected'):
        execute(s,save(tmp_path,p),llm=fake)
    assert db_count(s)==0


def test_healing_is_disabled_by_default(tmp_path):
    s=Settings(data_dir=tmp_path/'store')
    p=fixture_payload()
    p['hourly']['temp_2m']=p['hourly'].pop('temperature_2m')
    p['hourly_units']['temp_2m']=p['hourly_units'].pop('temperature_2m')
    with pytest.raises(ContractError,match='Blocking schema drift'):
        execute(s,save(tmp_path,p))
