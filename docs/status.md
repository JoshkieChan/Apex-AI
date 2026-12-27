# Implementation status

This file describes the code in the repository. It is not a roadmap disguised as a feature list.

## Current tree

The sections below are point-in-time verification records. Each one keeps the schema revision, pull-request state, and milestone scope that were true for the commit it names. A sentence there that M6 had not started, or that the schema was `0006_reliability`, describes that record.

The current tree includes M1 through the M8 release candidate. The version is `1.0.0rc6`. The schema revision is `0010_rc6_hardening`. ADR 0013 accepts M5.2 for integration into `main`. M6, M7, and M8 are in this tree. That acceptance is not production readiness. The operator checklist in `docs/release/v1.0.md` remains open. Milestone scope is summarized in `docs/milestones.md`.

RC6 audit-hardening pass (`1.0.0rc6`, schema `0010_rc6_hardening`):
interaction attempt/lease fencing with immutable `created_at` and
cleanup-failure stored results; secret-reference allowlist
(`env:APEX_MCP_*`, `file:MCP_*`, `vault:apex/mcp/*` — older references
are rejected); non-global egress blocking including CGNAT and
IPv4-mapped forms; streaming size caps and total deadlines for
JWKS/MCP/Vault; pre-dispatch recheck of hold/authority/delegation/
approval/tool registration with approval unburned on pre-dispatch
failure; owner-scoped MCP admin, 409 on server mismatch, omitted-tool
disable, sibling revoke; pairing-code expiry/consumption; scoped
approver reads; config bounds; memory forget/purge of terminal rows;
remote MCP verification inconclusive without readback; attempt
increment inside the task claim; tester-UI canonical principal,
approval detail, wrong-principal guards, health indicator; governance
files (CODEOWNERS, Dependabot, PR template, CONTRIBUTING) and a fixed
issue template. Workflows were not edited (permission); recommended
hardening is in `docs/enterprise-roadmap.md`. Remaining documented
limits: M3 provisioning is external, M5 hold stops new dispatch only,
M6 fixture state is per-process, M8 OIDC has no live IdP proof.

Historical: audit-fix pass (`1.0.0rc4`, carried into rc5): bootstrap values must be
generated, at least 24 characters, with placeholders rejected; development
tokens mint only for the seeded principals; the development PostgreSQL
Compose file publishes on loopback only; and the current-facing docs and
tester draft were corrected for clone-first setup, honest cold timing
(about 5 minutes), prerequisites, the Windows path, `npm ci`, bootstrap
bootstrap held in memory only with re-entry for the approver/denial checks
when it is not held, a complete seeded-grants table, and
narrowed claims (different-principal approval rather than four-eyes,
approval payload binding, scoped direct grants, limited Vault). No schema
revision changed; the operator checklist stays open. The rc3/rc2/rc1 passes
below are historical records of those candidates.

Authority-visibility pass (`1.0.0rc3`): the web UI gained a
**See authority decide** panel that runs the tester-guide scenarios as real
tasks with the loaded principal token and shows plain-language result cards
(allowed+verified, denied with zero executions, approval required with
self-approval refused and dev-approver completion, delegation refusal).
Switching principal tokens starts a fresh conversation instead of erroring.
The chat surface is now labeled as interaction-only; it does not by itself
show grant decisions. Demo output points to the `APEX_DEV_TOKEN_BOOTSTRAP=`
line in `.env` without printing the value, and docs state prerequisites
(Python 3.12, uv, Node.js for the UI in a second terminal). No schema,
authority, or provider behavior changed; dev auth remains loopback-only.

Tester-activation pass (`1.0.0rc2`): the quickstart now leads with a one-command local demo (`scripts/apex_demo.py`) that prepares a loopback SQLite demo, starts the API, and mints/prints a `dev-user` token; the manual quickstart mints the token immediately after API start, documents the 1-hour expiry and the CORS origins the web UI needs, and gives the explicit paste-into-Bearer-token step. The web UI gained a bootstrap-based **Get local dev token** helper (existing loopback/bootstrap/issuance guards unchanged; bootstrap not stored), token guidance, auth-error guidance, and provider/model display. CORS now allows the `X-Apex-Dev-Bootstrap` header from explicitly configured origins. No schema, authority, or provider behavior changed; dev auth remains loopback-only and is not a public mint.

Tester-readiness pass on this candidate: the media cleanup-failure test now simulates the unlink failure directly instead of holding the file open, which only blocks deletion on Windows and let the test fail on POSIX CI; the development guide gained a verified SQLite quickstart, cross-platform commands, and the development key-generation step; and the tree gained an Apache-2.0 `LICENSE`, a tester guide, a security policy, and a tester issue template. No behavior, schema, or version changed. Live provider, Vault, OIDC, and PostgreSQL/Docker paths remain unverified in this pass.

## Release hardening

This pass fixes three defects in the integrated tree. It does not add a milestone, a schema revision, or a dependency. Version remains `1.0.0rc1`. Schema remains `0009_controls`.

Local gates from this worktree, before the commit:

- `uv run ruff check .` — all checks passed
- `uv run ruff format --check .` — 215 files already formatted
- `uv run python -m mypy` — no issues in 118 source files
- `uv run pytest` — exit 0. 243 tests collected. The progress line shows 12 skips, which are the PostgreSQL tests (`APEX_POSTGRES_TEST_URL` was not set) and the Linux SIGTERM test. The rest passed. PostgreSQL was not used, so the development database `apex` was not migrated or downgraded.
- `web/`: `npm test` — vitest 6 passed. `npm run typecheck` — passed. `npm run build` — passed.
- `docker compose config -q` for `infrastructure/docker/compose.yaml` and `infrastructure/docker/compose.deploy.yml` — both exited 0. `APEX_POSTGRES_PASSWORD` was set only in that process and was not written to a file. `docker info` could not reach the Docker daemon, so this was config parsing, not a running stack. The disposable deployment probe and backup restore were not run.

### Stale in-memory device state

Root cause: `bind_execution_ceiling` restored a reference device only when the process had no in-memory row. After any row existed, later database changes to pairing, health, disconnect, revocation, or availability were ignored. The database is the authority.

Reproduced: a paired device was forced unavailable in process memory while the session rows stayed paired, healthy, and active. The next configure task failed. The reverse, an in-memory available device whose session row was unhealthy or whose connection was revoked or degraded, could still disagree with the stored restriction.

Change: every execution bind restores pairing and availability from the current session's device and connection rows. It does not expire those objects first, so an uncommitted change already on the session is what the bind sees. Availability is paired, health `ok`, and connection `active`. `mark_device_paired` is unchanged.

Tests: `test_execution_ceiling_follows_persisted_device_state`. `test_restart_hydration_keeps_a_disconnected_device_unavailable` and `test_ceiling_bind_does_not_mark_an_unsent_execution` still pass. `possibly_sent` is still committed immediately before `run_bounded`.

Limitation: process memory is still what the adapter reads. A bind that cannot see a commit from another session cannot invent that commit. Pairing is still not a grant.

### Request media after a failed turn

Root cause: a `DomainError` before `dispatched` abandoned the turn and left request files until TTL. The success path deleted them. A failure after handoff deleted them too, including when the outcome was uncertain.

Reproduced: context assembly failed for an image with no idempotency key and `deleted_at` stayed unset. A provider failure after send set `deleted_at` on that request's file. Another principal's file was not the subject of either path.

Change: a pre-dispatch failure with no idempotency key deletes that turn's loaded files after the failure row is committed. A key keeps the files so the same payload can be retried. `dispatched` and an unconfirmed send keep the files. A confirmed provider failure still deletes them. Cleanup uses the storage keys loaded for that principal. If unlink fails, the failure row stays, the API returns `media_cleanup_failed`, and the log records the interaction id and a count. The response does not include the exception text or the file bytes.

Tests: `test_pre_dispatch_failure_deletes_unkeyed_request_media`, `test_pre_dispatch_cleanup_failure_stays_observable`, `test_uncertain_dispatch_keeps_request_media`, `test_audio_memory_failure_stays_retryable_without_transcription`, `test_unsent_provider_failure_keeps_media_for_the_same_key`.

Limitation: a keyed pre-dispatch failure keeps its files until the retry ends or the TTL. Deleting them would make the same payload fail `not_found`, which the audio retry test forbids. Sweep can remove an orphan whose metadata is already deleted if unlink failed and the file is older than five minutes. This process still cannot erase a provider copy, a backup, or WAL.

### Stuck reserved interaction

Root cause: `_reserve` commits `error_code` `reserved` before media load and context assembly. `_replay` treated every `reserved` row as in progress, so a crash before `_abandon` or `dispatched` made the same key return `in_progress` with no age limit.

Reproduced: a completed row was set back to `reserved` with `created_at` older than `APEX_LEASE_SECONDS`. The same key returned 409 `in_progress` and did not call the provider. A `dispatched` row did the same class of refusal as `outcome_uncertain`.

Change: a `reserved` row younger than `APEX_LEASE_SECONDS` stays in progress. An older one can be reclaimed by the same principal and payload. The reclaim is a compare-and-swap on `error_code` and `created_at`. The winner moves `created_at` to the new attempt. `dispatched` and `in_progress` are not reclaimed. No column was added.

Tests: `test_abandoned_reservation_can_be_retried`, `test_fresh_reservation_is_not_stolen`, `test_dispatched_reservation_is_not_replayed`, `test_expired_reservations_have_one_winner`, `test_in_progress_reservation_is_not_retried`, `test_concurrent_reservation_calls_the_provider_once`.

Limitation: `created_at` is the current attempt epoch after a reclaim, not a separate lease column. A live pre-dispatch attempt that runs longer than `APEX_LEASE_SECONDS` can be reclaimed. The provider call itself is already `dispatched` and is not reclaimed. This is not exactly-once delivery.

### Audit

No additional critical or high-severity defect was changed in this pass. Identity remains a validated RS256 bearer token. Grants default to deny. Delegation uses the narrower of the delegation scope and the delegator's current grant, and execution checks it again. The requester cannot approve their own operation. The execution hold blocks a new attempt. Redaction still strips log fields outside the allowlist. `fetch_bounded` pins the address that already passed the network check and does not follow redirects. A model, planner, or agent role does not grant authority. Task recovery does not replay `possibly_sent` or an uncertain goal subtask. A remote server with no independent read stays inconclusive. Memory purge does not erase backups or WAL. The mock provider, in-process MCP fixture, reference inventory, and reference device are implemented. Live browser recording, duplex voice, video, A2A, and live OpenAI, Anthropic, Vault, and OIDC calls are not.

The operator checklist in `docs/release/v1.0.md` is classified and remains open for external configuration, live drills, and deployment/GA approval. The `v1.0.0rc6` tag and GitHub prerelease were published 2026-12-26; no deployment occurred.

## Implemented

- FastAPI process with liveness (`/health`, `/v1/health`) and readiness (`/ready`).
- RS256 bearer authentication with issuer, audience, expiry, not-before, and algorithm restriction.
- Optional JWKS verification for a configured HTTPS URL, with cache, one bounded refresh for an unknown `kid`, and no PEM fallback when JWKS is configured.
- Internal principal mapping from issuer and subject. Callers cannot select a principal by header, query, or body.
- Development token signing that production startup refuses, including a private key, a partial auth configuration, development issuance, or a local-fixture network exception.
- `POST /v1/dev/tokens` only when issuance is explicitly enabled, the peer is loopback (or the test client), and `X-Apex-Dev-Bootstrap` matches the configured value. Forwarding headers are ignored.
- Default-deny grants with expiry and revocation. High-risk `allow` is evaluated as `require_approval`.
- One-hop delegation that cannot widen a grant or carry control-plane permissions.
- Execution-time comparison of a delegated payload's resource fields with the narrower of the delegation scope and the delegator's current grant scope. Direct calls do not gain that check. An empty intersection is a denial. That effective scope is part of the operation hash.
- Approval binding to a canonical SHA-256 operation hash, including capability version, schema hash, and that effective resource scope.
- Separation of duties, approval expiry, replay rejection, and schema-change rejection.
- Lease compare-and-swap so a live lease is not taken by another worker. Horizontal scaling is unsupported: a worker that continues after lease expiry is not fenced. The supported deployment runs one worker.
- Uncertain outcome for a non-idempotent call whose result is lost after a possible write. The persisted execution, not the exception code, decides the goal. A local `timed_out` exception, and a remote failure after the tool request was sent, do not mark that goal failed. A connection failure before the request is sent stays a definitive failure. The worker does not retry an uncertain write, and replan does not repeat it.
- Authorized reconciliation of that outcome from fixture state (`possibly_sent`, `confirmed_success`, `confirmed_failure`, `inconclusive`, `not_sent`). A confirmed read sets `executions.status` to `succeeded` or `failed` in the same transaction as the task transition and does not call the adapter again. An owning goal subtask leaves `uncertain`, and the goal follows the coordinator finish rule, including `verification_missing` when the current revision has no passed verification. An inconclusive read changes neither the execution status nor the goal. A remote server with no independent read stays inconclusive. This is not exactly-once delivery.
- In-process MCP fixture (`records_lookup`, `records_update`) discovered through the MCP SDK and executed only after explicit registration.
- Remote Streamable HTTP MCP registration with endpoint checks, secret references, and execution through the same engine. A schema change marks the tool unavailable until it is registered again.
- Independent verification of fixture reads and writes against the in-memory store.
- Deterministic intent for the original utterances plus the two fixture utterances.
- Mock provider plus optional OpenAI and Anthropic adapters behind one interface.
- Alembic revisions `0001_initial` through `0009_controls`.
- One-shot migration command `python -m apex.persistence.migrate`. API processes do not migrate on startup.
- Production `/ready` requires the Alembic revision `0009_controls`, an active authenticator, and a usable secret provider when an external provider is required.
- An operator with `operations.suspend` can hold new capability execution. Completed and uncertain rows stay as they are. The hold is not a grant and cannot be delegated.
- Governed connections for the in-process MCP fixture, a reference inventory API, and a reference device. Discovery does not activate an operation. Execution still goes through `ExecutionEngine`. A2A is not implemented.
- One interaction runtime for text, images, and uploaded or recorded audio. `POST /v1/interactions` normalizes those inputs, calls the configured model, and returns text plus an optional transcript and generated audio. Conversations are not governed memory. Raw media bytes stay in temporary files, not PostgreSQL. Image understanding, transcription, and speech are off unless the configured model is explicitly enabled. The mock provider is the deterministic fixture. Live OpenAI and Anthropic perception was not called.
- Task events, executions, verifications, and one trusted task-scoped context record after a passed verification.
- Governed memory with personal, project, task, and system scope. Versions, provenance, reliability, logical deletion, physical purge of expired deletions, deterministic retrieval, and a context budget. Model proposals stay inferred candidates. Memory does not grant authority. Purge tombstones do not store content. Derived context redaction, operational audit retention, and backup retention are separate and are documented in `docs/security/data-lifecycle.md`.
- Development token issuance rejects proxy headers even from a loopback peer, including `Via`, `X-Original-URL`, `CF-Connecting-IP`, and `X-Forwarded-Server`.
- Remote MCP connections use the pinned transport and an httpx client with `max_redirects` 0. That controls requests made with the client Apex passes to the SDK. It is not an operating-system guarantee about other sockets.
- Secret providers are `env`, `file`, and `vault` KV v2. Production that requires an external provider refuses `env` and does not fall back to it. The Vault client is tested with a mock transport.
- Coordinated goals for a fixed set of objectives. Logical agents are Coordinator, Planner, Researcher, Executor, and Verifier. A role is not a grant. Capability work uses `ExecutionEngine`. An executor export creates one pending approval bound to the capability id, operation hash, payload, and bindings, and leaves the subtask execution empty. Running that goal again does not create another approval or an execution. The requester receives `separation_of_duties` from `POST /v1/approvals/{id}/decision`. A different principal who can approve may accept it. A changed payload does not keep the approval. Rejection fails the goal and does not call the export adapter. Acceptance moves the goal from `awaiting_approval` to `running` and the approved subtask back to `pending` in the same transaction as the decision, then the coordinator runs the export through `ExecutionEngine` with that approval. A verifier subtask depends on the export. The goal becomes `completed` only when that current revision has a passed `goal_verifications` row. The parent task then reports outcome kind `executed`, which the approval decision route can return. `ready_after_approval_ids` does not return a task that belongs to a goal, so the worker does not resume it through the task orchestrator. `claim_goal` still accepts only `planned` and `running`. The worker claims a PostgreSQL lease on the goal and resumes `planned` and `running` goals without `POST /v1/goals/{id}/run`. Completed executions are not repeated. Uncertain work is not retried. A goal is `completed` only when the current plan revision has a passed verification. There is no A2A protocol. The supported deployment runs that worker beside the API. `APEX_DEFER_GOAL_EXECUTION` leaves a new goal for the worker instead of finishing it inside the request.
- OpenID Connect discovery for one configured HTTPS issuer, or a pinned JWKS URL. The token cannot choose the issuer or the JWKS URL.

## Partial

- Natural language coverage is a strict parser, not a general interpreter.
- Model calls are advisory only. There is no model-routing policy beyond the configured provider.
- Recovery is a worker polling PostgreSQL leases. Separate operating-system processes can compete for one goal, and a replacement resumes after the lease expires. It is not a durable queue and it is not exactly-once delivery of an external side effect.
- OpenAI and Anthropic adapters are implemented and tested with mocked HTTP. Live calls are unverified.
- OIDC discovery and JWKS fetches are implemented. Tests inject the documents. A live identity provider was not called.
- The Vault KV v2 client is implemented and tested with a mock HTTP transport. A production Vault server is not provisioned here.
- Reconciliation of fixture updates reads the in-process store. A remote server without that independent read stays inconclusive and returns a manual reconciliation path.
- The supported deployment is one API process and one worker. That topology is the v1.0 release candidate. It is not a measured production SLA. Live Vault, live OIDC, and erasure of backups or WAL are not included.

## M6 multimodal interaction

M6 is implemented on branch `m6-multimodal`, stacked on the M5 head. It is a separate pull request into `master` and is not merged. The M5 closure section below records the repository before this work, including the sentence that M6 had not started.

Text, PNG, JPEG, WebP, WAV, and MPEG-1 Layer III enter one interaction service. The mock provider transcribes, answers, and can return a short WAV. OpenAI and Anthropic perform those modalities only when the matching setting is enabled. Tests use the mock provider and `httpx.MockTransport`. Live OpenAI, Anthropic, Vault, and OIDC were not called. Browser recording is converted to mono WAV in `web/` before upload. WebM is not accepted by the API. Real-time duplex voice is not implemented. JPEG and WebP checks are container and dimension checks. PNG inflation is bounded by the declared dimensions.

Schema revision is `0007_interaction`. Request-scoped media files are deleted when the turn finishes. Conversation retention is off unless `APEX_MEDIA_CONVERSATION_RETENTION` and `retain_media` are both set, and those files still expire. Model text is not written to governed memory. A disabled modality does not switch providers.

Local verification ran in `python:3.12-slim` against a local copy of this tree. PostgreSQL 16 for pytest was Compose service `docker-postgres-1`. The run upgraded that database to `0007_interaction`.

- `ruff check .` — all checks passed
- `ruff format --check .` — 179 files already formatted
- `mypy` — no issues in 104 source files
- `pytest` with `APEX_POSTGRES_TEST_URL` set — 173 passed, 1 skipped, 0 failed

The skipped test is `test_rendered_deploy_compose_requires_a_password_and_binds_loopback`, because that image has no Docker CLI. `python -m tests.integration.deployment_probe` then ran with Docker Compose 2.26.1 and the host daemon. It printed `deployment-ok` and exited 0. The probe used project `apex-m52` and volume `apex_m52_disposable`. It included the schema round trip to `0007_interaction`, a goal completed without `/run`, API and worker restarts, approval preservation, database outage, the production image, and a graceful worker stop. After cleanup, `docker-postgres-1` was still running, volume `docker_apex_pg_data` was still present, and its `alembic_version` was `0007_interaction`.

The web client tests, type check, and production build passed: vitest 3 passed, `tsc --noEmit` passed, and Vite built the bundle. Browser recording was not executed. Live OpenAI, Anthropic, Vault, and OIDC were not called.

The implementation commit is `c0bcefdde6e61c799a32bf96a41975aefef6c4f9` on `m6-multimodal`. That commit was pushed to `origin/m6-multimodal`. GitHub Actions run `42731104222` (push) and run `42731180351` (pull request) both completed with success for that commit. Quality, deployment, and frontend succeeded in each run. Those runs are https://github.com/JoshkieChan/Apex-AI/actions/runs/42731104222 and https://github.com/JoshkieChan/Apex-AI/actions/runs/42731180351.

Pull request https://github.com/JoshkieChan/Apex-AI/pull/2 is open from `m6-multimodal` into `master` and has not been merged. Pull request https://github.com/JoshkieChan/Apex-AI/pull/1 remains open from `master` into `main` and has not been merged.

A later pass keeps a pre-dispatch failure from sticking in `reserved`. The provider call is marked `dispatched` only when it is handed off. A context-assembly failure can be retried with the same key. A provider error that may already have been sent stays `outcome_uncertain` and is not sent again. One key and one payload produce one provider call. A different payload is `idempotency_conflict`. Completed turns include the user text and the assistant text, in that order, and another principal cannot read the conversation. The web client keeps the conversation id and reads it back. Conversation text is not governed memory. Local pytest on disposable database `apex_m6_suite` exited 0 with the rendered Compose test skipped in the image that has no Docker CLI. mypy reported no issues in 105 source files. The deployment probe printed `deployment-ok` with a password containing reserved URL characters. A received invalid model response is a confirmed failure and is not sent again. A connect or pool timeout before the request leaves is not sent, so the same key can retry and its request media stays in place. The web client sends one idempotency key and ignores a second submit while that turn is in flight. Vitest passed 6 tests, `tsc --noEmit` passed, and the Vite production build passed. Browser recording was not executed. Live OpenAI and Anthropic were not called. The development database remained `0009_controls`.

An audio turn assembles memory before transcription. A context failure there stays retryable and does not call the provider. Transcription and speech use the same transport rule as chat: a connection failure or pool timeout is not sent, and a timeout after the request leaves stays unconfirmed. A conversation lists completed turns only. A confirmed provider failure stays bound to its idempotency key and is not shown as another user turn.

## M7 connectors

M7 records external systems as connections. The MCP fixture, the reference inventory, and the reference device are the working paths. A registrar accepts each operation. The caller still needs a grant, and a high-risk note still needs a different principal's approval. Connection scopes, project, expiry, and revocation are checked before the fixture changes. A payload project key cannot supply a missing task project, and a different payload project is `project_mismatch`. Schema drift disables the capability. The reference note is non-idempotent: a lost response after the write stays uncertain. The multi-system goal reads the inventory item and then sets the reference device label. Verification reads those stores. A2A is documented in `docs/decisions/0016-a2a-boundary.md` and is not implemented. OAuth is not implemented. No live third-party account was called.

Schema revision is `0008_connectors`. Accepted connector operations are stored in PostgreSQL. The API and the worker install those operations from the database, and the worker does so again on each poll. Risk and permission come from the Apex catalog, not from the client. A server key is not reused across owners. Health evidence cannot reactivate a disconnected, disabled, or revoked connection. The device owner can rotate a lost pairing code; only the hash is stored. The deployment probe registers the reference inventory and device through the API, restarts the worker, and the worker executes and verifies the coordinated goal. A second worker restart still executes it. Revoking the connections prevents a deferred goal from completing. The probe printed `connector-worker` and `deployment-ok`. The development database remained `0009_controls`.

Local verification ran in `python:3.12-slim` against a local copy of this tree. PostgreSQL 16 for pytest was Compose service `docker-postgres-1`. The run upgraded that database to `0008_connectors`.

- `ruff check .` — all checks passed
- `ruff format --check .` — 192 files already formatted
- `mypy` — no issues in 112 source files
- `pytest` with `APEX_POSTGRES_TEST_URL` set — 181 passed, 1 skipped, 0 failed

The skipped test is `test_rendered_deploy_compose_requires_a_password_and_binds_loopback`, because that image has no Docker CLI. `python -m tests.integration.deployment_probe` then ran with Docker Compose 2.26.1 and the host daemon. It printed `deployment-ok` and exited 0. The probe used project `apex-m52` and volumes `apex_m52_disposable` and `apex_m52_keys`. It included the schema round trip to `0008_connectors`, a goal completed without `/run`, API and worker restarts, approval preservation, database outage, the production image, and a graceful worker stop. After cleanup, `docker-postgres-1` was still running, volume `docker_apex_pg_data` was still present, and its `alembic_version` was `0008_connectors`.

No connector management interface was added, so the web client was not rebuilt for this change.

The implementation commit is `c96afec0fb8371efcff2e9a943e47c01e1b1865f` on `m7-connectors`. That commit was pushed to `origin/m7-connectors`. GitHub Actions run `42735312091` (push) and run `42735376937` (pull request) both completed with success for that commit. Quality, deployment, and frontend succeeded in each run. Those runs are https://github.com/JoshkieChan/Apex-AI/actions/runs/42735312091 and https://github.com/JoshkieChan/Apex-AI/actions/runs/42735376937.

Pull request https://github.com/JoshkieChan/Apex-AI/pull/3 is open from `m7-connectors` into `m6-multimodal` and has not been merged. Pull request https://github.com/JoshkieChan/Apex-AI/pull/2 remains open from `m6-multimodal` into `master` and has not been merged. Pull request https://github.com/JoshkieChan/Apex-AI/pull/1 remains open from `master` into `main` and has not been merged.

## M8 release candidate

M8 prepares Apex AI `1.0.0rc1` on branch `m8-release`, stacked on the M7 head. It is a separate pull request into `m7-connectors` and is not merged. It does not publish a GitHub release and it does not deploy to production. The release decision stays with the operator.

Schema revision `0009_controls` adds `runtime_controls`. A missing row means new execution is open. An operator with `operations.suspend` sets the hold through `POST /v1/operations/execution`. That permission is not delegable and cannot be registered as an MCP tool. `ExecutionEngine` recognizes a completed, uncertain, or still-running attempt before it locks the hold row. The hold update uses that same lock. Once the hold commit returns, a new attempt is refused before an approval is consumed or an execution row is inserted. The locked read refreshes a gate object the session already loaded, including after that object was read in the same transaction and on the next subtask after a goal commit. The task fails with `execution_suspended`. Lifting the hold does not resume that task. `/health` reports `execution_suspended`. Production `/ready` requires Alembic `0009_controls`. Responses send `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store`.

Operator backup steps are in `docs/operations/backup.md`. Failure procedures are in `docs/operations/runbooks.md`. The evaluation method is in `docs/engineering/evaluation.md`. The capability matrix is in `docs/release/v1.0.md`. Decision `0017` records the hold. The supported deployment remains one API process and one worker. There is no measured production SLA, no application rate limit, and no claim of exactly-once external delivery. The API and the worker load accepted connector registrations from PostgreSQL. A disposable dump does not erase WAL, provider logs, or media files on an API host. Automated tests do not complete operator-owned production backup, production identity, the production secret provider, proxy or rate-limit configuration, live provider validation, production deployment approval, or publication of a GitHub release. The version remains `1.0.0rc1`.

Local verification ran in `python:3.12-slim` against a local copy of this tree. PostgreSQL 16 for pytest was Compose service `docker-postgres-1`. That run left the database at `0009_controls`.

- `ruff check .` — all checks passed
- `ruff format --check .` — 204 files already formatted
- `mypy` — no issues in 115 source files
- `pytest` with `APEX_POSTGRES_TEST_URL` set — 184 passed, 1 skipped, 0 failed

The skipped test is `test_rendered_deploy_compose_requires_a_password_and_binds_loopback`, because that image has no Docker CLI. `python -m tests.integration.deployment_probe` then ran with Docker Compose 2.26.1-4 and the host daemon. It printed `deployment-ok` and exited 0. The probe used project `apex-m52` and volumes `apex_m52_disposable` and `apex_m52_keys`. It included the schema round trip to `0009_controls`, a goal completed without `/run`, API and worker restarts, approval preservation, database outage, the production image, and a graceful worker stop. `python -m tests.integration.backup_restore` printed `backup-restore-ok` and exited 0. It used container `apex-m8-backup`, host port `127.0.0.1:55434`, and volume `apex_m8_backup`. A fresh database was upgraded to `0009_controls`, dumped in custom format, dropped, and restored. The restored control row and Alembic revision matched the dump. Cleanup removed only that container and volume. After both probes, `docker-postgres-1` was still running, volume `docker_apex_pg_data` was still present, and its `alembic_version` was `0009_controls`.

No frontend files changed, so the web client was not rebuilt for this change. Live OpenAI, Anthropic, Vault, OIDC, and third-party accounts were not called.

The release-candidate commit is `d6e83f3ed2c04a13fc8083d4c514fbfd61697ac9`. The backup probe then waits until PostgreSQL accepts a query, because `pg_isready` returned while the server was still restarting. That fix is `34675b680bb696b51afc946df94b00ab353e571a`. The local probe printed `backup-restore-ok` again after the fix. GitHub Actions run `42738674440` (push) and run `42738680081` (pull request) both completed with success for `34675b6`. Quality, deployment, and frontend succeeded in each run, and both deployment jobs passed backup restore. Those runs are https://github.com/JoshkieChan/Apex-AI/actions/runs/42738674440 and https://github.com/JoshkieChan/Apex-AI/actions/runs/42738680081.

Pull request https://github.com/JoshkieChan/Apex-AI/pull/4 is open from `m8-release` into `m7-connectors` and has not been merged. Pull requests https://github.com/JoshkieChan/Apex-AI/pull/3, https://github.com/JoshkieChan/Apex-AI/pull/2, and https://github.com/JoshkieChan/Apex-AI/pull/1 remain open and have not been merged. No GitHub release was published.

## Deferred

- A paid or hosted MCP server, stdio MCP, and any A2A implementation. External agent interoperability stays deferred.
- Model-proposed goal graphs. Decomposition is a deterministic parser for the coordinated utterances only.
- Exactly-once delivery to external systems
- Embeddings and vector search
- Real-time duplex voice, video understanding, mobile clients, and desktop clients
- Distributed workers, Kubernetes, and external side effects beyond the in-memory fixture
- Billing, admin dashboards, and autonomous self-improvement
- Rewriting or expiring immutable database backups

## Verification recorded for the M5.2 closure pass

The closure commit is `a82fbbd99a73fe14ac5a5bebac1045645f98a3b6` on branch `master`. It keeps `0a0b5d9b7350fa4856854448ea1659835e04ade1` in its history. GitHub Actions run `42692150292` completed with success for that commit. Both the quality job and the deployment job succeeded. That run is https://github.com/JoshkieChan/Apex-AI/actions/runs/42692150292.

The quality log reports `ruff check` passed, `ruff format --check` found 166 files already formatted, mypy found no issues in 98 source files, and pytest reported 158 passed. The deployment log printed `deployment-ok`. GitHub Actions has the Docker CLI, so the rendered Compose test ran there. A local run inside `python:3.12-slim` had skipped that one test because that image has no Docker CLI.

Pull request https://github.com/JoshkieChan/Apex-AI/pull/1 is open from `master` into `main` and has not been merged. `origin/main` remains `d832cf111199a61a588b0b09b94478a323da3dec`. That verification did not include the later dispatch-certainty correction. The supported deployment remains one worker. Horizontal scaling is unsupported. Remote side effects are not exactly-once. An ambiguous non-idempotent remote write stays uncertain for manual reconciliation. Python does not cancel an in-flight adapter thread; process exit abandons it, and Docker SIGKILL after 25 seconds is the container backstop. Live Vault and live OIDC were not called.

Local commands before that commit ran in `python:3.12-slim` against a local copy of this tree. PostgreSQL 16 for pytest was the existing Compose service on the host. No Alembic revision was added. Schema remains `0006_reliability`.

- `ruff check .` — all checks passed
- `ruff format --check .` — 166 files already formatted
- `mypy` — no issues in 98 source files
- `pytest` with `APEX_POSTGRES_TEST_URL` set — 157 passed, 1 skipped, 0 failed

The skipped local test is `test_rendered_deploy_compose_requires_a_password_and_binds_loopback`, because that container image has no Docker CLI. The same test passed on the host in the previous remediation run and passed in Actions run `42692150292`.

`python -m tests.integration.deployment_probe` printed `deployment-ok` and exited 0. It used Compose project `apex-m52` and volume `apex_m52_disposable`. It included schema downgrade and upgrade, worker restart without a second execution of a committed step, database outage, the production image, and `docker stop -t 25` of the acceptance worker. That stop exited 0 and logged the shutdown. After cleanup, `docker-postgres-1` was still running, volume `docker_apex_pg_data` was still present, and its `alembic_version` was `0006_reliability`.

A remote non-idempotent `records_update` whose response is dropped after the request is sent stays `uncertain` with `possibly_sent`. A connection failure before that request stays `not_sent`. An idempotent `records_lookup` timeout stays a definitive failure. The process shutdown test sent SIGTERM to a real worker process while an adapter thread was blocked. The process exited 0. The replacement worker did not create a second execution. Python does not cancel that adapter thread. The process exit abandons it. Docker SIGKILL after the 25 second stop grace period remains the container backstop.

Live Vault and live OIDC were not called.

## Final M5 closure

M5, M5.1, and M5.2 are implemented. Pull request https://github.com/JoshkieChan/Apex-AI/pull/1 stays open from `master` into `main` and has not been merged. `origin/main` remains `d832cf111199a61a588b0b09b94478a323da3dec` until that merge. The supported deployment is one worker. Horizontal scaling is unsupported. A non-idempotent remote write whose response is lost, rejected, or reported as a tool error after dispatch stays `uncertain` with `possibly_sent`. Apex does not replay it. It does not claim exactly-once delivery to an arbitrary remote system, and it has no independent readback for a server that is not the in-process fixture. A connection failure before the request stays `not_sent`. An idempotent lookup timeout or response rejection stays a definitive failure. Python does not cancel an in-flight adapter thread; process exit abandons it, and Docker SIGKILL after 25 seconds is the container backstop. Live Vault and live OIDC were not called. M6 is not started. A2A, embeddings, and rewriting backups or WAL stay deferred.

The dispatch correction preserves the original `DomainError` after `tools/call`, including a nested `ExceptionGroup`. The integration fixture applies `records_update` before the response is dropped, oversized, returned as HTML, returned with unusable structured content, or returned with `isError`. `/run`, replan, worker recovery, reopening the goal, and reading the goal do not send a second write.

Local verification of this correction ran in `python:3.12-slim` with `APEX_POSTGRES_TEST_URL` set to the existing Compose PostgreSQL service. No Alembic revision was added. Schema remains `0006_reliability`.

- `ruff check .` — all checks passed
- `ruff format --check .` — 166 files already formatted
- `mypy` — no issues in 98 source files
- `pytest` — 162 passed, 1 skipped, 0 failed

The skipped test is `test_rendered_deploy_compose_requires_a_password_and_binds_loopback`, because that image has no Docker CLI. The same file, run in a container with Docker Compose v2.32.4 and the host Docker daemon, passed both tests. `python -m tests.integration.deployment_probe` printed `deployment-ok` and exited 0. It used Compose project `apex-m52` and volume `apex_m52_disposable`. After cleanup, `docker-postgres-1` was still running, volume `docker_apex_pg_data` was still present, and its `alembic_version` was `0006_reliability`.

The closure commit is `1eda94877f95e51596460e8702e827f7cf979383` on `master`. GitHub Actions run `42724225582` (push) and run `42724231569` (pull request) both completed with success for that commit. Quality and deployment succeeded in each run. Those runs are https://github.com/JoshkieChan/Apex-AI/actions/runs/42724225582 and https://github.com/JoshkieChan/Apex-AI/actions/runs/42724231569.

## Dispatch certainty and database credentials

A connection reset, pool timeout, or session-close failure after `tools/call` has been handed to the network stays `possibly_sent`. The diagnostic code remains `capability_unavailable` or `endpoint_timeout`. The same failure before that handoff stays `not_sent`. An idempotent read is still a definitive failure. `/run`, replan, and worker recovery do not send the write again. This is not exactly-once delivery to an arbitrary remote system.

API, worker, and migration processes build the database URL from `APEX_POSTGRES_HOST`, port, user, database, and password. The password is percent-encoded and is not logged. A host without a password fails closed. A password without a host is not a connection, so a Compose client can export the password for interpolation. An explicit `APEX_DATABASE_URL` is used when the host is absent. A `database_url` passed to the process wins even when it equals that environment value, and a missing discrete password does not reject it. When the host is set and the process did not pass a URL, the encoded host URL replaces the environment URL. The production image still starts without database settings and reports `/ready` 503.

Local verification ran in `python:3.12-slim` against a copy of this tree. Pytest used a disposable database, `apex_m52_suite`, on the existing PostgreSQL 16 server. It did not migrate or downgrade the `apex` database.

- `ruff check .` — all checks passed
- `ruff format --check .` — passed
- `mypy` — no issues in 99 source files
- `pytest` with `APEX_POSTGRES_TEST_URL` pointed at `apex_m52_suite` — exited 0, with `test_rendered_deploy_compose_requires_a_password_and_binds_loopback` skipped because that image has no Docker CLI

`python -m tests.integration.deployment_probe` printed `deployment-ok` and exited 0. The disposable password contained `@ : / % ? # & +`. Fresh migrations, API startup, worker startup, and database connectivity used the encoded password. The production worker received the password as its own environment variable, not inside a URL. The log scan passed. After cleanup, `docker-postgres-1` was still running, volume `docker_apex_pg_data` was still present, and its `alembic_version` remained `0009_controls` from later milestone work on that same server. This branch's schema is still `0006_reliability`. Live Vault, live OIDC, and a paid MCP server were not called. The code commit is `8626439e7660bf7bb9aa1d4d5389c051b27b4800`. Push run `43967504189` and pull request run `43967513811` both completed with success. Quality and deployment succeeded in each. Those runs are https://github.com/JoshkieChan/Apex-AI/actions/runs/43967504189 and https://github.com/JoshkieChan/Apex-AI/actions/runs/43967513811. Pull request https://github.com/JoshkieChan/Apex-AI/pull/1 stays open and unmerged.

## Verification recorded for the M5.2 remediation

The remediation commit is `0a0b5d9b7350fa4856854448ea1659835e04ade1` on branch `master`. GitHub Actions run `42683559257` completed with success for that commit. Both the quality job and the deployment job succeeded. That run is https://github.com/JoshkieChan/Apex-AI/actions/runs/42683559257.

Local commands before that commit ran in `python:3.12-slim` against a local copy of this tree. PostgreSQL 16 for pytest was Compose service `docker-postgres-1` on `localhost:5432`. No Alembic revision was added. Schema remains `0006_reliability`.

- `ruff check .` — all checks passed
- `ruff format --check .` — 164 files already formatted
- `mypy` — no issues in 98 source files
- `pytest` with `APEX_POSTGRES_TEST_URL` set to the local PostgreSQL service — 150 passed, 1 skipped, 0 failed

The skipped test is `test_rendered_deploy_compose_requires_a_password_and_binds_loopback`, because that container image has no Docker CLI. The same test, run on the host with `python -m pytest --noconftest tests/security/test_deployment_compose.py`, passed. Missing `APEX_POSTGRES_PASSWORD` makes `docker compose config` fail. With a dummy password the rendered API port is `host_ip: 127.0.0.1` and `published: "8000"`. PostgreSQL and worker health are not published. `APEX_DEV_AUTH_ENABLED` is false and `APEX_ENVIRONMENT` is production.

`python -m tests.integration.deployment_probe` printed `deployment-ok` and exited 0. It used Compose project `apex-m52`, volume `apex_m52_disposable`, and image `apex-ai:m52`. The probe upgraded an empty database, downgraded to base, and upgraded again to `0006_reliability`. It completed a deferred goal without `/run`, restarted the API without replacing the worker, kept approval, cancellation, completion, and uncertainty in place, failed an exhausted goal, recovered after a worker kill without a second execution of the committed step, restarted the API and worker, and recovered from a database outage. The production image stayed fail-closed: development authentication did not start, and the acceptance worker stopped within its grace period. Container logs did not contain the key or the database password.

After cleanup, `docker-postgres-1` was still running, volume `docker_apex_pg_data` was still present, and its `alembic_version` was `0006_reliability`.

At that push, `origin/main` remained `d832cf111199a61a588b0b09b94478a323da3dec` and `master` was one commit ahead. The current branch state is in the final closure section above. The supported deployment is still one worker. Live Vault and live OIDC were not called.

## Verification recorded for M5.2

Commands ran in `python:3.12-slim` against a local copy of this tree. PostgreSQL 16 for the pytest run was Compose service `docker-postgres-1` on `localhost:5432`.

- `ruff format --check .` — 160 files already formatted
- `ruff check .` — all checks passed
- `mypy` — no issues in 98 source files
- `pytest` with `APEX_POSTGRES_TEST_URL=postgresql+psycopg://apex:apex@host.docker.internal:5432/apex` — 138 passed, 0 skipped

`python -m tests.integration.deployment_probe` printed `deployment-ok`. It used Compose project `apex-m52`, a new volume named `apex_m52_disposable`, and image `apex-ai:m52`. The probe upgraded that empty database, downgraded to base, and upgraded again to `0006_reliability`. It then completed a deferred goal with a passed verification without calling `/run`, restarted the API without replacing the worker, kept an export goal at `awaiting_approval` with no execution, left cancelled, completed, and uncertain goals in place, failed an exhausted goal, killed the worker after the first committed execution, and showed a second worker could not advance that lease. After the lease expired, recovery finished the goal without a second execution of the committed step. Stopping the API and worker and starting them again completed an unfinished goal. Stopping PostgreSQL made worker `/health` return 503; starting it returned 200 with the same execution count. A purged memory stayed absent after that restart, and the task request text remained.

The same image, without development overrides, returned `/health` 200 with `auth_mode` `unconfigured` and `environment` `production`, `/ready` 503, `POST /v1/tasks` 401, and `POST /v1/dev/tokens` 404. Starting it with development authentication enabled failed. A worker from that image, with production settings and the disposable database, became healthy. `docker stop` of the acceptance worker exited 0 and logged the shutdown. Container logs did not contain the private key.

`docker volume ls` after `down -v` showed only `docker_apex_pg_data`. `docker-postgres-1` was running and its `alembic_version` was `0006_reliability`. No Alembic revision was added.

Live Vault and live OIDC were not called.

## Verification recorded 2026-11-09

Commands ran in `python:3.12-slim` against a local copy of this tree, because the development host's application control policy blocks local native extensions. PostgreSQL 16 was Compose service `docker-postgres-1` on `localhost:5432`.

M5.1:

- `ruff format --check .` — 150 files already formatted
- `ruff check .` — all checks passed
- `mypy` — no issues in 97 source files
- `pytest` with `APEX_POSTGRES_TEST_URL=postgresql+psycopg://apex:apex@host.docker.internal:5432/apex` — 127 passed, 0 skipped

That pytest run includes separate operating-system processes competing for one PostgreSQL goal lease, a killed worker resumed by a replacement process, memory purge checked through a new database connection, and the MCP transport tests. It also includes the SQLite migration downgrade and a disposable database on the existing server. The development volume `docker_apex_pg_data` was not removed.

A second PostgreSQL 16 container, Compose project `apex-m51-disposable`, used a new volume named `apex_m51_disposable` and host port 55432. `python -m tests.integration.fresh_volume_probe` upgraded that empty database to `0006_reliability`, downgraded to base, upgraded again, completed a goal through the worker, and returned production `/ready` 200. The probe printed `fresh-volume-ok`. `docker compose -p apex-m51-disposable down -v` removed that volume. `docker-postgres-1` stayed healthy and its `alembic_version` stayed `0006_reliability`.

`docker build -t apex-ai:dev -f infrastructure/docker/Dockerfile .` succeeded. The image build warned that `APEX_DEV_AUTH_ENABLED` is declared as an environment instruction. Its value in the image is `false`. A container from that image returned `/health` 200 with `auth_mode` `unconfigured`, `/ready` 503, `POST /v1/tasks` 401 `development_auth_rejected`, and `POST /v1/dev/tokens` 404.

Live Vault and live OIDC were not called. GitHub Actions had not been executed at the time of this local run.

The M5 run, before this recovery work, is kept here:

- `ruff format --check .` — 141 files already formatted
- `ruff check .` — all checks passed
- `mypy` — no issues in 95 source files
- `pytest` with the same Postgres URL — 98 passed in 30.31s

That earlier run left `alembic_version` at `0005_coordination` and did not downgrade PostgreSQL. The M5.1 pytest run upgrades that database to `0006_reliability`.

The earlier same-day run, before coordinated goals, is kept here:

- `ruff format --check .` — 134 files already formatted
- `ruff check .` — all checks passed
- `mypy` — no issues in 90 source files
- `pytest` with the same Postgres URL — 85 passed in 25.93s

GitHub Actions was not executed for either run. The workflow in `.github/workflows/ci.yml` already runs Ruff, Mypy, pytest, and `alembic upgrade head` on Python 3.12. Live OpenAI and Anthropic calls were not made.

## Earlier verification

The 2026-11-08 notes below describe an earlier run. They are not the current result.

## Verification recorded 2026-11-08

Commands were run in `python:3.12-slim` with a local copy of this tree, because the development host's application control policy blocks local native extensions. PostgreSQL 16 was the Compose service `docker-postgres-1`, healthy, on `localhost:5432`.

- `uv lock` and `uv sync` — resolved `mcp` 2.3.0 and `pyjwt` 2.15.1
- `ruff check .` — all checks passed after `ruff format`
- `mypy` — success, 73 source files
- `pytest` with `APEX_POSTGRES_TEST_URL=postgresql+psycopg://apex:apex@host.docker.internal:5432/apex` — 47 passed. That run applied Alembic through `0002_identity_mcp` on PostgreSQL and on a temporary SQLite database, including downgrade and re-upgrade.
- After the final fixture formatting change, `ruff format --check .`, `ruff check .`, and `mypy` passed, and `pytest` without `APEX_POSTGRES_TEST_URL` reported 46 passed and 1 skipped (`test_postgres_migration`).
- `docker build -t apex-ai:dev -f infrastructure/docker/Dockerfile .` succeeded. The image sets `APEX_ENVIRONMENT=production`, `APEX_DEV_AUTH_ENABLED=false`, and `APEX_SEED_DEV_PRINCIPALS=false`. It does not apply migrations.
- The running image returned `GET /health` 200 with `database: ok`, `environment: production`, and `auth_mode: unconfigured`. `GET /ready` returned 503 `not_ready`. `POST /v1/tasks` with only `X-Apex-Principal` returned 401 `development_auth_rejected`.

GitHub Actions was not run for that 2026-11-08 verification. Later sections record the Actions runs for the M5 closure. Live OpenAI and Anthropic calls were not made.

## Not production-ready

This note is the development-configuration boundary. Release readiness for `1.0.0rc1` is in the M8 section above. Development token minting, the in-process fixture, a pinned PEM instead of JWKS, and a local Postgres password in the development Compose file are for development. Do not put that configuration on an untrusted network. The production image refuses development signing. An empty production auth configuration stays alive and reports not ready.
