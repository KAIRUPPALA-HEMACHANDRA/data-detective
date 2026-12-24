# Publication verification record

**Project:** Data Detective v1.0.0  
**Status:** Public source repository — visibility confirmed on 24 December 2026  
**Release baseline:** `56b7a34b6f55297a07bb4819c00cf9f04620d578`

The owner changed the repository to Public, and GitHub subsequently reported `visibility: public`. The visibility change is complete. Further dependency and container maintenance is separate work; the checks below are not a security certification.

## Credential checks completed

| Check | Evidence and scope | Result |
| --- | --- | --- |
| Main-line source review | Four historical main-branch snapshots; 72 unique nonempty blobs screened for selected credential signatures | No selected signatures matched |
| Existing Actions logs | 14 non-skipped job logs across nine runs, reviewed on 23 December 2026 | No selected token/key signatures matched |
| Merged PR history | PR #1/#2 patches and returned discussion timelines | No selected credential signatures matched |
| Independent Git-history scan | Owner-supplied terminal output: Gitleaks 8.30.1, after fetching remote heads, tags and PR heads; full local clone; 10 commits scanned | No leaks found; exit code 0 |

The independent scan ran with the repository mounted read-only, scanner networking disabled, and secret redaction enabled. Its scanner image ID was:

`sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f`

These results describe the commits and logs available at the time of each check. They do not cover ignored local files, all possible credentials, every form of personal information, or later changes.

## Dependency audit findings

The owner ran pip-audit 2.10.1 against the project's existing Windows Python environment using a separate audit-tool environment. It returned exit code 1 and reported **49 advisory entries across four packages**:

| Package | Installed version | Project role |
| --- | --- | --- |
| filelock | 3.20.0 | Runtime file locking |
| pyarrow | 20.0.0 | Runtime Arrow/Parquet processing |
| pytest | 8.4.2 | Development and CI tests |
| pip | 24.2 | Package installation tooling |

The displayed output contains repeated advisory IDs; 49 entries must not be described as 49 distinct, confirmed exploitable vulnerabilities. Full applicability review and remediation remain open. No dependency upgrades or application-code changes were made during publication preparation.

The Git secret scan and the package vulnerability audit answer different questions. Passing the former does not clear the latter.

## Other review limits

- Five retained Docker build-record artifacts were enumerated, but their contents were not inspected.
- Container vulnerability scanning has not been completed in this publication workflow.
- Complete manual review of personal information in historical metadata has not been recorded.
- The project has no project-wide LICENSE at this review point. Provider/model terms and any future reuse license need separate consideration.
- GitHub repository visibility and GHCR package visibility are separate. Public source access does not establish anonymous image-pull access.
- Separately saved handover/documentation bundles have not been cleared for bulk publication. See the [documentation guide](README.md) for the selected visitor-facing material.

## Documentation scope

The documentation update describes the released project, adds an isolated Windows offline demo, preserves existing environment settings and `.env` files, and labels historical milestone instructions. It does not modify pipeline source, dependency pins, Docker configuration, operational databases, or credentials.

Local audit reports, raw operational data and backup archives remain outside this documentation set.
