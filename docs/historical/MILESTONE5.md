# Data Detective — Milestone 5: Local Observability and Notifications

This upgrade is an **additive change to the verified Milestone 4 project**. It adds four opt-in monitoring services plus a Telegram notifier. It does not contain or overwrite `data/`, `.env`, or an existing DuckDB file. It preserves your original ETL, schema drift, AI healing and scheduling behavior.

## New components

- **Python Prometheus client** pushes low-cardinality ETL outcomes and **durable aggregate** audit metrics at the end of `python -m pipeline.run` and `python -m pipeline.schedule --once`. Export is disabled unless `DD_PUSHGATEWAY_URL` is set. Metrics push errors are best-effort warnings, not ETL failures.
- **Pushgateway** receives batch-job gauges and persists them to a Docker volume (`10s` flush).
- **Prometheus** scrapes Pushgateway every 15 seconds, records data in a 30-day-retention Docker volume and evaluates alert rules.
- **Grafana** loads the data source and a **12-panel** dashboard automatically; dashboard and user configuration persist in a named Docker volume.
- **Alertmanager** groups, silences and retries alert notifications.
- **Telegram relay** receives Alertmanager webhooks and sends plain-text messages through Telegram Bot API. If the token/chat ID are absent, alerts remain visible in Alertmanager, while the relay logs `TELEGRAM NOT CONFIGURED` instead of pretending a message was sent.

## Secrets and limitations

- Telegram credentials are **optional**, but actual Telegram delivery cannot be verified without user-provided bot token and chat ID. Never send these values into this conversation. Put them in your own local `.env`, which Git ignores.
- Grafana ports 3000, Prometheus 9090, Pushgateway 9091, and Alertmanager 9093 are bound to **127.0.0.1** on the Windows host, rather than the public network.
- Metrics are keyed by `location`, not individual run IDs (avoids unbounded Prometheus label cardinality). Durable run counts come from DuckDB rather than per-process Prometheus counters.
- The latest-run telemetry state changes on each run. Historical values persist in Prometheus while its data volume is retained.
- Supercronic is still **opt-in**. The monitoring stack does not start a scheduler or run ETL automatically. If you enable the daily scheduler later, it will inherit `DD_PUSHGATEWAY_URL` from `.env`.
- Dashboard metrics represent the last observed pipeline run; AI-demo scripts using their own direct execute() are not pushed (the main scheduled/CLI entry points are instrumented).
- Only a local laptop scheduler is available in this milestone. If the PC is off, automatic jobs and alerts are also off.

## WINDOWS POWERSHELL: apply and test in safe order

**1) Close any Python/DuckDB process using the project. Make a backup before extraction:**

```powershell
Set-Location "$HOME\Projects\data-detective-day2"
$backup = Join-Path $HOME ("Projects\dd-m5-backup-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item .\pipeline, .\healer, .\scripts, .\tests, .\ops -Destination $backup -Recurse
Copy-Item .\Dockerfile, .\compose.yaml, .\requirements.txt -Destination $backup
Copy-Item .\data\gold\weather.duckdb -Destination $backup
Write-Host "Backup saved: $backup"
```

**2) Download `DataDetective-Milestone5-Upgrade.zip` to Downloads, then extract:**

```powershell
Expand-Archive -Path "$HOME\Downloads\DataDetective-Milestone5-Upgrade.zip" -DestinationPath (Get-Location).Path -Force
```

**3) Install/test Python dependencies:**

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
```

Expected **56 tests**: previously 46 + 10 new pure/offline tests. If failed, stop; send error output.

**4) Create the local `.env` if not present, then edit it:**

```powershell
if (-not (Test-Path .\.env)) { Copy-Item .\.env.m5.example .\.env }
notepad .\.env
```

Make sure `DD_PUSHGATEWAY_URL=http://pushgateway:9091` is present. Choose a strong `GF_ADMIN_PASSWORD`. Leave Telegram variables empty until you have bot credentials. **Never share the `.env` file or paste its contents in chat.**

**5) Validate Compose. Do not start `etl` or `scheduler` yet:**

```powershell
docker compose config --quiet
docker compose --profile monitoring up -d --build pushgateway prometheus notifier alertmanager grafana
```

We intentionally named the five monitoring services. `docker compose up -d` without service arguments would also start the default `etl` service against the main data dir.

**6) Observe containers:**

```powershell
docker compose ps -a
docker compose logs --tail 40 prometheus pushgateway alertmanager notifier grafana
```

Open local browsers:

- Grafana: http://localhost:3000 (admin / your `GF_ADMIN_PASSWORD`; find dashboard in *Data Detective*)
- Prometheus: http://localhost:9090 (Status > Targets / Alerts)
- Alertmanager: http://localhost:9093 (current alerts and silences)
- Pushgateway: http://localhost:9091 (pushed metrics)

**7) Perform an isolated metrics smoke test, without modifying the main database:**

```powershell
docker compose run --rm -e DATA_DETECTIVE_DATA_DIR=/app/data/m5-observability-smoke --entrypoint python etl -m pipeline.schedule --once --fixture tests/fixtures/normal.json
```

Inspect `http://localhost:9091/metrics` for `dd_pipeline_last_run_success`, `dd_pipeline_stored_weather_rows` and `dd_pipeline_last_success_timestamp_seconds`, or query them in Prometheus/Grafana. Verify ETL success + 24 unique records:

```powershell
docker compose run --rm -e DATA_DETECTIVE_DATA_DIR=/app/data/m5-observability-smoke --entrypoint python etl -m pipeline.inspect
```

**8) Optional synthetic failure alert, without failing the real pipeline:**

```powershell
docker compose run --rm --entrypoint python etl -m scripts.alert_smoke --push
```

The synthetic series uses `location=m5-alert-smoke`, not the real weather location. Check the Alertmanager UI for `DDPipelineLastRunFailed` after evaluation and grouping delay. If you configured Telegram, a notification should arrive there. Clear the synthetic metrics afterwards:

```powershell
docker compose run --rm --entrypoint python etl -m scripts.alert_smoke --clear
```

**9) Optional Telegram setup:**

1. In Telegram, create a bot using **@BotFather**. Keep the token private.
2. Open a direct chat with your new bot and send `/start`.
3. Determine your private chat ID using the Telegram Bot API `getUpdates` method, or a trusted method of your choice. Do not post bot tokens, the full API URL, or your chat ID in chat.
4. Set `DD_TELEGRAM_BOT_TOKEN` and `DD_TELEGRAM_CHAT_ID` in `.env` (both are used only by `notifier`).
5. Restart the notifier to load `.env` changes:

```powershell
docker compose --profile monitoring up -d --force-recreate --no-deps notifier
```

Test an explicitly requested Telegram send:

```powershell
docker compose exec notifier python -m notify.test_send
```

The direct test prints only the acknowledgement, not any credentials.

## Alert rules

- `DDPipelineLastRunFailed`: current attempted ETL failed.
- `DDPipelineMissedRun`: last successful run is more than 27 hours ago.
- `DDPipelineTelemetryMissing`: no metric has ever been published (new setup/monitoring disconnected).
- `DDPipelineDriftDetected`: latest audited run logged schema drift.
- `DDPipelineQuarantined`: a failed run stored raw quarantine data.
- `DDPipelineAIRepair`: latest run applied a **validated AI** repair.
- `DDPushgatewayDown`: Prometheus cannot scrape Pushgateway.

Alerting integration: Prometheus → Alertmanager → internal notifier → Telegram API. When Telegram is not configured, Alertmanager and Grafana still operate locally.

## Failure handling

- If image downloads fail, retry the specific `docker compose ... up` command once; do not change your pipeline or database.
- If the Docker run reports `MONITORING WARNING`, the ETL may still have succeeded; inspect `pushgateway` and the Compose `.env` value.
- Never use `docker compose down -v` (it destroys the monitoring volumes).
- Old Milestone 4 tests stay included; `tests/test_schedule.py` bundles the UTC assertion correction (`== 2`) from our last debugging session.
- The bundled `tests/test_observability.py` are offline and **do not send real Telegram messages**.
