"""Typed Arrow transform and numerical data-quality validation."""
from __future__ import annotations
from datetime import datetime, timezone
import math
import pyarrow as pa

from pipeline.contract import EXPECTED_UNITS

class ContractError(ValueError):
    """Response shape/units do not conform to our accepted contract."""

SCHEMA = pa.schema([
    ("location_id", pa.string()),
    ("ts_utc", pa.timestamp("us", tz="UTC")),
    ("temperature_c", pa.float64()),
    ("relative_humidity_pct", pa.float64()),
    ("precipitation_mm", pa.float64()),
    ("wind_speed_kmh", pa.float64()),
    ("source_run_id", pa.string()),
    ("ingested_at", pa.timestamp("us", tz="UTC")),
])


def _required_mapping(obj: dict, key: str) -> dict:
    value = obj.get(key)
    if not isinstance(value, dict):
        raise ContractError(f"Missing or invalid object: {key}")
    return value


def _number(value: object, field: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise ContractError(f"Non-numeric or missing value in {field}: {value!r}")
    result = float(value)
    if not math.isfinite(result) or not minimum <= result <= maximum:
        raise ContractError(f"Out-of-range value in {field}: {value!r}")
    return result


def build_table(payload: dict, location_id: str, run_id: str) -> pa.Table:
    hourly = _required_mapping(payload, "hourly")
    units = _required_mapping(payload, "hourly_units")
    if payload.get("utc_offset_seconds") != 0:
        raise ContractError("Expected UTC timestamps (utc_offset_seconds = 0)")
    for name, expected in EXPECTED_UNITS.items():
        if units.get(name) != expected:
            raise ContractError(f"Unexpected units for {name}: {units.get(name)!r}")
    fields = ("time", *EXPECTED_UNITS.keys())
    arrays = {}
    for field in fields:
        value = hourly.get(field)
        if not isinstance(value, list) or len(value) == 0:
            raise ContractError(f"Missing/empty hourly array: {field}")
        arrays[field] = value
    length = len(arrays["time"])
    if any(len(values) != length for values in arrays.values()):
        raise ContractError("Hourly arrays have different lengths")

    ingested_at = datetime.now(timezone.utc)
    records = []
    timestamps = set()
    for i in range(length):
        try:
            ts = datetime.fromisoformat(arrays["time"][i])
        except (TypeError, ValueError) as exc:
            raise ContractError(f"Invalid timestamp at row {i}") from exc
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        else:
            ts = ts.astimezone(timezone.utc)
        if ts in timestamps:
            raise ContractError(f"Duplicate timestamp in source payload: {ts}")
        timestamps.add(ts)
        records.append({
            "location_id": location_id,
            "ts_utc": ts,
            "temperature_c": _number(arrays["temperature_2m"][i], "temperature_2m", -100, 70),
            "relative_humidity_pct": _number(arrays["relative_humidity_2m"][i], "relative_humidity_2m", 0, 100),
            "precipitation_mm": _number(arrays["precipitation"][i], "precipitation", 0, 1000),
            "wind_speed_kmh": _number(arrays["wind_speed_10m"][i], "wind_speed_10m", 0, 500),
            "source_run_id": run_id,
            "ingested_at": ingested_at,
        })
    return pa.Table.from_pylist(records, schema=SCHEMA)
