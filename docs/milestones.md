# Milestones

This page is the scope of the tree. Verification logs, including older schema revisions and older pull-request states, stay in [implementation status](status.md). Decisions stay in the [ADR index](decisions/README.md).

Version `1.0.0rc6` (the M8 release-candidate line; M8 first shipped as `1.0.0rc1`). Schema `0010_rc6_hardening`. M5.2 is accepted for integration into `main`. That acceptance is not production readiness. The [operator checklist](release/v1.0.md) remains open. Release hardening of this candidate is recorded in [implementation status](status.md). It is not another milestone.

| Milestone | Scope in this tree |
| --- | --- |
| M1 | Foundational runtime: a task, a deterministic interpreter, a plan limited to the registry, execution, verification, and persisted history. |
| M2 | RS256 bearer identity, default-deny grants, and the in-process MCP fixture. Development token signing is refused in production. |
| M3 | Configured JWKS, one-issuer OIDC discovery, and registered Streamable HTTP MCP. Live identity providers and paid MCP servers were not called. A remote server with no independent read stays inconclusive. |
| M4 | Governed memory with scope, provenance, retrieval, and purge. Model text stays an inferred candidate. A memory row is not a grant. |
| M5 | Coordinated goals with logical agents. A role is not a grant. An export waits for a different principal. The goal completes only after a passed verification on the current revision. |
| M5.1 | One worker, goal leases, and the split between memory purge and audit retention. Horizontal scaling is unsupported. |
| M5.2 | Execution certainty and the local deployment scaffold. A call that may have been sent is not replayed. Accepted by [ADR 0013](decisions/0013-execution-certainty-and-deployment-limits.md). |
| M6 | One interaction path for text, PNG, JPEG, WebP, WAV, and MPEG-1 Layer III. Tests use the mock provider. Live perception was not called. |
| M7 | Governed connections for the MCP fixture, a reference inventory, and a reference device. Pairing and availability are restored separately. No connector management UI. |
| M8 | Release candidate line starting at `1.0.0rc1` (current candidate `1.0.0rc6`) and schema `0010_rc6_hardening`, including the operator execution hold. Earlier candidates were tagged and released on GitHub; publishing each new tag/release stays an explicit operator step. No production deployment. |

## Not in these milestones

Embeddings and vector search, agent-to-agent protocol, exactly-once delivery to an arbitrary remote system, a generic HTTP tool, real-time duplex voice, Kubernetes, and a production identity or secret deployment. Those remain deferred. Optional proofs that are not acceptance blockers include crash recovery after an export approval is saved but before the goal resumes, narrowed-grant behavior when the required payload is still authorized, and TLS server-name verification on the wire for JWKS pinning.
