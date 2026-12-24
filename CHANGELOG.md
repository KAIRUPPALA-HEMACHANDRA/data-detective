# Changelog

All notable changes to Data Detective are recorded here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and this project adheres to [Semantic Versioning](https://semver.org/).

## [1.0.0] — 2026-12-17

First tagged release. Seven milestones delivered as a verified
single-host, production-style learning/portfolio project.

### Added
- **M1 — Baseline ETL.** Open-Meteo ingestion with HTTPX, atomic
  Bronze JSON preservation, Silver Parquet (Zstandard compressed),
  and transactional Gold DuckDB upserts keyed by
  `(location_id, ts_utc)`.
- **M2 — Schema drift detection.** SHA-256 schema fingerprint,
  classification of missing fields, nesting changes, type changes,
  unit changes, and null values. Blocking drifts fail closed and
  route raw payloads to quarantine with reason metadata.
- **M3 — AI-assisted healing foundation.** Deterministic rules
  first; optional local Ollama / Gemini proposals. Strict
  data-only `Patch` with bounded mappings, numeric casts, and
  Fahrenheit→Celsius conversions. Independent validator with
  historical-overlap guard (minimum three overlapping records
  within conservative tolerances) for uncertain repairs.
- **M4 — Scheduler and catch-up.** Supercronic schedule at
  00:30 UTC, 92-day catch-up window, file-locked single-writer
  guard, and a `check_ollama` connectivity diagnostic.
- **M5 — Observability and notifications.** 17 Prometheus gauges
  pushed via Pushgateway, 12-panel provisioned Grafana dashboard,
  7 alert rules, Alertmanager routing, and a Telegram webhook
  relay with token-safe logging.
- **M6 — Reviewed AI-repair PR flow.** `scripts.repair_pr` exports
  an audited AI mapping as a fingerprint-scoped JSON document and
  can create a draft PR through `gh`. Approved mappings are reused
  with `healing_origin=approved` and still pass the full
  validator.
- **M7 — Reliability and release.** Integrity-verified ZIP
  snapshots with isolated restore, offline chaos rehearsal,
  read-only release preflight, optional Compose hardening
  override, and GHCR image publication through GitHub Actions on
  tagged releases.

### Verified at release
- 83 tests passed on Linux CI, 82 passed and 1 skipped on Windows.
- 6 chaos scenarios passed in isolation.
- Backup created, verified, and restored to a separate directory.
- Alertmanager → Telegram FIRING and RESOLVED path delivered.
- Reviewed repair PR merged and reused with `healing_origin=approved`.

### Known limitations
- Single-host deployment; no high-availability or SLA.
- Local snapshots are not encrypted or off-site.
- Open-Meteo past-days is capped at 92; longer gaps need a
  manual backfill strategy.
- GHCR package may be private; anonymous pulls not guaranteed.
- 49 dependency-audit advisory entries across 4 packages remain
  open for applicability review.

[1.0.0]: https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective/releases/tag/v1.0.0
