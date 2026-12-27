# Contributing

Apex AI is a release-candidate project. The current candidate is
`v1.0.0rc6` (until that tag is published, the same tree is the
`release/rc6-hardening` branch); see `docs/status.md` for what is
implemented, what is a limitation, and what is not claimed.

## Setup

Follow the README quickstart (Python 3.12+, `uv`, Node.js 22 for the web
UI). The demo path is local-only and uses seeded development principals
and a mock model provider by default.

## Before opening a pull request

Run the same gates CI runs:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
cd web && npm test && npm run typecheck && npm run build
```

Rules that are not negotiable (see `AGENTS.md`):

- Default deny. Re-check authority at execution time, not only at planning.
- Approvals bind capability, operation hash, payload, and bindings. A
  requester cannot approve their own operation.
- Schema changes go through Alembic migrations only.
- Never log or return secrets, exception text, SQL, or credentials.
- Do not weaken or delete a failing test to get green; fix the defect or
  record the reviewed limitation in `docs/status.md`.
- Docs describe code that exists. Every claim needs evidence from running
  behavior; list friction above any verdict.

## Reporting bugs and vulnerabilities

Use the tester bug-report issue template for functional problems. For a
suspected vulnerability, follow `SECURITY.md` and report privately; do
not open a public issue with exploit details.
