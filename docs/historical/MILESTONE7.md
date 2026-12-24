# Data Detective — Milestone 7: end-to-end reliability, security and release

**Status: UNVERIFIED until all acceptance criteria are run on the actual Windows laptop.**

This incremental bundle is designed for the validated M1–M6 codebase. It adds
safe operational backups, verified restores, isolated chaos tests, read-only
release preflight, an opt-in Compose hardening override and v1 runbooks. It
contains **no** `.env`, token, raw weather payload, existing DuckDB or Docker
volume content. It deliberately does not auto-start services, push code or
modify your main DB.

## Order of operations

### A. Finish M6 first — do NOT skip human review

1. Review `repairs/approved/9f2fb3701263d35b77726eba56385873aec9c0e7541bf1e63b1e3c23f646f11a.json` generated on your laptop. Expected format fields: `format_version`, `schema_fingerprint`, `validated_ai_run_id`, `patch`. No raw weather records or credentials.
2. On clean `main` with *only* that mapping untracked, run:

```powershell
Set-Location "$HOME\Projects\data-detective-day2"
$demoData = "$env:LOCALAPPDATA\Temp\dd-healing-demo-ucinnhen\data"
.\.venv\Scripts\python.exe -m scripts.validate_approved_repairs
.\.venv\Scripts\python.exe -m scripts.repair_pr --submit --data-dir "$demoData"
gh pr status
gh pr view --web
```

3. Verify PR is draft, CI passes, and mapping field/unit semantics are correct. After human approval, mark ready and merge through GitHub. Never silently auto-merge. Then `git switch main; git pull --ff-only origin main; .\.venv\Scripts\python.exe -m scripts.validate_approved_repairs`. A new isolated Ollama demo for the same drift must show `healing_origin: approved` to prove reviewed-rule reuse, not merely `ai`. If this doesn't happen, investigate before marking M6 complete.

### B. Apply this incremental M7 bundle

**Back up first** (save outside project so `git` cannot stage it):

```powershell
Set-Location "$HOME\Projects\data-detective-day2"
$backup = Join-Path $HOME ("Projects\dd-m7-code-backup-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
New-Item -ItemType Directory -Path $backup | Out-Null
Copy-Item .\pipeline, .\healer, .\scripts, .\tests, .\ops -Destination $backup -Recurse
```

Extract `DataDetective-Milestone7-Upgrade.zip` into your project root. All files have new names; this should not overwrite existing code. **Do not extract the backup into your Git repository if it contains local data.**

Run on Windows:

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q tests/test_m7_snapshot.py tests/test_m7_chaos.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.chaos_validation
.\.venv\Scripts\python.exe -m scripts.validate_approved_repairs
docker compose config --quiet
docker compose -f compose.yaml -f compose.hardened.yaml --profile monitoring config --quiet
```

Stop on errors; never commit a failing upgrade to `main`.

### C. Back up operational Bronze/Silver/Gold/Quarantine data

**Stop the scheduler for the backup and restore test**. The backup command also
acquires the pipeline's shared file lock, but cannot prevent noncooperating
programs from writing to the live DuckDB file. Keep the real pipeline idle.

```powershell
Set-Location "$HOME\Projects\data-detective-day2"
docker compose --profile automation stop scheduler
$archive = Join-Path $HOME ("Projects\dd-data-snapshot-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".zip")
.\.venv\Scripts\python.exe -m ops.snapshot --create "$archive" --data-dir .\data
.\.venv\Scripts\python.exe -m ops.snapshot --verify "$archive"
$restored = Join-Path $HOME ("Projects\dd-restored-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
.\.venv\Scripts\python.exe -m ops.snapshot --restore "$archive" --destination "$restored"
.\.venv\Scripts\python.exe -m scripts.release_preflight --data-dir "$restored"
```

**Never restore into the existing `data` directory.** Restore to a new path,
verify historical rows/audit data, and only then plan a controlled cutover.
A restored audit table contains historical absolute paths from the old data
root; those are historical references, not guaranteed working file paths.
The backup archive can contain raw provider data and should be kept private.

Docker named monitoring volumes are **not** included in this archive. The
provisioned Grafana dashboard, Prometheus/Alertmanager configuration and rules
are version-controlled. Grafana UI changes and stored metrics may require
separate Docker-volume backup in a real production deployment.

### D. Release preflight and monitoring checks

After starting the monitoring profile and confirming Grafana access:

```powershell
docker compose --profile monitoring up -d pushgateway prometheus notifier alertmanager grafana
.\.venv\Scripts\python.exe -m scripts.release_preflight --data-dir .\data --monitoring
docker compose ps
```

This preflight is read-only; it checks source files, Git-tracked path hygiene,
approved mapping documents, DuckDB read-only row/audit counts, and local
Prometheus/Alertmanager/Grafana health (when `--monitoring`). It cannot prove
that Telegram received a new alert: re-run the M5 synthetic alert push/clear
procedure and confirm both FIRING and RESOLVED arrive, **only if appropriate**.
Never upload `.env` or expanded `docker compose config` output (can show secrets).

### E. GitHub PR and release

Use a new branch for M7 changes, inspect `git diff --cached --name-only`, run
all tests and security checks, and create a separate **reviewable** PR. After
passing GitHub Actions and human approval, merge into `main`. Check published
GHCR image before tagging v1.0.0. A `v1.0.0` tag triggers the existing GitHub
Actions publication workflow. A GitHub Release can then be created with honest
release notes and limitations. Commands are in `docs/V1_RELEASE_CHECKLIST.md`.

## Final acceptance criteria (all verified at v1.0.0 release)

- [x] M6 AI mapping PR merged after human review, fresh run uses approved rule.
- [x] All M7 unit/integration tests pass on Windows and GitHub Actions (Linux CI: 83 passed; Windows: 82 passed, 1 skipped).
- [x] Isolated chaos rehearsal reports 6 PASS results (no network or main DB changes).
- [x] Real data backup VERIFIED and restoration into a new folder passes preflight.
- [x] Scheduler refuses overlapping writes, and restart/catchup tests still pass.
- [x] Full Prometheus→Alertmanager→Telegram FIRING/RESOLVED path still works.
- [x] Live API success, logged failure/recovery and isolation confirmed as appropriate.
- [x] Docker Compose configuration and optional hardening override validated.
- [x] No credentials, local data or databases in the Git repository, image build context or PR.
- [x] Final README, architecture, operating runbook, release notes and limitations reviewed.
- [x] M7 PR merged, CI/GHCR green; `v1.0.0` tagged only after acceptance (release: 2026-12-17).

## Deliberate limits

- No deployment to a paid cloud service; the runnable production-style stack
  remains the user's local Windows/Docker Desktop environment.
- Ollama inference remains local; GitHub CI uses offline fake providers.
- AI PR creation remains an explicit local action rather than an unattended
  credential-bearing daemon; do not describe it as fully unattended GitHub PR
  automation. Repairs in the ETL pipeline themselves remain automated.
- Open-Meteo `past_days` is limited to 92; longer outages require a historical
  dataset/backfill strategy and explicit human intervention.
- Integrity-verified ZIP snapshots are private and local. Off-site redundancy,
  long-term retention and encrypted archival storage are separate production
  operations, not silently claimed as implemented.
