# Apex AI

Apex is a provider-independent intelligence and execution runtime. One system coordinates models and capabilities under explicit authority. A chat surface, an agent builder, or a workflow screen can be an interface later. None of those is the product.

A request becomes a typed intent, a plan limited to registered capabilities, an authority decision, a controlled execution, an independent verification, and a persisted history. Model output cannot add a capability, skip approval, or mark a check passed. The default is deny.

## What the current tree does

- Runs a task through interpretation, planning, execution, and deterministic verification.
- Authenticates callers with RS256 bearer tokens, then applies grants, one-hop delegation, and approval by a different principal.
- Stores governed memory separately from model transcripts. A memory row is not a grant.
- Coordinates a fixed set of goals and resumes `planned` and `running` goals with one worker.
- Accepts text, images, and short audio through one interaction service. Tests use the mock provider.
- Records connections for an in-process MCP fixture, a reference inventory, and a reference device. Discovery does not execute.
- Lets an operator hold new execution. A hold does not replay uncertain work.

Remote MCP is limited to an explicitly registered Streamable HTTP server. A non-idempotent call that may already have been sent stays uncertain and is not replayed. Live OpenAI, Anthropic, Vault, OIDC, and third-party accounts are not part of the tested path.

## Architecture

The API and the worker share PostgreSQL, the registry, and the authority rules. The API does not call adapters itself. Execution rechecks permission. Verification cannot overturn a failed deterministic check. The module map and the request path are in [the architecture overview](docs/architecture/overview.md). The product boundary is in [Apex sovereignty](docs/architecture/apex-sovereignty.md).

## Status

Version `1.0.0rc3`. Schema `0009_controls`. Milestones M1 through M8 are in this tree. M5.2 is accepted for integration into `main` by [ADR 0013](docs/decisions/0013-execution-certainty-and-deployment-limits.md).

This is a release candidate, not a production deployment and not a general-availability release. The supported runtime is one API process and one worker. The [operator checklist](docs/release/v1.0.md) is still open. Hardening notes for this candidate are in [implementation status](docs/status.md). Merging this candidate does not by itself publish a Git tag or GitHub release; that stays an explicit operator step.

## Start here

| Need | Document |
| --- | --- |
| Find a document | [Documentation index](docs/README.md) |
| See it in 2 minutes | Needs Python 3.12 + uv (Node.js for the web UI, second terminal). `uv sync && uv run python scripts/apex_demo.py` — starts the local API, mints your `dev-user` token, prints the web-UI steps. No account, no provided token; your machine mints it, loopback only. Then run the UI's authority checks: allowed+verified, denial, approval, delegation. |
| Run it locally | [Development guide](docs/development.md) |
| Evaluate the release candidate | [Tester guide](docs/testing.md) |
| See milestone scope | [Milestones](docs/milestones.md) |
| Read a decision | [ADR index](docs/decisions/README.md) |
| Deploy, back up, or check permissions | [Operations and security](docs/operations/README.md) |
| See what is release-ready | [v1.0 release candidate](docs/release/v1.0.md) |
| Change the code | [AGENTS.md](AGENTS.md) |

## License

Apache-2.0. See [LICENSE](LICENSE).
