# Changelog

## 1.0.0rc6

Published as a GitHub prerelease 2026-12-26: https://github.com/JoshkieChan/Apex-AI/releases/tag/v1.0.0rc6

Audit-hardening candidate (schema `0010_rc6_hardening`). Interaction
attempt/lease fencing; secret-reference allowlist (breaking:
`env:MCP_TOKEN`/`vault:mcp` style references are rejected — use
`env:APEX_MCP_*`, `file:MCP_*`, `vault:apex/mcp/*`); non-global egress
blocking; streaming caps/deadlines; pre-dispatch recheck with approval
unburned on pre-dispatch failure; owner-scoped MCP admin with 409
mismatch, omitted-tool disable, sibling revoke; pairing-code
expiry/consumption; scoped approver reads; config bounds; terminal
memory forget/purge; remote MCP verification inconclusive without
readback; tester-UI canonical principal/guards/health; governance
files and fixed issue template. Not a production or GA release.

## 1.0.0rc5

Tester-activation polish candidate. One canonical first step everywhere
(demo, open the UI, enter the bootstrap value from `.env` once, run the
authority checks; pasted tokens are advanced only). The UI principal list
now includes `dev-registrar`, mint failures explain how to check the
bootstrap value, and a guided MCP fixture check registers the in-process
`records_lookup` tool as `dev-registrar` and runs it as `dev-user` under
authority with verification — fixture, not a live MCP server. A Windows/macOS CI matrix is prepared locally but not yet
pushed: the GitHub App lacks workflows permission, so platform coverage
remains Linux-tested in this candidate. Provider configuration steps for a tester's own OpenAI/Anthropic
key are documented; live provider calls remain unverified.

## 1.0.0rc4

Audit-fix release candidate. A role sweep (stranger tester, security,
docs/claims, UI/UX, API, release) over `1.0.0rc3` produced fixes rather than
new features. Development token issuance is hardened: the bootstrap value
must be a generated value of at least 24 characters — empty, short, and
placeholder values are rejected — and tokens are minted only for the seeded
development principals. The development PostgreSQL Compose file publishes
PostgreSQL on loopback only. Documentation now starts from a `git clone`,
states honest cold-start timing (about 5 minutes post-to-aha, not 2),
prerequisites (Python 3.12, uv, Node.js/npm, a second terminal, a free port
8000), the Windows path (Git Bash/WSL or the web UI; Linux-tested, Windows
reports welcome), `npm ci` for the web UI, and that the bootstrap value must
be held in memory only for the tab session (never written to storage,
clearable with Forget bootstrap), with re-entry from `.env` for the
approver and denial checks when it is not held. Claims are narrowed to what the code does: approval is a
different-principal mechanism, not a four-eyes guarantee; an approval binds
the exact payload, bindings, and operation hash of one planned step; a
grant's `resource_scope` filters delegated calls and approver eligibility,
not the holder's direct calls; Vault is a limited read-only KV v2 lookup
tested with a mock transport. The seeded-grants table in the development
guide now lists every seeded grant. Stale current-facing references to
earlier candidates (including the milestones page's "no Git tag, no GitHub
release" line) are corrected; historical sections keep their original
versions.

Honest scope is unchanged from `1.0.0rc3`: deterministic mock provider by
default, live providers unverified, dev auth loopback-only and not a public
mint, schema revision `0009_controls`, not production or general
availability. The operator checklist stays open.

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
