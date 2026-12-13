"""Classify Open-Meteo schema changes before transformation.

This module is intentionally independent of the AI provider. A changed required
field fails closed; harmless additional fields may pass but are audited.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any

from pipeline.contract import EXPECTED_UNITS
from pipeline.transform import ContractError


@dataclass(frozen=True)
class Drift:
    kind: str
    path: str
    expected: str
    observed: str
    blocking: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "path": self.path,
            "expected": self.expected,
            "observed": self.observed,
            "blocking": self.blocking,
        }


def _kind(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def fingerprint(payload: dict[str, Any]) -> str:
    """Stable shape/units fingerprint; excludes actual weather values and times."""
    hourly = payload.get("hourly")
    units = payload.get("hourly_units")
    signature: dict[str, Any] = {
        "hourly": {},
        "units": units if isinstance(units, dict) else _kind(units),
        "utc_offset_seconds": payload.get("utc_offset_seconds"),
    }
    if isinstance(hourly, dict):
        for key, value in sorted(hourly.items()):
            if isinstance(value, list):
                signature["hourly"][key] = sorted({_kind(v) for v in value})
            elif isinstance(value, dict):
                signature["hourly"][key] = {k: _kind(v) for k, v in sorted(value.items())}
            else:
                signature["hourly"][key] = _kind(value)
    else:
        signature["hourly"] = _kind(hourly)
    canonical = json.dumps(signature, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _nested_paths(obj: dict[str, Any], target: str, prefix: str = "hourly") -> list[str]:
    matches = []
    for key, value in obj.items():
        path = f"{prefix}.{key}"
        if key == target:
            matches.append(path)
        if isinstance(value, dict):
            matches.extend(_nested_paths(value, target, path))
    return matches


def detect_drift(payload: dict[str, Any]) -> list[Drift]:
    """Return all recognizable differences; blocking differences must quarantine.

    Field additions are safe because transforms use an explicit allowlist.
    Unknown renames, type changes, missing fields and unit changes are blocked.
    """
    events: list[Drift] = []
    hourly = payload.get("hourly")
    units = payload.get("hourly_units")
    if not isinstance(hourly, dict):
        events.append(Drift("missing_object", "hourly", "object", _kind(hourly)))
        hourly = {}
    if not isinstance(units, dict):
        events.append(Drift("missing_object", "hourly_units", "object", _kind(units)))
        units = {}

    if payload.get("utc_offset_seconds") != 0:
        events.append(Drift("timezone_change", "utc_offset_seconds", "0", repr(payload.get("utc_offset_seconds"))))

    expected = {"time", *EXPECTED_UNITS}
    for field in sorted(expected):
        path = f"hourly.{field}"
        if field not in hourly:
            nested = [p for p in _nested_paths(hourly, field) if p != path]
            kind = "nesting_change" if nested else "missing_field"
            events.append(Drift(kind, path, "array", ", ".join(nested) if nested else "absent"))
            continue
        value = hourly[field]
        if not isinstance(value, list) or not value:
            events.append(Drift("type_change", path, "nonempty array", _kind(value)))
            continue
        required_kind = "string" if field == "time" else "number"
        actual_types = sorted({_kind(v) for v in value})
        bad = sorted(set(actual_types) - {required_kind})
        if bad:
            kind = "null_value" if "null" in bad else "value_type_change"
            events.append(Drift(kind, path, required_kind, ",".join(actual_types)))

    for field in sorted(set(hourly) - expected):
        events.append(Drift("added_field", f"hourly.{field}", "not required", "present", False))
    for field, expected_unit in EXPECTED_UNITS.items():
        observed = units.get(field)
        if observed != expected_unit:
            events.append(Drift("unit_change", f"hourly_units.{field}", expected_unit, repr(observed)))

    return events


def reject_blocking(events: list[Drift]) -> None:
    blocking = [event for event in events if event.blocking]
    if blocking:
        brief = "; ".join(f"{d.kind}:{d.path}" for d in blocking[:5])
        raise ContractError(f"Blocking schema drift: {brief}")
