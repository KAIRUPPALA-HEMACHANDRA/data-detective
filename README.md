# Data Detective — AI-Assisted Self-Healing Data Pipeline

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB)](https://www.python.org/) [![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED)](https://docs.docker.com/compose/) [![Release](https://img.shields.io/badge/Release-v1.0.0-2ea44f)](https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective/releases/tag/v1.0.0) [![GitHub Actions](https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective/actions/workflows/ci-cd.yml/badge.svg?branch=main)](https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective/actions/workflows/ci-cd.yml)

**Data Detective** is a local-first data engineering system that detects unexpected changes in incoming weather-data schemas, proposes bounded AI-assisted repairs, independently validates them, and quarantines unsafe records instead of silently corrupting the analytical database.

It combines **Python, Open-Meteo, Apache Arrow, Parquet, DuckDB, Ollama, Docker Compose, Prometheus, Grafana, Alertmanager, Telegram, and GitHub Actions**.

**Release:** [v1.0.0](https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective/releases/tag/v1.0.0) (17 December 2026, IST). The seven planned v1 milestones are complete. This is a verified, **single-host, production-style learning/portfolio project**, not a hosted service, high-availability deployment, or SLA-backed production platform.

## Why build it?

External APIs can change without warning. A renamed field, unexpected type, or incorrect unit may break an ETL job—or worse, introduce inaccurate data. Data Detective makes changes observable and routes uncertain cases through a limited, reviewable repair process.

The weather feed is a concrete example; the architectural focus is **data quality, constrained AI, idempotency, recovery, and operational reliability**.

## Architecture

```mermaid
flowchart TD
    A[Open-Meteo API or offline fixture] --> B[Bronze: original JSON]
    B --> C{Schema drift?}
    C -->|No blocking drift| F[Typed transformation and validation]
    C -->|Blocking drift| D[Repair selection]
    D --> E[Exact approved mapping / deterministic rules / optional Ollama proposal]
    E --> G{Independent validation passes?}
    G -->|Yes| F
    G -->|No| Q[Quarantine + failed-run audit]
    F --> H[Silver: compressed Parquet]
    H --> I[Gold: DuckDB upsert + audit tables]
    I --> J[Pushgateway]
    J --> K[Prometheus]
    K --> L[Grafana]
    K --> M[Alertmanager]
    M --> N[Telegram notifier]
    S[Supercronic + catch-up + file lock] -.-> A
    CI[GitHub Actions + tests + GHCR] -.-> S
```

The AI does **not** execute generated source code. Proposals are constrained JSON operations (field mappings, numeric casts, and supported unit conversion), subject to independent contract and historical-overlap checks. A reusable reviewed mapping is tied to the exact source schema fingerprint.

## What is included?

| Capability | v1 implementation |
| --- | --- |
| Ingestion | HTTPX/Open-Meteo and deterministic offline fixtures; bounded retries |
| Data engineering | Raw Bronze JSON, typed Silver Parquet (Zstandard), analytical Gold DuckDB |
| Quality controls | Schema fingerprints, drift classification, numeric range checks, quarantine |
| AI-assisted repair | Reviewed fingerprint mapping → deterministic rules → optional local Ollama proposal |
| Audit and repeatability | Run identifiers, drift/repair history, transactional Gold upserts |
| Automation | Supercronic schedule, last-success watermark, 92-day catch-up bound, file locking |
| Monitoring | Pushgateway, 17 Prometheus metrics, Grafana panels, seven alert rules, Telegram relay |
| Release engineering | Pytest, GitHub Actions, reviewed repair PRs, GHCR image publication |
| Recovery | Integrity-verified ZIP snapshots, isolated restore, release preflight and chaos rehearsals |

### Verified v1.0.0 evidence

| Check | Recorded result |
| --- | --- |
| Linux CI regression tests | **83 passed** |
| Windows tests | **82 passed, 1 skipped** (symlink privilege requirement) |
| Isolated chaos scenarios | **6 passed** |
| Live release preflight | **15 checks passed** |
| Historical catch-up example | 504 records processed; Gold grew from 144 to 576 unique keys |
| Backup and recovery | Real core-data snapshot verified and restored to a separate directory |
| Alerts | Telegram FIRING and RESOLVED notifications delivered |
| Reviewed repair reuse | A merged, fingerprint-scoped repair was reused and validated |

These are **historical release-verification results**, not live service-health readings or continuous performance guarantees. See the [release](https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective/releases/tag/v1.0.0) and [workflow history](https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective/actions) for traceability.

## Quick start — safe, offline, Windows PowerShell

**Requirements:** Git, Python 3.12, and internet access for installing Python dependencies. You do **not** need Docker, Ollama, an API key, or Telegram to run the offline fixture.

```powershell
git clone https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective.git
Set-Location .\data-detective

py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.validate_approved_repairs
```

Run an **isolated fixture ingestion**, without touching any existing operational database. Paste the entire block together:

```powershell
& {
    $demoSettings = @{
        DATA_DETECTIVE_DATA_DIR = "data/public-demo-$([guid]::NewGuid().ToString('N'))"
        DD_HEALING = "off"
        DD_AI_PROVIDER = "off"
        DD_PUSHGATEWAY_URL = ""
    }
    $previousSettings = @{}
    foreach ($name in $demoSettings.Keys) {
        $previousSettings[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
    }
    try {
        foreach ($name in $demoSettings.Keys) {
            [Environment]::SetEnvironmentVariable($name, $demoSettings[$name], "Process")
        }
        .\.venv\Scripts\python.exe -m pipeline.run --fixture tests/fixtures/normal.json
        if ($LASTEXITCODE -ne 0) { throw "Offline ingestion failed." }
        .\.venv\Scripts\python.exe -m pipeline.inspect
        if ($LASTEXITCODE -ne 0) { throw "Database inspection failed." }
    }
    finally {
        foreach ($name in $previousSettings.Keys) {
            [Environment]::SetEnvironmentVariable($name, $previousSettings[$name], "Process")
        }
    }
}
```

Expected: a successful JSON result with a run ID, processed row count, and raw/Parquet/database paths. Each execution of this block creates a new demo directory and restores the previous environment settings afterward. To explore Gold idempotency, run the ingestion command twice inside the same `try` block; per-run Bronze/Silver files and audit rows will still accumulate.

### Optional: Docker monitoring

For local Docker monitoring, install Docker Desktop (WSL 2 recommended on Windows) and review the [operations runbook](docs/OPERATIONS_RUNBOOK.md). Create **.env locally** from **.env.m5.example**; configure a strong Grafana password and optional Telegram details. Never commit or share your real .env.

```powershell
if (-not (Test-Path .env)) {
    Copy-Item .env.m5.example .env
}
# Edit .env locally; set GF_ADMIN_PASSWORD before starting Grafana.
docker compose --profile monitoring config --quiet
docker compose --profile monitoring up -d pushgateway prometheus notifier alertmanager grafana
```

Local interfaces (bound to 127.0.0.1 in the supplied Compose file):

| Interface | URL |
| --- | --- |
| Grafana | http://localhost:3000 |
| Prometheus | http://localhost:9090 |
| Pushgateway | http://localhost:9091 |
| Alertmanager | http://localhost:9093 |

**Avoid exploratory default Docker Compose startup:** the ETL service can run against the main mounted data directory. The scheduler also attempts ingestion at startup. Use explicitly selected services and isolated data for demonstrations.

Ollama inference is optional. The verified local model was **qwen2.5-coder:3b**; CI runs offline using test doubles, not the user's local LLM.

## Documentation

Start with the [documentation guide](docs/README.md) for architecture, setup, operations, release evidence, and the distinction between current guidance and historical milestone notes.

## Repository map

- **pipeline/** — configuration, extraction, drift detection, transform, DuckDB load, scheduler and quarantine.
- **healer/** and **repairs/approved/** — constrained AI repair, independent validation, reviewed rules.
- **observability/** and **notify/** — metric export and Telegram relay.
- **ops/** — scheduling, Prometheus, Grafana, Alertmanager, and backup/restore.
- **scripts/** — chaos validation, repair proposal review, alert smoke tests, release preflight.
- **tests/** — offline regression and failure tests.
- **docs/** — checked-in operations runbook and release checklist.
- **docs/historical/** — archived milestone notes (MILESTONE3–MILESTONE7) and the M3/M5 fix READMEs; historical implementation background that should not be interpreted as current release status.
## Release and review

- [GitHub Release v1.0.0](https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective/releases/tag/v1.0.0)
- [PR #1: reviewed AI mapping](https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective/pull/1)
- [PR #2: final integration and release readiness](https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective/pull/2)
- [GitHub Actions results](https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective/actions)

Container image reference: **ghcr.io/kairuppala-hemachandra/data-detective:v1.0.0**. The GHCR package is public; anonymous pulls work with `docker pull ghcr.io/kairuppala-hemachandra/data-detective:v1.0.0`.

## Important limits and responsible use

- This system runs on a **single host**; schedules do not run while the host or Docker Desktop is off.
- The scheduler enforces a **92-day catch-up cap** in code; older gaps need an explicit backfill strategy.
- Local snapshots use integrity checks but are **not encrypted or off-site backups**. Docker monitoring named volumes are not included.
- AI repairs are **bounded and conservative**, not guaranteed to fix any schema. Draft repair PR submission and merging require explicit human action.
- The default Open-Meteo free offering and the selected AI model may restrict commercial use. Review current provider and model terms before redistribution or commercial deployment.
- The repository is released under the **MIT License**; see [LICENSE](LICENSE). The default Open-Meteo offering and the selected AI model may still restrict commercial use — review current provider and model terms before redistribution or commercial deployment.
- Do not publish credentials, chat IDs, raw private operational files, Grafana sessions, local databases, or unreviewed screenshots.

## Project status

**v1.0.0 is released, the source repository is public, and the GHCR image is public.** The [publication verification record](docs/PUBLIC_READINESS_CHECKLIST.md) describes a historical security review. Project dependency pins were subsequently updated in [PR #4](https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective/pull/4), and a follow-up pip-audit against requirements-dev.txt reported no known vulnerabilities at the time of checking. Continued dependency and container security reviews remain future maintenance. The project is MIT-licensed; see [LICENSE](LICENSE) and [CHANGELOG.md](CHANGELOG.md).

Maintained by [KAIRUPPALA-HEMACHANDRA](https://github.com/KAIRUPPALA-HEMACHANDRA).


## Demonstration and observability

Data Detective is a Python weather-data ETL project that stores raw JSON in Bronze, transformed Parquet in Silver, and validated analytical records in DuckDB (Gold). Its data-quality controls detect blocking schema drift, quarantine rejected input, and allow constrained, independently validated repairs. The runtime includes Docker-based scheduling and a Prometheus/Pushgateway/Grafana monitoring stack.

### Operational monitoring

The screenshots below show a locally running instance. Values are **point-in-time measurements**, not guaranteed performance or availability statistics.

![Data Detective Grafana overview](docs/assets/grafana-overview.png)

![Schema drift, quarantine and monitoring health panels](docs/assets/grafana-reliability.png)

![Prometheus target health](docs/assets/prometheus-targets.png)

### Reproducible validation (December 27, 2026)

- Offline fixture ingestion: **24 rows processed**, **24 unique Gold rows**.
- Replaying the same fixture: another **24 rows processed**, while Gold still held **24 unique rows** (idempotent load).
- Missing required `hourly.temperature_2m`: **exit code 1**, failed run audited, rejected payload and reason preserved in quarantine; Gold still had **24 rows**.
- Known field alias `temp_2m`: **24 rows processed**, `healed: true`, `healing_origin: rules`; one validated healing recorded.
- AI proposal safety controls: **5 targeted regression tests passed** using simulated model responses (not a live LLM validation).
- Prometheus: **2/2 configured scrape targets UP** at screenshot time.

The reproducible fixture contains historical data for November 24, 2026; it is **not live weather data**. The Grafana screenshots are from the operational instance, not the isolated fixture database. See [Portfolio demo notes](docs/PORTFOLIO_DEMO.md) and [Architecture overview](docs/ARCHITECTURE_OVERVIEW.md).
