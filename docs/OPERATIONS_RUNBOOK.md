# Data Detective v1 — operations and incident response

## Start/stop

Start Docker Desktop. From project root:

```powershell
docker compose --profile monitoring up -d pushgateway prometheus notifier alertmanager grafana
# Optional daily ingestion schedule; use only when planned:
docker compose --profile automation up -d scheduler
# Stop scheduled ingestion before backup or changes:
docker compose --profile automation stop scheduler
# Stop monitoring without deleting volumes:
docker compose --profile monitoring stop pushgateway prometheus notifier alertmanager grafana
```

Metrics: `http://localhost:9090`; Alertmanager: `http://localhost:9093`;
Pushgateway: `http://localhost:9091`; Grafana: `http://localhost:3000`.
All published UI ports are bound to `127.0.0.1` in `compose.yaml`; do not
expose them publicly without authentication, HTTPS and access controls.

## Data layout

- `data/bronze/`: source JSON archive and replay input.
- `data/silver/`: Parquet transformed records.
- `data/gold/weather.duckdb`: upserted hourly records plus execution, drift
  and healing audit.
- `data/quarantine/`: problematic raw payload and reason metadata.
- `data/locks/etl.lock`: nonblocking advisory single-writer guard.
- `repairs/approved/`: Git-tracked fingerprint-specific, independently
  revalidated repair rules; only reviewed mappings should be merged.

## Recover from incidents

**ETL failure / bad schema**: open Grafana and Prometheus alerts, inspect
`docker compose logs --tail 100 scheduler`, inspect audit using
`python -m pipeline.inspect`, check quarantine reason. Correct upstream mapping
only after verifying units and historical overlap. Never delete raw records.

**Ollama unavailable**: run `ollama list`, verify host Ollama service and
`DD_OLLAMA_URL` for container-to-host connectivity. The validator must not
apply a low-confidence unreviewed patch. A previously approved exact
fingerprint mapping may be reusable without inference, but is still independently
validated against historical data.

**Network outage**: the run should be recorded as failed without overwriting
prior gold rows. A later successful scheduled run catches up within the 92-day
Forecast API window. Beyond 92 days, halt and choose an explicit historical
backfill strategy; never silently treat the gap as recovered.

**Prometheus or Telegram outage**: check container health/logs, metrics scraping
at Prometheus and configured notifier logs. Recheck with `scripts.alert_smoke`
`--push` then `--clear`, confirming FIRING and RESOLVED in Telegram. Alert timing
can be affected by `for`, grouping, evaluation and resend intervals.

**Data loss**: stop scheduler, check that no external DuckDB writer is open,
verify a core-data snapshot via `python -m ops.snapshot --verify FILE.zip`,
restore to a NEW folder with `--destination`, and use
`python -m scripts.release_preflight --data-dir NEW_FOLDER` to check actual
restored DB rows. Controlled cutover is a separate deliberate operator action.
Never unzip into active `data` blindly.

**Disk pressure**: check retention. Bronze/Silver, quarantine, DuckDB and
Prometheus/Grafana persistent volumes grow. Snapshot ZIP is NOT encrypted.
Store sensitive archives outside Git, access-restricted, with an explicit
retention schedule. Monitor free disk before a long-running schedule.

## Security and limitations

- `.env` holds Telegram token, Chat ID, local Grafana password. Do not commit,
  paste or publish `.env`. If leaked, rotate the Telegram token in BotFather
  and the Grafana password, then recreate affected containers.
- Never run `docker compose config` without `--quiet` in screenshots; expanded
  environment values can expose credentials.
- GHCR package may be private; authenticated pulls are required. CI uses a
  short-lived `GITHUB_TOKEN`, not a stored local PAT.
- CI on GitHub can't access local Ollama, desktop DuckDB or Telegram: it tests
  deterministic offline fixtures. Local production checks remain mandatory.
- Core-data snapshots do not include named monitoring volumes. Grafana
  provisioned dashboards and monitoring rules can be recreated from Git, but
  UI-created changes and historical metrics require separate volume backup.
- Docker Compose on a single Windows laptop is not HA or an SLA-backed cloud
  deployment. Hardware failure while laptop is off stops all operations.
- Optional `compose.hardened.yaml` caps container log rotation and disables
  privilege escalation. Use only after `docker compose ... config --quiet` and
  live smoke tests pass; it does not substitute for container image scanning.
