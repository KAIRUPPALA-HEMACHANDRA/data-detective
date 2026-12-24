# Data Detective — Milestone 3 (AI-healing foundation)

This is an **incremental upgrade** over the Day 2 + Milestone 2 source and a **local test candidate**, not a completed final v1. It does not modify or delete `data/`.

## Included

- `healer/patch.py`: strict, data-only repair plan; no arbitrary Python execution. Supports mapping source fields to canonical names, safe numeric-string casts, and temperature conversions only when metadata explicitly declares Fahrenheit.
- `healer/agent.py`: trusted deterministic rules first; optional real LLM attempts (at most three); independent validation; refusal when uncertain. For uncertain AI mappings, at least three overlapping historical records must match within conservative tolerances.
- `healer/providers.py`: optional HTTP-based Ollama/Gemini providers. Default disabled. Structured JSON parsed through a strict validator; output cannot execute code. Free-tier entitlement for Gemini must be checked in the user's account.
- `healer` results flow through `pipeline.run` when `DD_HEALING=on`; the original drift audit is preserved and successful repair decisions are written to `healing_attempts`.
- `tests/test_healer.py`: ten additional scenarios (fake model in CI; no API charges) supplement the prior 18.
- `scripts/healing_demo.py`: an isolated **real-model** cryptic-rename test; no modification to the existing `data/` folder.

## Testing / applying

1. Back up current source and **keep `data/` intact**.
2. Extract ZIP *over* the existing project root. The ZIP includes only `pipeline/`, `healer/`, `tests/test_healer.py`, `scripts/`, and this document. No requirements or Docker image changes are necessary because it uses the existing `httpx` library.
3. Run from PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pipeline.inspect
.\.venv\Scripts\python.exe -m pipeline.run --fixture tests\fixtures\normal.json
.\.venv\Scripts\python.exe -m pipeline.inspect
```

Expected total: **28 tests** (18 previously passed + 10 new tests), but **these integration tests have not yet been executed by the package author** because the authoring runtime lacks DuckDB and PyArrow. Your local test run is the release gate.

## Choosing an AI model for the required real-model evaluation

On Windows, our first preference is to use a local Ollama model if it is installed and runs adequately on your system. (Its quality is not guaranteed.) Follow the official Ollama download instructions, then choose a small model and start it. For example, a 3B model may work on your GTX 1650 but could be slow or exceed available memory. Test before committing to it.

```powershell
$env:DD_OLLAMA_MODEL = 'qwen2.5-coder:3b'
.\.venv\Scripts\python.exe -m scripts.healing_demo --provider ollama
```

Alternatively, only if you have verified an eligible **no-cost** Gemini API model:

```powershell
$env:GEMINI_API_KEY = Read-Host 'Gemini API key'
$env:DD_GEMINI_MODEL = 'REPLACE_WITH_VERIFIED_FREE_MODEL'
.\.venv\Scripts\python.exe -m scripts.healing_demo --provider gemini
Remove-Item Env:\GEMINI_API_KEY
```

Never post API keys in chat or commit them. The real-model test is not considered passed until its output reports `healed: true`, `healing_origin: ai`. If the model fails, the sample is quarantined and the pipeline refuses to ingest. The original v1 acceptance criteria still apply.

## Enabling healing in the live/fixture ETL

For now healing is **off by default**, preserving Milestone 2 fail-closed behavior. Once verified:

```powershell
$env:DD_HEALING = 'on'
$env:DD_AI_PROVIDER = 'ollama' # or 'gemini'; 'off' uses deterministic rules only
.\.venv\Scripts\python.exe -m pipeline.run
Remove-Item Env:\DD_HEALING
Remove-Item Env:\DD_AI_PROVIDER
```

When Docker is used later, Ollama on Windows will require a configured `host.docker.internal` endpoint (and security review) or a separate container; do not expose Ollama to your LAN to make it work. Scheduled runs, monitoring, Telegram and GitHub PR automation remain future milestones, not removed features.

## Limitations and safety guarantees

- These checks reduce risk but cannot **guarantee** semantic correctness against arbitrary malformed upstream data. Samples and historic forecasts can coincide by chance.
- A source with no overlapping history is escalated when the mapping is uncertain. A correct AI proposal may therefore be rejected by design.
- A declared unit conversion requires historical overlap; it must not silently transform arbitrary numbers.
- `healing_attempts` audits **accepted** patches; failed attempts appear in `pipeline_runs`, `drift_events`, and quarantine evidence. A finer-grained rejected-proposal audit will be included during hardening.
- The current loader retains the latest forecast per `(location_id, ts_utc)`; prior values are in bronze/silver snapshots.
- The repository still needs Docker environment wiring for real AI, scheduling, CI/CD, Prometheus, Grafana, Telegram, PRs, backup/replay and final load-hardening. **None of those approved features have been removed.**
