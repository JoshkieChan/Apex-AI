# Architecture overview

Apex is one package. The API process accepts a request. A separate worker resumes recoverable goals. `apex.runtime.Orchestrator` moves a task through interpretation, planning, authority, execution, and verification.

## Components

| Module | Responsibility |
| --- | --- |
| `apex.api` | HTTP contracts, bearer identity, error shape |
| `apex.runtime` | State machine, leases, task view |
| `apex.intent` | Deterministic classification. Model drafts are advisory |
| `apex.planning` | Ordered steps, dependency checks, registry match |
| `apex.agents` | In-process helpers for a single task: Coordinator, Planner, Specialist, and Verifier |
| `apex.coordination` | Logical agents, goal graphs, scheduling, and PostgreSQL goal leases. Roles do not grant authority |
| `apex.authority` | Default-deny grants, one-hop delegation, and approval records |
| `apex.capabilities` | The only map from a capability id to an adapter |
| `apex.execution` | Schema, authority, timeout, and execution record |
| `apex.verification` | Deterministic checks and claim assessment. Missing evidence is not a pass |
| `apex.memory` | Governed memory, provenance, retrieval, and context assembly. Proposals stay untrusted |
| `apex.providers` | Mock, OpenAI, and Anthropic adapters. Modality flags default off for the commercial adapters |
| `apex.mcp` | Fixture client, explicit registration, discovery review. Discovery does not execute |
| `apex.interaction` | Text, image, and audio turns. Does not execute a capability or write governed memory |
| `apex.connectors` | Connection records, allowlisted reference operations, and device pairing |
| `apex.operations` | Operator execution hold. A hold is not a grant and cannot be delegated |
| `apex.reconciliation` | Settles an uncertain execution from an independent read. Does not call the adapter again |
| `apex.persistence` | SQLAlchemy models, repositories, Alembic metadata |

## How the pieces meet

A task enters through `apex.api`. `apex.runtime` interprets it, plans with registered capabilities, checks authority, executes, and verifies. The plan is not a grant. `apex.execution` checks the registry, the input schema, and authority again.

A coordinated goal uses `apex.coordination`. Logical agents are roles for that goal. An export waits for a different principal who can approve. The worker resumes only `planned` and `running` goals, through a lease on the goal. `awaiting_approval`, `uncertain`, `failed`, `partial`, `completed`, and `cancelled` stay put. The goal is `completed` only when the current plan revision has a passed verification.

An interaction stays in `apex.interaction`. It normalizes text, an image, or short audio, calls the configured model, and returns text. Instructions inside that content do not grant permission. A reservation that has not been handed to the provider can be retried by the same key after `APEX_LEASE_SECONDS`. A reservation that may already have been sent is not sent again.

A connector is a record of an external system. The in-process MCP fixture, the reference inventory, and the reference device are the working paths. Execution of an accepted operation still goes through `apex.execution`. Pairing does not by itself make a device available. Availability also requires healthy device state and an active connection. Execution refreshes that availability from the current session rows before the adapter runs.

An operator with `operations.suspend` can hold new attempts. The hold does not replay uncertain work and does not resume a task that already failed.

## Dependency direction

`contracts` has no engine imports. `api` depends on `runtime` and does not call adapters. `intent` and `planning` cannot execute. `execution` re-reads authority and the registry. `verification` does not import execution. Provider modules do not decide permissions.

The logical agents are function objects in-process. The Specialist can only call `ExecutionEngine`. The Verifier can attach a model note and cannot change a failed check into a pass.

## What is intentionally one package

Eleven installable packages would add workspace machinery without a second deployable service. Boundaries are modules plus `tests/unit/test_support_modules.py`, which fails if the API imports the execution engine or a runtime module imports `subprocess` or `socket`.

## Extension points

- Register another `CapabilitySpec` with an adapter and a verification kind.
- Add a provider that implements `complete_structured`.
- A registrar turns a discovered fixture tool into a `CapabilitySpec`. Discovery does not do that.
- A2A is not implemented.

See [runtime lifecycle](runtime-lifecycle.md) and [ADR 0001](../decisions/0001-single-package.md).
