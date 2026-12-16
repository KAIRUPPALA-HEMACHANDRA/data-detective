# Data Detective v1.0.0 — release checklist (Windows PowerShell)

## 1. Preflight gates

- Confirm M6 approved repair PR has been reviewed/merged and `main` is current.
- Confirm `git status --short` is empty before final release.
- Run `python -m pytest -q` (all tests), approved-rules validation and isolated chaos rehearsal.
- Run verified backup/restore and read-only preflight against the restored data.
- Re-run local Docker Compose validation and a live fixture ingestion **in an isolated data directory**, then verify dashboard, Prometheus and Telegram alert delivery.
- Run `docker compose ps` and inspect failed/restarting services.
- Check GitHub billing limits, local disk availability, Docker Desktop and Ollama model availability.
- Review security and operational limitations in `docs/OPERATIONS_RUNBOOK.md`.

## 2. PR flow for M7 changes (after files are applied and tested)

```powershell
Set-Location "$HOME\Projects\data-detective-day2"
git switch main
git pull --ff-only origin main
git switch -c feature/m7-resilience-release
# Extract the M7 ZIP into project root if not already applied.
.\.venv\Scripts\python.exe -m pytest -q
git add -- ops scripts tests docs compose.hardened.yaml MILESTONE7.md
git diff --cached --name-only
git diff --cached --check
git commit -m "Add v1 recovery, chaos and release verification"
git push -u origin feature/m7-resilience-release
gh pr create --base main --head feature/m7-resilience-release --title "Milestone 7: recovery, chaos and release hardening" --body "Adds isolated chaos tests, integrity-verified operational snapshots, optional Compose hardening and a release runbook. Requires all CI checks and human review." --draft
```

Verify tests in the PR UI and review every code change. Human explicitly converts to ready and merges after approval:

```powershell
gh pr view --web
# Only after review and success:
gh pr ready
gh pr merge --squash --delete-branch
git switch main
git pull --ff-only origin main
```

If branch protection requires a second reviewer, obtain their approval; do not bypass required checks.

## 3. Release tag — ONLY after every acceptance item passes

```powershell
Set-Location "$HOME\Projects\data-detective-day2"
git switch main
git pull --ff-only origin main
git status --short
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.release_preflight --data-dir .\data
# Inspect output before continuing; a nonempty git status or failed test blocks release.
git tag -a v1.0.0 -m "Data Detective v1.0.0 verified local release"
git push origin v1.0.0
gh run list --limit 5
```

After tag workflow reaches `success`, ensure GHCR has `v1.0.0` and `sha-...` tags. The `latest` tag is published on main branch pushes by the existing workflow. Create a GitHub Release only once verification is finished; summarize the remaining operational limitations honestly.

## 4. Definition of "complete"

Functional v1 means the local pipeline can ingest real data, quarantine drift,
heal validated changes using local Ollama or human-approved rule, schedule and
recover, expose metrics, alert via Telegram, pass offline/restart/chaos tests,
back up & restore core data, and be reproduced from a GitHub repo and versioned
GHCR image. It does NOT mean unlimited unattended AI GitHub PR creation,
multi-cloud high availability, or encrypted off-site storage.
