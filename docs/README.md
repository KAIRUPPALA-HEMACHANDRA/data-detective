# Data Detective documentation guide

Start with the [project README](../README.md). It describes v1.0.0, the system architecture, the verified release results, and a Windows PowerShell offline demo.

## Reading order

| Reader's goal | Read | How to use it |
| --- | --- | --- |
| Understand the problem and architecture | [Project README](../README.md#architecture) | Current overview of ingestion, repair validation, storage and monitoring |
| Try the project without service credentials | [Offline quick start](../README.md#quick-start--safe-offline-windows-powershell) | Creates a separate demo data directory; Python dependencies require internet for installation |
| Operate a local deployment | [Operations runbook](OPERATIONS_RUNBOOK.md) | Start/stop, incident response, backup/restore and deployment limits |
| Inspect released code and CI evidence | [v1.0.0 release](https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective/releases/tag/v1.0.0) and [Actions](https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective/actions) | Historical evidence; successful CI is not a reading of today's laptop health |
| Understand reviewed repair promotion | [Milestone 6](../docs/historical/MILESTONE6.md) | Implementation background; submitting or merging a repair is an explicit operator action |
| Understand recovery and failure tests | [Milestone 7](../docs/historical/MILESTONE7.md) | Implementation background and isolated operational rehearsals |
| Review publication and maintenance status | [Publication verification record](PUBLIC_READINESS_CHECKLIST.md) | Public visibility, completed checks, scope limits and maintenance findings |

## Historical documents

[Milestone 3](../docs/historical/MILESTONE3.md), [Milestone 4](../docs/historical/MILESTONE4.md), [Milestone 5](../docs/historical/MILESTONE5.md), [Milestone 6](../docs/historical/MILESTONE6.md), [Milestone 7](../docs/historical/MILESTONE7.md), and the [v1 release checklist](V1_RELEASE_CHECKLIST.md) record the build process. Their pending checkboxes and pre-release instructions describe that earlier stage. The v1.0.0 release already exists; do not recreate its tag by replaying the checklist.

Some historical commands use the author's local folder names. Use your own checkout path and review commands before running them.

## Public documentation selection

The visitor-facing set is the project README, this guide, the operations runbook, released source and tests, and linked GitHub release/CI evidence. Existing milestone notes remain available as labelled historical background.

The separately saved Phase 1–4 handover/documentation ZIPs have not been reviewed here for public publication. Do not upload them wholesale. A future public architecture, setup, or demonstration document should be extracted and reviewed individually.

Keep local `.env` files, databases, raw operational exports, backup archives, credential inventories, and unreviewed screenshots or terminal transcripts outside the public documentation set. The synthetic test fixture and declarative Grafana dashboard already in source are reproducible examples.

## Project boundaries

The delivered system operates on one host. Ollama is optional for the offline demonstration, and the AI proposes constrained data mappings rather than executable source code. See the README for the complete limitations and model/provider considerations.
