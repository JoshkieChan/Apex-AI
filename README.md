# Apex AI

Apex is a provider-independent intelligence and execution runtime. One system coordinates models and capabilities under explicit authority. A chat surface, an agent builder, or a workflow screen can be an interface later. None of those is the product.

A request becomes a typed intent, a plan limited to registered capabilities, an authority decision, a controlled execution, an independent verification, and a persisted history. Model output cannot add a capability, skip approval, or mark a check passed. The default is deny.

## Try it (about 5 minutes from a cold start)

Prerequisites: Python 3.12 and [uv](https://docs.astral.sh/uv/); Node.js 22 with npm for the web UI, which runs in a second terminal while the demo keeps running in the first. Budget about 5 minutes from cloning to the authority checks on a cold machine — dependency downloads dominate; it is faster once cached. Port 8000 must be free: the demo API binds `127.0.0.1:8000` and refuses to reuse an already-running API (its configuration/bootstrap may differ), so stop anything already using it first. The `v1.0.0rc6` checkout pins the candidate tree once the operator publishes that tag; until then the same tree is the `release/rc6-hardening` branch.

```bash
git clone https://github.com/JoshkieChan/Apex-AI.git
cd Apex-AI
# Until the operator publishes the v1.0.0rc6 tag, the same tree is the
# release/rc6-hardening branch; this falls back to it automatically.
git checkout v1.0.0rc6 2>/dev/null || git checkout release/rc6-hardening
uv sync
uv run python scripts/apex_demo.py
```

The demo prepares a loopback-only SQLite setup (generating a strong local bootstrap value for you — it is never printed), starts the API and prints the one canonical next step; no token is printed, so that output is safe to screenshot. There is no account and no provided token; your machine mints it, loopback only, and it expires in 1 hour. In a second terminal:

```bash
cd web && npm ci && npm run dev
```

Open `http://127.0.0.1:5173`, enter the bootstrap value from the
`APEX_DEV_TOKEN_BOOTSTRAP=` line in `.env` once in **1. Start here**, click
**Get local dev token**, then run **2. See authority decide**:
allowed+verified, denial, approval, MCP fixture, delegation. These guided checks use exact, fixed utterances so the deterministic intent/planning path is exercised; arbitrary chat text goes to the interaction surface (mock echo by default) and does not by itself prove an authority decision. The bootstrap
value is held in memory only for the tab session (never written to storage;
**Forget bootstrap** clears it), so later checks mint without re-entry.
Pasting a token is advanced only.

On Windows, use Git Bash or WSL for the shell commands in the guides, or
use the web UI. Development and testing are Linux-based; Windows/macOS are not yet in CI
(the GitHub App needs workflows permission to add that matrix), so platform
reports are welcome.

Full guides: [development](https://github.com/JoshkieChan/Apex-AI/blob/main/docs/development.md) · [tester guide](https://github.com/JoshkieChan/Apex-AI/blob/main/docs/testing.md) · [release candidate](https://github.com/JoshkieChan/Apex-AI/releases/tag/v1.0.0rc6) (link live once the tag is published; until then the branch above)

## What the current tree does

- Runs a task through interpretation, planning, execution, and deterministic verification.
- Authenticates callers with RS256 bearer tokens, then applies grants, one-hop delegation, and approval by a different principal. That is a different-principal mechanism, not a four-eyes guarantee: in the local demo one person holds every seeded principal, and a real deployment only gets separation of people if different people hold the principals.
- Stores governed memory separately from model transcripts. A memory row is not a grant.
- Coordinates a fixed set of goals and resumes `planned` and `running` goals with one worker.
- Accepts text, images, and short audio through one interaction service. Tests use the mock provider.
- Records connections for an in-process MCP fixture, a reference inventory, and a reference device. Discovery does not execute. The MCP fixture check registers the in-process `records_lookup` tool as `dev-registrar`, then switches to `dev-user` to run it; it is not a live MCP server.
- Lets an operator hold new execution. A hold does not replay uncertain work.

Remote MCP is limited to an explicitly registered Streamable HTTP server. A non-idempotent call that may already have been sent stays uncertain and is not replayed. Live OpenAI, Anthropic, Vault, OIDC, and third-party accounts are not part of the tested path. Vault support is a limited, read-only KV v2 lookup tested against a mock transport, not a live Vault deployment.

Narrower limits worth knowing before you rely on a claim: an approval binds the exact canonical payload, bindings, and operation hash of one planned step — change any of them and a new approval is required, and a consumed approval cannot authorize another attempt. A grant's `resource_scope` filters delegated calls (and approver eligibility); direct calls by the grant holder are not filtered by that scope. The development token issuer mints tokens only for the seeded development principals, only from loopback, and only with a strong bootstrap value (at least 24 characters; placeholders are rejected). The development PostgreSQL Compose file publishes PostgreSQL on loopback only.

## Architecture

The API and the worker share PostgreSQL, the registry, and the authority rules. The API process does not call adapters itself; the execution engine does, after re-checking registry, authority, delegation, approval, hold, and tool registration immediately before dispatch. The reference API adapter is an in-process allowlist, not a generic HTTP tool. Verification cannot overturn a failed deterministic check. The module map and the request path are in [the architecture overview](docs/architecture/overview.md). The product boundary is in [Apex sovereignty](docs/architecture/apex-sovereignty.md).

## Status

Version `1.0.0rc6`. Schema `0010_rc6_hardening`. Milestones M1 through M8 are in this tree. M5.2 is accepted for integration into `main` by [ADR 0013](docs/decisions/0013-execution-certainty-and-deployment-limits.md).

This is a release candidate, not a production deployment and not a general-availability release. The supported runtime is one API process and one worker. The [operator checklist](docs/release/v1.0.md) is still open. Hardening notes for this candidate are in [implementation status](docs/status.md). Publishing a Git tag or GitHub release stays an explicit operator step; merging code does not do it.

## Start here

| Need | Document |
| --- | --- |
| Find a document | [Documentation index](docs/README.md) |
| See it work | The clone + demo commands above (about 5 minutes cold). Then run the UI's authority checks: allowed+verified, denial, approval, MCP fixture, delegation. |
| Run it locally | [Development guide](docs/development.md) |
| Evaluate the release candidate | [Tester guide](docs/testing.md) |
| See milestone scope | [Milestones](docs/milestones.md) |
| Read a decision | [ADR index](docs/decisions/README.md) |
| Deploy, back up, or check permissions | [Operations and security](docs/operations/README.md) |
| See what is release-ready | [v1.0 release candidate](docs/release/v1.0.md) |
| Change the code | [AGENTS.md](AGENTS.md) |

## License

Apache-2.0. See [LICENSE](LICENSE).
