"""Preserve rejected raw payloads and reason metadata for forensic replay."""
from __future__ import annotations
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil

from pipeline.config import Settings


def quarantine_raw(settings: Settings, run_id: str, raw_path: Path, *, reason: str,
                   drifts: list[dict], schema_fingerprint: str | None) -> tuple[Path, Path]:
    dest = settings.data_dir / "quarantine" / f"date={datetime.now(timezone.utc):%Y-%m-%d}"
    dest.mkdir(parents=True, exist_ok=True)
    quarantined = dest / f"{run_id}.json"
    reason_file = dest / f"{run_id}.reason.json"
    raw_tmp = dest / f".{run_id}.partial"
    reason_tmp = dest / f".{run_id}.reason.partial"
    info = {
        "run_id": run_id,
        "original_raw_path": str(raw_path),
        "reason": reason,
        "schema_fingerprint": schema_fingerprint,
        "drifts": drifts,
        "quarantined_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "quarantined",
    }
    try:
        shutil.copyfile(raw_path, raw_tmp)
        os.replace(raw_tmp, quarantined)
        reason_tmp.write_text(json.dumps(info, indent=2), encoding="utf-8")
        os.replace(reason_tmp, reason_file)
    finally:
        raw_tmp.unlink(missing_ok=True)
        reason_tmp.unlink(missing_ok=True)
    return quarantined, reason_file
