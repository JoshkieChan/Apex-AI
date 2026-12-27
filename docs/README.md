# Documentation

Apex is a provider-independent intelligence and execution runtime. Start with the [repository README](../README.md) for the one-minute picture. This page is the index.

## Current status

- [Milestones](milestones.md) — what M1 through M8 include, and what they do not
- [Implementation status](status.md) — point-in-time verification records for the commits they name
- [v1.0 release candidate](release/v1.0.md) — `1.0.0rc6`, the capability matrix, and the classified operator checklist
- [Changelog](../CHANGELOG.md)

## Architecture

- [Overview](architecture/overview.md) — modules and how a task, a goal, an interaction, and a connector meet
- [Sovereignty](architecture/apex-sovereignty.md) — what Apex is, and what a model is not allowed to decide
- [Runtime lifecycle](architecture/runtime-lifecycle.md) — task states and transitions
- [Data model](architecture/data-model.md) — PostgreSQL tables and the Alembic revisions through `0010_rc6_hardening`
- [Connectors](architecture/connectors.md) — connection kinds, pairing, and authority
- [Deployment](architecture/deployment.md) — one API, one worker, and PostgreSQL

## Decisions

- [ADR index](decisions/README.md) — one line for each decision, with a link to the record

## Build and change

- [Development guide](development.md) — prerequisites, local setup, configuration, tests, and the contribution path
- [Tester guide](testing.md) — guided v1.0.0rc6 scenarios: denial, approval, delegation, verification
- [Agent execution contract](engineering/agent-execution-contract.md) — how a coding agent is expected to change this repository
- [Evaluation](engineering/evaluation.md) — which tests gate the candidate
- [AGENTS.md](../AGENTS.md) — engineering rules for people and agents

## Interfaces

- [HTTP API](api/http.md)
- [Model providers](adapters/model-providers.md)
- [MCP boundary](adapters/mcp.md)

## Operations and security

- [Operations index](operations/README.md) — deployment, permissions, memory, backups, and the open release requirements
- [Security model](security/model.md)
- [Data lifecycle](security/data-lifecycle.md)
- [Backup and restore](operations/backup.md)
- [Runbooks](operations/runbooks.md)
- [Enterprise roadmap](enterprise-roadmap.md) — prioritized, not implemented
