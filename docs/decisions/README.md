# Architectural decisions

Each record keeps the decision as it was made. A later note in the same file says when current behavior moved on. M5.2 acceptance is in [0013](0013-execution-certainty-and-deployment-limits.md). It does not make the release candidate a production deployment.

| ADR | Decision |
| --- | --- |
| [0001](0001-single-package.md) | One package, with explicit module boundaries |
| [0002](0002-deterministic-authority.md) | Authority is deterministic. Model output cannot grant permission |
| [0003](0003-sqlite-tests-postgres-runtime.md) | SQLite for tests, PostgreSQL for the runtime |
| [0004](0004-synchronous-execution.md) | Synchronous execution, with lease recovery |
| [0005](0005-mcp-boundary.md) | MCP is a review boundary, not an open client |
| [0006](0006-bearer-identity.md) | RS256 bearer identity |
| [0007](0007-mcp-fixture-registration.md) | MCP tools run only after explicit registration |
| [0008](0008-external-trust.md) | Remote trust is configured, not discovered from the caller |
| [0009](0009-governed-memory.md) | Governed memory stays in PostgreSQL |
| [0010](0010-coordinated-goals.md) | Coordinated goals use logical agents. A role is not a grant |
| [0011](0011-coordination-reliability.md) | Goal recovery, verification, and the remaining trust gaps |
| [0012](0012-deployment-and-data-lifecycle.md) | One worker, and memory purge is not backup erasure |
| [0013](0013-execution-certainty-and-deployment-limits.md) | Execution certainty and deployment limits. M5.2 is accepted for `main` |
| [0014](0014-multimodal-interaction.md) | Text, image, and audio stay one interaction runtime |
| [0015](0015-governed-connectors.md) | External systems are connections, not principals |
| [0016](0016-a2a-boundary.md) | Agent-to-agent protocol is a boundary. It is not implemented |
| [0017](0017-execution-hold.md) | An operator can hold new execution without replaying uncertain work |
