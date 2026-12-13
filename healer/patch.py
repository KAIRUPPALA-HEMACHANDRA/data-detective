"""Strict data-only recovery patch. Invalid proposals never mutate the original payload."""
from __future__ import annotations
from copy import deepcopy
from dataclasses import dataclass
import math
import re
from typing import Any

from pipeline.contract import EXPECTED_UNITS
from pipeline.transform import ContractError

FIELDS = frozenset(EXPECTED_UNITS)
SOURCE_PATTERN = re.compile(r'^hourly(?:\.[a-zA-Z_][a-zA-Z0-9_]*){1,3}$')
NUMERIC_PATTERN = re.compile(r'^\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\s*$')


@dataclass(frozen=True)
class Mapping:
    source: str
    target: str


@dataclass(frozen=True)
class Patch:
    mappings: tuple[Mapping, ...] = ()
    numeric_casts: tuple[str, ...] = ()
    unit_conversions: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, obj: Any) -> 'Patch':
        if not isinstance(obj, dict) or set(obj) != {'mappings', 'numeric_casts', 'unit_conversions'}:
            raise ContractError('Patch must contain exactly mappings, numeric_casts, unit_conversions')
        mapping_data, casts, conversions = (obj[k] for k in ('mappings','numeric_casts','unit_conversions'))
        if not isinstance(mapping_data,list) or not isinstance(casts,list) or not isinstance(conversions,list):
            raise ContractError('Patch operation collections must be arrays')
        if len(mapping_data) + len(casts) + len(conversions) > 8:
            raise ContractError('Patch exceeds operation limit')
        mappings = []
        for item in mapping_data:
            if (not isinstance(item,dict) or set(item) != {'source','target'} or
                not isinstance(item['source'],str) or not SOURCE_PATTERN.fullmatch(item['source']) or
                not isinstance(item['target'],str) or item['target'] not in FIELDS):
                raise ContractError('Unapproved mapping operation')
            mappings.append(Mapping(item['source'], item['target']))
        if len({m.target for m in mappings}) != len(mappings) or len({m.source for m in mappings}) != len(mappings):
            raise ContractError('Duplicate patch mapping')
        for values, allowed in ((casts,FIELDS),(conversions,{'temperature_2m'})):
            if any(not isinstance(x,str) or x not in allowed for x in values) or len(set(values))!=len(values):
                raise ContractError('Unapproved or repeated patch operation')
        if not (mappings or casts or conversions):
            raise ContractError('Empty patch is not a repair')
        return cls(tuple(mappings), tuple(casts), tuple(conversions))

    def as_dict(self):
        return {'mappings':[{'source':m.source,'target':m.target} for m in self.mappings],
                'numeric_casts':list(self.numeric_casts), 'unit_conversions':list(self.unit_conversions)}


def _pop_source(hourly: dict, path: str):
    parts = path.split('.')[1:]
    cur = hourly
    for p in parts[:-1]:
        if not isinstance(cur,dict) or p not in cur or not isinstance(cur[p],dict):
            raise ContractError('Patch source path not found')
        cur = cur[p]
    if parts[-1] not in cur:
        raise ContractError('Patch source field not found')
    return cur.pop(parts[-1])


def apply_patch(payload: dict, patch: Patch) -> dict:
    """Apply only the permitted operations to a deep copy. No arbitrary expressions."""
    p = deepcopy(payload)
    hourly = p.get('hourly')
    units = p.get('hourly_units')
    if not isinstance(hourly,dict) or not isinstance(units,dict):
        raise ContractError('Missing hourly or hourly_units')
    for mapping in patch.mappings:
        target = mapping.target
        if target in hourly:
            raise ContractError('Cannot overwrite an existing target')
        value = _pop_source(hourly, mapping.source)
        if not isinstance(value,list) or not value:
            raise ContractError('Patch source must be a nonempty array')
        hourly[target] = value
        source_field = mapping.source.split('.')[-1]
        if source_field in units and source_field != target:
            source_unit = units.pop(source_field)
            if target in units and units[target] != source_unit:
                raise ContractError('Contradictory source unit metadata')
            units[target] = source_unit
        if target not in units:
            raise ContractError('Repair lacks authoritative unit metadata')
    for field in patch.numeric_casts:
        arr = hourly.get(field)
        if not isinstance(arr,list) or not arr:
            raise ContractError('Numeric cast target is missing')
        result = []
        for v in arr:
            if isinstance(v,bool) or v is None:
                raise ContractError('Cannot cast boolean or null')
            if isinstance(v,str) and NUMERIC_PATTERN.fullmatch(v):
                v = float(v)
            if not isinstance(v,(int,float)) or not math.isfinite(v):
                raise ContractError('Cannot safely cast value')
            result.append(v)
        hourly[field] = result
    for field in patch.unit_conversions:
        if field != 'temperature_2m' or units.get(field) not in ('°F','Fahrenheit'):
            raise ContractError('Cannot convert without declared Fahrenheit metadata')
        arr = hourly.get(field)
        if not isinstance(arr,list) or any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in arr):
            raise ContractError('Conversion requires finite numeric values')
        hourly[field] = [(x-32.0)*5.0/9.0 for x in arr]
        units[field] = EXPECTED_UNITS[field]
    return p
