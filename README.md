# Data Detective — Autonomous Weather Data Pipeline

![Python](https://img.shields.io/badge/Python-3.12-3776AB) ![Docker](https://img.shields.io/badge/Docker-Compose-2496ED) ![CI](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF) ![Status](https://img.shields.io/badge/Status-v1%20release%20candidate-orange)

**Data Detective** is a self-healing, independently validated weather-data engineering pipeline built with Python, DuckDB, Parquet, Docker, a local Ollama LLM, Prometheus, Grafana, Alertmanager and Telegram.

The project is being developed milestone by milestone using a **zero-paid-services** constraint. It is still a work in progress; this repository is not production-ready.

## Architecture

```text
Open-Meteo API / offline fixture
          |
          v
    Bronze: raw JSON
          |
          v
   Schema drift detector
          |
          +--> blocking drift --> deterministic validator
          |                            |
          |                            +--> approved fingerprint mapping (reviewed PR)
          |                            |
          |                            +--> local Ollama proposal (bounded operations)
          |                            |
          |                            +--> independent validation + audit
          |                            |
          |                            +--> quarantine and fail closed on unsafe data
          v
    Silver: Parquet
          |
          v
    Gold: DuckDB upsert
          |
          +--> Pushgateway --> Prometheus --> Grafana
                                  |
                                  +--> Alertmanager --> notifier --> Telegram

Supercronic + file locking + catch-up: scheduled, single-writer ingestion
GitHub Actions: offline Python tests and reviewed repair rules; GHCR image after CI
```

## Milestone status

| Milestone | Verified so far |
| --- | --- |
| M1 — ETL and layered storage | Passed locally: bronze/silver/gold, idempotency |
| M2 — Drift and quarantine | Passed locally: schema contract and audit |
| M3 — Local AI-healing | Passed locally with real Ollama Qwen 2.5 Coder 3B |
| M4 — Scheduling and catch-up | Passed: Docker, clock/catch-up, restart, cron-triggered run |
| M5 — Observability and Telegram | Passed: Grafana populated, alerts firing/resolved, messages delivered |
| M6 — CI/CD, GHCR, reviewed AI repair PRs | Verified: GitHub CI, GHCR publishing, reviewed AI repair PR and approved mapping reuse |
| M7 — Final integrated release | Local integration verified; final Linux CI and release publication pending |

## Requirements

- Python 3.12 for local development.
- Docker Desktop with Linux containers (on Windows, WSL2 recommended).
- Ollama accessible locally for the optional real-model healing path; CI uses fake/offline models.
- Git and [GitHub CLI](https://cli.github.com/) for draft PR submission. GHCR publication uses GitHub Actions' built-in token.
- No secrets in GitHub, source files, test fixtures, or issue descriptions.

## Start and test locally

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.validate_approved_repairs
```

Run one isolated offline ETL without impacting any existing DB:

```powershell
$env:DATA_DETECTIVE_DATA_DIR = 'data/m6-local-demo'
.\.venv\Scripts\python.exe -m pipeline.run --fixture tests/fixtures/normal.json
.\.venv\Scripts\python.exe -m pipeline.inspect
Remove-Item Env:\DATA_DETECTIVE_DATA_DIR
```

For Docker, build the image only until you've verified existing database locks and service configuration:

```powershell
docker compose config --quiet
docker compose build etl
docker compose run --rm --no-deps --entrypoint python etl -m scripts.validate_approved_repairs
```

> Do not run a default `docker compose up -d` as an exploratory command: it can start the ETL against your main `data/` directory. Prefer explicit services and isolated test data.

## Monitoring

Copy `.env.m5.example` to `.env` and fill secrets **only locally**. To start only monitoring services:

```powershell
docker compose --profile monitoring up -d pushgateway prometheus notifier alertmanager grafana
```

| Service | Local URL |
| --- | --- |
| Grafana | http://localhost:3000 |
| Prometheus | http://localhost:9090 |
| Pushgateway | http://localhost:9091 |
| Alertmanager | http://localhost:9093 |

`GF_ADMIN_PASSWORD` in `.env` is for initial Grafana setup; change the password using the existing Grafana account UI after initialization. Bot credentials stay inside `.env` and are loaded only by the notifier.

## CI/CD and reviewed repairs

See **[MILESTONE6.md](MILESTONE6.md)** for GitHub repository setup, workflow permissions, GHCR publication and the local `gh`-based draft PR creation procedure. A validated AI repair is exported to a bounded JSON patch tied to one schema fingerprint; **merging a human-reviewed PR** is required before a reusable mapping is deployed. All future applications of that mapping remain subject to independent runtime validation and historical overlap.

## Local data and security

- `data/` contains raw data, DuckDB, locks, quarantine and snapshots. Its contents must never be committed.
- `.env` contains credentials for Grafana and Telegram and must never be committed.
- No generated Python code from an LLM is executed. Invalid or uncertain repairs fail closed and can quarantine their raw inputs.
- GitHub-hosted CI does not depend on a personal GPU, local DuckDB, Open-Meteo access, or Telegram credentials.
- Open-Meteo forecast data is used for personal/non-commercial learning; follow the provider's applicable terms and attribution requirements.

## Limitations and roadmap

On a laptop, scheduled jobs run only while Docker Desktop and the laptop are running. Local recovery, verified backup and restore, chaos rehearsals and hardened Docker operation have been demonstrated. Final release publication remains subject to CI and release acceptance checks. The broader project scope has not been reduced.


## Reliability and operational documentation

- [Milestone 7 implementation](MILESTONE7.md)
- [Operations and incident response runbook](docs/OPERATIONS_RUNBOOK.md)
- [v1.0.0 release checklist](docs/V1_RELEASE_CHECKLIST.md)

### Verified integration results

- Windows regression suite: 82 passed, 1 privilege-dependent symlink test skipped.
- Six isolated chaos engineering scenarios passed.
- Operational data backup and restoration verified.
- Live release preflight: 15 checks passed.
- Live API catch-up: 504 rows processed, increasing unique Gold records from 144 to 576.
- Hardened Docker deployment and scheduler startup verified.
- Telegram failure and recovery notifications delivered.
- Human-reviewed AI repair mapping successfully reused at runtime.

### Operational limitations

This is a local, single-host, production-style engineering project, not a
high-availability cloud deployment. Scheduling requires a running host and
Docker Desktop. AI repair PR submission requires explicit operator action.
Local backup archives are integrity-verified but not encrypted.

