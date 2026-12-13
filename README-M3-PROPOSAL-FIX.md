# Data Detective — Minimal AI Repair Proposal Fix

**Purpose:** Address Qwen2.5-Coder 3B proposing ten operations for a single `t_air` → `temperature_2m` rename, using `hourly.temperature_2m` instead of the bare canonical target, and inventing unnecessary casts/unit changes.

**Upgrade contains no data files** and does not change the approved complete-v1 feature scope.

## Changes

- `healer/agent.py`: scopes prompt evidence to changed/unknown fields, gives clear source-vs-target naming rules, and validates each mapping, cast, and unit conversion against actual observed drift/data before applying it. Existing historical overlap checks remain.
- `healer/providers.py`: model-facing JSON Schema constrains canonical target names, casts, and conversion names. `Patch.from_dict` still independently enforces the contract.
- `tests/test_healer_minimal.py`: four regression tests verifying prompt scope and rejecting unnecessary operations.

## Windows installation

From `C:\Users\hemac\Projects\data-detective-day2`:

1. Shut down any runs that may be using the database.
2. Copy the existing `healer/agent.py` and `healer/providers.py` into a backup folder.
3. Extract the ZIP **over your project root** (`-Force`). Do not extract into a nested folder.
4. Run ` .\.venv\Scripts\python.exe -m pytest -q` — target **32 passed** (28 existing + 4 new).
5. Run ` .\.venv\Scripts\python.exe -m scripts.healing_demo --provider ollama` with `DD_OLLAMA_MODEL=qwen2.5-coder:3b` set.

## Caveats

- A real model may still fail or respond ambiguously. Do **not** loosen patch limits to force a pass; inspect the next AI proposal and correct the prompt/evidence strategy if needed.
- The real-model demo uses isolated temporary data. Existing DuckDB contents should not change.
- Passing offline tests is not a substitute for demonstrating a real-model accepted repair.
