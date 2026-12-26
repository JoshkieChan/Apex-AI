# Changelog

## 1.0.0rc3

Authority-visibility release candidate. A stranger-tester pass on `1.0.0rc2`
found the API scenarios sound but the web UI contradicting the headline
claim: the interaction chat showed no grant decisions, so restricted
principals still got mock replies. This pass adds a **See authority decide**
panel to the web UI that runs the four tester scenarios as real tasks with
the loaded principal token — allowed+verified, default deny (zero
executions), approval required with self-approval refused and completion by
`dev-approver`, and delegation refusal — with plain-language result cards
instead of raw JSON. Switching principal tokens now starts a fresh
conversation. The chat surface is labeled interaction-only. Demo output
points to the `APEX_DEV_TOKEN_BOOTSTRAP=` line in `.env` without printing
the value; docs state prerequisites (Python 3.12, uv, Node.js for the UI in
a second terminal) and how to read scenario JSON.

Honest scope is unchanged from `1.0.0rc2`: deterministic mock provider by
default, live providers unverified, dev auth loopback-only and not a public
mint, schema revision `0009_controls`, not production or general
availability. The operator checklist stays open.

## 1.0.0rc2

Tester-activation release candidate. This pass makes the candidate seeable and
doable on first run: a one-command local demo (`scripts/apex_demo.py`) that
prepares a loopback SQLite demo, starts the API, and mints/prints a `dev-user`
token; token-first quickstart and tester-guide docs (including the 1-hour token
expiry and the explicit paste-into-Bearer-token step); a web UI **Get local dev
token** helper with a principal picker, token guidance, and auth-error guidance
(existing loopback/bootstrap/issuance guards unchanged; bootstrap is not
stored); and a CORS fix so the web UI can call the API from explicitly
configured origins, including the `X-Apex-Dev-Bootstrap` header.

Honest scope is unchanged from `1.0.0rc1`: the default provider is the
deterministic mock, live OpenAI/Anthropic/Vault/OIDC calls are unverified, dev
auth is loopback-only and not a public mint, schema revision stays
`0009_controls`, and this is not a production deployment or general
availability. The operator checklist stays open.

## 1.0.0rc1

Release candidate for Apex AI v1.0. This is not a published GitHub release. ADR 0013 accepts M5.2 for integration into `main`. That acceptance does not publish `1.0.0` and does not deploy the service.

The candidate includes the runtime, identity, approvals, memory, coordination, worker recovery, multimodal interaction within the implemented formats, and governed connections from the preceding milestones. Schema revision `0009_controls` adds an operator execution hold. A disposable PostgreSQL dump and restore is part of the deployment check.

Live OpenAI, Anthropic, Vault, OIDC, and third-party accounts are not part of the tested path. A2A is not implemented. The supported deployment is one API process and one worker.

Release hardening on this same version restores reference-device availability from the current session rows, deletes request media after an unkeyed pre-dispatch failure, keeps media when a retry or an uncertain send still needs it, and lets an abandoned interaction reservation be reclaimed after `APEX_LEASE_SECONDS`. Schema revision stays `0009_controls`. The operator checklist stays open.
