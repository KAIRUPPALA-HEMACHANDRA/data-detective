# Security Policy

## Supported versions

Only the latest release (currently v1.0.0) is actively supported.

## Reporting a vulnerability

Please report security issues privately through
[GitHub Security Advisories](https://github.com/KAIRUPPALA-HEMACHANDRA/data-detective/security/advisories/new)
rather than opening a public issue.

Include as much of the following as you can:

- A description of the issue and its impact
- Steps to reproduce it on a local offline fixture if possible
- Any proof-of-concept payload, with weather values redacted
- Your assessment of severity

I aim to acknowledge reports within 7 days and will coordinate a fix
and disclosure timeline with you. Please do not share the details
publicly until a fix is released.

## Scope

In scope: the Python pipeline source, Dockerfile, Compose files,
reviewed-repair validation, and the published GHCR image.

Out of scope: third-party dependencies (report to those projects
directly), Open-Meteo API behaviour, and the user's local Ollama
or Telegram configuration.
