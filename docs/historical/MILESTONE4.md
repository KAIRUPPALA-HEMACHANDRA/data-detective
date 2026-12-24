# Data Detective — Milestone 4: scheduler, catch-up, locking & Docker AI connectivity

This incremental upgrade preserves all existing `data/` files and database tables.

## What changed

- Added `pipeline.schedule` for UTC catch-up planning and daily execution.
- `pipeline.extract.fetch_weather` accepts `past_days` (Open-Meteo permits 0–92; we use 1–92).
- Prevents duplicate **concurrent** writers with an OS-backed file lock (filelock).
- Automatically recovers missed **hourly weather data** within 92 past days when the scheduler restarts or next runs. It fetches the *available historical weather values*, not a reconstructed copy of each original forecast issuance.
- The Docker image now includes `healer/` and `scripts/`, fixing the previous missing-code integration gap.
- Added an optional Docker Compose `scheduler` service running Supercronic (00:30 UTC; 06:00 IST), with catch-up on startup.
- Added a read-only `scripts.check_ollama` command for Windows→Docker Ollama networking diagnosis.

## Important limitations

- Local execution requires Docker Desktop and the laptop to be running. When off, cron doesn't run; on next start the scheduler catches up.
- The Open-Meteo Forecast API has a maximum `past_days=92`. Beyond this, the application errors explicitly. Historical archive retrieval is a separate recovery procedure, not silently treated as a success.
- Concurrent writes from Docker containers sharing the same Linux bind mount are guarded. Avoid running a native Windows Python ingestion concurrently with Docker: POSIX and Windows file locking semantics can differ across a WSL2-mounted volume.
- The weather table stores the **latest value** for each location and timestamp, not each historical forecast revision. Repeated calls are idempotent by `(location_id, ts_utc)`.
- Docker-to-Ollama may require network configuration. Do not change Ollama to `0.0.0.0` automatically; check results first and apply a narrowly scoped firewall rule only if needed.

## Apply from PowerShell (project root)

Before extraction, create a backup of `pipeline/`, `healer/`, `compose.yaml`, `Dockerfile`, `requirements.txt`, and `data/gold/weather.duckdb` while no pipeline process is writing. The ZIP contains no `data/` directory and does not overwrite user data.

```
Expand-Archive "$HOME\Downloads\DataDetective-Milestone4-Upgrade.zip" -DestinationPath (Get-Location).Path -Force
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pipeline.schedule --plan
```

Then check from Windows:

```
.\.venv\Scripts\python.exe -m scripts.check_ollama
```

Build and test Docker:

```
docker compose config --quiet
docker compose build
docker compose run --rm --entrypoint python etl -m scripts.check_ollama
```

Once networking and tests pass, run a scheduled *offline* smoke test on a temporary store if desired, then start the scheduler intentionally:

```
docker compose --profile automation up -d scheduler
docker compose --profile automation logs --tail 100 scheduler
docker compose --profile automation ps
docker compose --profile automation stop scheduler
```

The `scheduler` container runs one catch-up on startup and thereafter at 00:30 UTC. Its first startup can make a live API call and modify your *existing* `data/gold/weather.duckdb`. Back it up before starting. Stop the scheduler when you want a quiet laptop.

For a read-only scheduler plan inside Docker:

```
docker compose run --rm --entrypoint python etl -m pipeline.schedule --plan
```

## Acceptance gates

1. Prior 32 tests plus added scheduling tests all pass (expected 46 total).
2. `pipeline.schedule --plan` gives a reasonable catch-up window.
3. Host and container can both reach Ollama API and find `qwen2.5-coder:3b`.
4. Docker build and scheduler startup succeed; catch-up or normal live processing logs a successful run.
5. After restarting scheduler, database persists and no duplicate key rows appear.
6. The simulated real-model healing through a container is verified separately. See `scripts.healing_demo`—the container includes the offline test fixture.
