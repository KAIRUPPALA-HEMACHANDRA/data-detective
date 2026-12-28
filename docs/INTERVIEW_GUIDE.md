# Data Detective — concise interview guide

## 45-second explanation

Data Detective is an observable weather ETL pipeline I built in Python. It ingests API or offline JSON, preserves the raw response, validates the schema, writes normalized Parquet and loads analytics into DuckDB. It is idempotent for repeated fixture data. Unexpected schema changes are either rejected and quarantined or repaired through tightly constrained operations that are independently validated. The project runs with Docker Compose, exposes metrics through Pushgateway/Prometheus, and visualizes operations in Grafana. CI validates Python 3.12 on Ubuntu and Windows.

## Evidence-backed talking points

1. **Why Bronze/Silver/Gold?** Preserve forensic raw input; keep a portable analytical intermediate; expose validated queryable records.
2. **How does idempotency work from the user's perspective?** A repeat of the 24-row fixture resulted in two successful audit runs but 24 unique weather rows, rather than 48. Explain the actual table keys from `pipeline/load.py` if asked for SQL specifics.
3. **What happens with schema drift?** Missing required `temperature_2m` caused a blocked run, quarantine artifacts and a failure audit without changing Gold weather rows.
4. **Where does AI fit?** It proposes narrowly defined patches; it does not execute arbitrary code. Known aliases are handled deterministically. Uncertain proposals require historical overlap and pass a separate validator.
5. **How do you prevent false repair?** Validate proposed operations for necessity, schema compatibility and historical consistency; reject unsafe proposals and quarantine.
6. **What did monitoring show?** At the capture point both Prometheus targets were UP and Grafana displayed successful ETL and record counts; do not equate these snapshots with an SLA.
7. **What about tests/CI?** Five focused AI-guardrail tests passed; Ubuntu/Windows CI passed after PR #5. Keep wider test numbers specific to their verified run.
8. **Limitations?** Weather-specific schema and tolerances, a finite historical comparison, and fixture-based simulated-LLM testing rather than proof of live model quality.

## Tech stack

Python, DuckDB, Parquet/PyArrow, Docker Compose, Prometheus, Pushgateway, Grafana, Alertmanager, GitHub Actions, GHCR; bounded repair integrations for local or external LLM providers where configured.
