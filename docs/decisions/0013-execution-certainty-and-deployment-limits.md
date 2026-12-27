# 0013. Execution certainty and deployment limits

A non-idempotent timeout was persisted as an uncertain execution and then reported as a failed goal, because coordination trusted the exception code. The deployment file also shipped a database password and published services as if that Compose project were an internet deployment. The lease was described as multi-worker safety even though a live owner is not fenced after expiry.

## Decision

Persisted execution status and `outcome_certainty` decide the coordination outcome. `possibly_sent` or execution status `uncertain` makes the subtask and the goal `uncertain`, keeps the execution id, and blocks recovery, `/run`, and replan from calling the adapter again. The original error code stays on the execution row for diagnosis. A remote MCP failure carries whether the `tools/call` request was handed to the network. A connection, pool, or TLS failure before that request is `not_sent` and is a normal failure. After the request is handed off, a connection reset, response-read failure, response-validation failure, or session-close failure stays `possibly_sent` for a non-idempotent tool. The original diagnostic code is kept. A read, write, or protocol failure after the handoff is the same uncertainty. That includes a response that is too large, an unexpected content type, structured output Apex cannot accept, and a tool error result. An MCP `isError` result does not prove the write did not happen. The original error code is kept. The httpx transport retries are zero, and Apex does not send that request again. An idempotent remote timeout or response failure stays a definitive failure. An idempotent local timeout stays `timed_out` with `inconclusive`. A validation failure before an execution row exists is a normal failure.

Repair of a running subtask looks up the plan step's execution when the subtask does not yet store the execution id. A `possibly_sent` row becomes uncertain and is not replayed. A `not_sent` row that was still running is a normal failure and does not count as an external side effect.

`compose.deploy.yml` requires `APEX_POSTGRES_PASSWORD` and has no default. It does not publish PostgreSQL or worker health. The API port is `127.0.0.1`. That file is a local production-mode scaffold. TLS, a reverse proxy, and an external identity configuration are required before the API is reachable beyond the host. Development authentication stays off.

The supported topology is one worker. The lease still stops a second process from taking an unexpired claim, and recovery after process death still works. There is no heartbeat and no fencing token. A worker that continues after its lease expires can still commit. Horizontal scaling is unsupported. Adding a fence would have to cover the execution commit inside `ExecutionEngine`, which is a new ownership protocol rather than a proven extension of the current lease. This pass does not add that protocol or a schema revision.

Proposal expiry skips a proposal whose scope id is an unresolved task, an unresolved goal, or the task id of an unresolved goal. Redaction normalizes with Unicode case folding, collapses whitespace, applies the length threshold to the normalized secret, and replaces the original source span.

Worker `/health` is 200 only while the last successful poll is fresh. Claimed work is not a successful recovery. A goal counts as claimed only after this process acquires the lease. `poll_failures` counts database poll failures and is separate from task and goal recovery failures. `APEX_WORKER_SHUTDOWN_SECONDS` is the wait after SIGTERM. It is not a promise that Python can cancel an adapter thread. When the wait ends, the process exits and abandons that thread. Compose `stop_grace_period` is 25 seconds and is the SIGKILL backstop. A pass that misses the deadline is abandoned and its lease expires. A `possibly_sent` execution is not replayed after that expiry.

## Consequences

When this record was written, M5.2 was not formally accepted. The closing statement was:

> M5.2 is not formally accepted by this record. M6 stays on hold. Vault and live OIDC stay deferred. Schema revision remains `0006_reliability`.

That statement described the tree at the time. Schema revision `0006_reliability` was current then. Vault and live OIDC stay deferred. Horizontal scaling and exactly-once delivery to an arbitrary remote system stay outside this decision.

## Acceptance

Accepted for integration into `main` on 2026-12-07.

The acceptance covers the behavior in this record. Persisted execution status and `outcome_certainty` decide coordination. A non-idempotent call that may have been sent is not replayed. `compose.deploy.yml` is a loopback scaffold, not an internet deployment. The supported topology is one worker.

The implementation is on this tree. The M5.2 closure, remediation, and dispatch-certainty records in `docs/status.md` name the earlier verification runs. GitHub Actions `quality`, `deployment`, and `frontend` succeeded on `f05efc581756cf01ada5580a0abe27d0b579aa3e` before this acceptance note. Coordination, reliability, reconciliation, and the deployment probe cover the behavior. See `docs/engineering/evaluation.md`.

This acceptance is not production readiness. It does not publish version `1.0.0`, create a Git tag, or deploy the service. M6 is no longer on hold: multimodal interaction, governed connectors, and release candidate `1.0.0rc1` are in this tree. The current schema revision is `0009_controls`. The operator checklist in `docs/release/v1.0.md` remains open.

> Supersession note (rc6): schema revision is now `0010_rc6_hardening`, with interaction attempt/lease fencing. Goal/task lease fencing limits remain (one API, one worker; shared instance ids are not fenced). The deploy Compose API healthcheck uses `/ready`, so the scaffold stays unhealthy until identity/schema/secrets are configured.
