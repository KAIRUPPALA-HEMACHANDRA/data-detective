"""Network extraction with bounded retries. Preserve received bytes before parsing."""
from __future__ import annotations
import json
import os
from pathlib import Path
import time
import httpx
from pipeline.config import Settings

HOURLY_FIELDS = (
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "wind_speed_10m",
)


def fetch_weather(settings: Settings, client: httpx.Client | None = None, *, past_days: int = 1) -> bytes:
    if not isinstance(past_days, int) or isinstance(past_days, bool) or not 1 <= past_days <= 92:
        raise ValueError("past_days must be an integer between 1 and 92")
    params = {
        "latitude": settings.latitude,
        "longitude": settings.longitude,
        "hourly": ",".join(HOURLY_FIELDS),
        "forecast_days": 2,
        "past_days": past_days,
        "timezone": "UTC",
        "temperature_unit": "celsius",
        "wind_speed_unit": "kmh",
        "precipitation_unit": "mm",
    }
    owns_client = client is None
    if client is None:
        client = httpx.Client(timeout=15, follow_redirects=True)
    try:
        for attempt in range(3):
            try:
                response = client.get(settings.endpoint, params=params)
                # Retry only transient statuses.
                if response.status_code == 429 or response.status_code >= 500:
                    response.raise_for_status()
                response.raise_for_status()
                return response.content
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                retryable = isinstance(exc, httpx.TransportError) or (
                    exc.response.status_code == 429 or exc.response.status_code >= 500
                )
                if not retryable or attempt == 2:
                    raise
                time.sleep(2 ** attempt)
    finally:
        if owns_client:
            client.close()
    raise RuntimeError("Weather API retry attempts exhausted")


def preserve_raw(settings: Settings, run_id: str, body: bytes) -> Path:
    """Write the original response bytes via atomic rename; never overwrite a prior run."""
    from datetime import datetime, timezone
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    folder = settings.data_dir / "bronze" / f"date={day}"
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / f"{run_id}.json"
    temp = folder / f".{run_id}.partial"
    try:
        with temp.open("wb") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, final)
    finally:
        temp.unlink(missing_ok=True)
    return final


def parse_json_bytes(body: bytes) -> dict:
    payload = json.loads(body)
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object at the root")
    return payload
