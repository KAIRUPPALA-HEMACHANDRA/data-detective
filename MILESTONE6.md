# Data Detective — Milestone 6: GitHub CI/CD, GHCR and reviewed AI repair PRs

This incremental upgrade builds on the **verified Milestone 5 source**. It adds a complete local-to-GitHub *reviewable* PR path, CI and GHCR publication; it does not perform GitHub operations by itself. Do not mark the GitHub portion complete until the workflow actually runs successfully in your own repository.

## Architecture / safety boundary

1. Existing local Ollama AI detects and proposes a **data-only** patch. The existing validator rejects any invalid proposal and requires historical overlap for uncertain changes.
2. Only **successful, audited `origin='ai'` runs** are eligible for export. `scripts.repair_pr` independently rechecks the bronze payload, schema fingerprint and patch against local gold history. It writes **only** `repairs/approved/<schema-sha256>.json`: no weather values, tokens, database or raw files.
3. `--export` is **local only**. `--submit` (explicit opt-in) creates a `repair/<fingerprint>` Git branch and a **draft PR** using pre-authenticated `gh` CLI; no auto-merge. It refuses if the working tree has unrelated edits.
4. PRs run read-only GitHub Actions (Python tests, approved JSON validation, Compose validation). A human reviews semantics and merges the PR deliberately. Protect `main` with required `test` checks where your repository settings support it.
5. **After merge**, on a future payload with the exact same schema fingerprint, the approved patch can be reused with `healing_origin='approved'`. Reuse still passes the **full independent** validator, including historical-overlap requirements; unsafe or changed inputs are rejected. Even a reviewed patch never executes AI-authored Python.
6. Commits to `main`, semver `vX.Y.Z` tags, and manual workflow dispatch run tests before publishing an OCI image to `ghcr.io/<owner>/<repo>`. This uses the short-lived `GITHUB_TOKEN` with `packages: write` **only for the publish job**. PR jobs get read-only permission and never publish.

**Limitations:** Automatic PR export is currently an **explicit local CLI action** after a successful AI run (not a background watcher). It requires an initialized GitHub remote and `gh` login. GitHub Actions cannot access your laptop's local DuckDB/bronze files or Ollama model. All exports and model inference remain local. Fully unattended proposal submission would require a carefully permissioned local agent in final deployment and is deliberately not enabled by default.

## Apply incrementally on Windows

1. Open Docker Desktop only if running Docker tests. Leave the scheduler stopped to avoid competing DuckDB writers.
2. From the project root (`$HOME\Projects\data-detective-day2`), back up `.gitignore`, `.dockerignore`, `Dockerfile`, and `healer\agent.py` plus the main DB as you normally do before applying an upgrade.
3. Extract `DataDetective-Milestone6-Upgrade.zip` into the project root using `Expand-Archive -Force`. It **does not contain** data, DB, or `.env`.
4. Run:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.validate_approved_repairs
docker compose config --quiet
```

The previous baseline was **57 passing tests** after the Milestone 5 fix. Milestone 6 adds 14 tests (target **71**). Stop on any failure.

5. Rebuild without starting or modifying the main database:

```powershell
docker compose build etl
docker compose run --rm --no-deps --entrypoint python etl -m scripts.validate_approved_repairs
```

## Prepare GitHub — no credentials in .env/Git history

Check the existing repository state first:

```powershell
git status --short
git remote -v
gh --version
gh auth status
```

If `gh` is not installed, install GitHub CLI with `winget install --id GitHub.cli -e` and restart PowerShell, then `gh auth login` using browser authentication. Only create a new repository if you don't already have one for this project. Use a unique repository name (e.g., `data-detective`), do not overwrite an unrelated Git repo. Never commit `.env`, `.venv`, `data/`, credentials, Telegram token, or Grafana password. Confirm staged files with `git diff --cached --name-only` and `git status` **before** committing. Prefer GitHub UI for repository setup if uncertain.

To create a new repo from a clean local project (if there is no existing `.git`):

```powershell
git init -b main
git add .
git status --short
git diff --cached --name-only
# After reviewing the list and ensuring no sensitive files:
git commit -m "Data Detective: verified M1-M6 baseline"
gh repo create data-detective --private --source . --remote origin --push
```

If an origin already exists, **do not** run `gh repo create`; use your current remote and verify its destination first. Private Actions are subject to included usage/limits; public repositories generally have free standard runner minutes. Check GitHub billing/usage and set an appropriate limit before switching visibility. **Don't promise unlimited free private Actions minutes.**

GitHub Actions lives at `.github/workflows/ci-cd.yml`. For a fresh repository, push to `main` triggers the workflow. On PRs, CI tests and proposal validation run without write permission. On `main` pushes/tags, `publish` waits for `test` and publishes `latest` plus a commit-SHA tag. GHCR images are often **private by default** until you explicitly change package visibility.

## Exercise a genuine AI-repair draft PR — without sharing data

You have already run real Ollama demos in previous milestones. Produce a fresh isolated demo (or locate its retained data directory):

```powershell
.\.venv\Scripts\python.exe -m scripts.healing_demo --provider ollama
```

That command prints a location ending in `dd-healing-demo-...\data`; copy the data directory path from your terminal, **not the token**. Export a sanitized, audited proposal (substitute the real path):

```powershell
.\.venv\Scripts\python.exe -m scripts.repair_pr --export --data-dir "C:\Users\YOUR_USER\AppData\Local\Temp\dd-healing-demo-XXXX\data"
```

Read the generated `repairs/approved/<64-hex>.json`. It should contain only an immutable source fingerprint, run ID and limited patch operation arrays. First push your Milestone 6 baseline to `main`. To submit (once `gh` authenticated, a clean `main` branch, and the sole change is the new untracked approved candidate):

```powershell
.\.venv\Scripts\python.exe -m scripts.repair_pr --submit --data-dir "C:\Users\YOUR_USER\AppData\Local\Temp\dd-healing-demo-XXXX\data"
```

This command deliberately creates a **draft** PR and doesn't merge. Review the PR's JSON diff, GitHub Actions results and field/unit semantics. When safe, merge manually; merge makes the fingerprint-scoped mapping available in the next rebuilt app image. Before merging, consider whether the upstream field rename is stable or transient.

### Notes

- To avoid spurious Git warnings, do not add an approved repair JSON file with arbitrary contents or an AI output copied from chat. Export only from validated local audit.
- No GitHub credentials or personal access tokens need to be placed in `.env` to publish GHCR from GitHub Actions. Local `gh` uses the authentication stored by GitHub CLI.
- CI runs Python 3.12 tests using local/fake LLMs — it does not require your GPU, Ollama, Telegram, or external data APIs.
- The `.dockerignore` prevents `.env`, local DuckDB, temporary files and Git metadata from entering Docker's build context.
- This artifact does not enable unattended local scheduling or push anything to GitHub automatically.
- The project still needs integrated deployment hardening, backup/restore checks, wider chaos scenarios, true external service failure tests, documentation and complete v1 validation in **Milestone 7**.
