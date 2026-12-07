# Development

Local setup for the release candidate. Production identity, secret custody, and deployment choices stay in [operations](operations/README.md) and the [release candidate](release/v1.0.md).

## Prerequisites

- Python 3.12
- [uv](https://docs.astral.sh/uv/)
- Docker, for PostgreSQL and the deployment probe
- Node.js, only if you change `web/`

Tests must run without a paid API key. The mock provider is the model fixture.

## Setup

```bash
uv sync
copy .env.example .env
docker compose -f infrastructure/docker/compose.yaml up -d
uv run alembic upgrade head
uv run apex-api
```

On PowerShell, `copy` works for the example env file. The API listens on `http://127.0.0.1:8000`. This Compose file starts PostgreSQL only. It uses host port 5432 and the volume `apex_pg_data`. It does not start the API or the worker.

The local API finishes an eligible goal inside the request when `APEX_DEFER_GOAL_EXECUTION` is false. A one-shot resume of expired leases is `uv run apex-worker --once`.

The browser client is optional. It uses the same API and holds no provider key. From `web/`, run `npm install`, then `npm test` or `npm run dev`. The default API base is `http://127.0.0.1:8000`.

## Configuration

Copy `.env.example`. Do not commit `.env`, keys, or tokens.

Development principals are seeded when `APEX_SEED_DEV_PRINCIPALS=true`:

| External key | Grants |
| --- | --- |
| `dev-user` | `text.analyze` allow; `records.lookup` allow; `records.export` and `records.update` require approval |
| `dev-restricted` | none |
| `dev-approver` | `authority.approve` allow, `authority.grant` allow, `text.analyze` allow |
| `dev-registrar` | `capability.register` allow |
| `dev-denied` | `text.analyze` deny |

Local signing runs when `APEX_DEV_AUTH_ENABLED=true` and the issuer, audience, and both PEM keys are set. `POST /v1/dev/tokens` also requires `APEX_DEV_TOKEN_ISSUANCE` and `X-Apex-Dev-Bootstrap` from a loopback peer. It is refused when `APEX_ENVIRONMENT=production`. `X-Apex-Principal` is not an identity.

```bash
curl.exe -s http://127.0.0.1:8000/v1/health
curl.exe -s http://127.0.0.1:8000/ready
curl.exe -s -X POST http://127.0.0.1:8000/v1/dev/tokens -H "Content-Type: application/json" -d "{\"subject\":\"dev-user\"}"
```

Use the returned `access_token` as `Authorization: Bearer ...`.

`APEX_MODEL_PROVIDER=mock` is the default. OpenAI and Anthropic adapters exist and are tested with mocked HTTP. An empty provider key must fail the call. It must not fall back to a hidden credential.

The development database URL in `.env.example` points at the Compose database above. `infrastructure/docker/compose.deploy.yml` is a different project. It requires `APEX_POSTGRES_PASSWORD`, has no default password, and binds the API to loopback. See [deployment](architecture/deployment.md).

## Tasks the local interpreter accepts

Anything outside this list completes as a clarification and does not execute:

- `Analyze the following text and report its word count: <text>`
- `Count the words in the following text: <text>`
- `Export a record to the archive labeled <label> with content <json object>`
- `Count the words in '<text>' and export the analysis to the archive labeled <label>`
- `Look up fixture record <name>` after `records_lookup` is registered
- `Update fixture record <name> status to <status>` after `records_update` is registered

Coordinated goals, interactions, and connector operations use their own routes. The contracts are in the [HTTP API](api/http.md).

## Tests

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

The default suite uses SQLite and the mock provider. It does not call OpenAI or Anthropic. Set `APEX_POSTGRES_TEST_URL` to apply migrations during the PostgreSQL tests:

```powershell
$env:APEX_POSTGRES_TEST_URL = "postgresql+psycopg://apex:apex@localhost:5432/apex_pytest"
uv run pytest tests/integration/test_migrations.py
```

`uv run python -m tests.integration.deployment_probe` is the disposable deployment check. `uv run python -m tests.integration.backup_restore` is the disposable dump and restore check. Neither one completes the operator checklist. The class of each checklist item is in [the v1.0 candidate](release/v1.0.md). Which cases gate the candidate is listed in [evaluation](engineering/evaluation.md). Do not point `APEX_POSTGRES_TEST_URL` at the development database `apex` when the test downgrades or drops it. Use a disposable database.

For the web client: `npm test`, `npm run typecheck`, and `npm run build` from `web/`.

## Contribution

Read [AGENTS.md](../AGENTS.md) and the [agent execution contract](engineering/agent-execution-contract.md) before changing behavior. Extend an existing module before adding a package. Schema changes go through Alembic. The current revision is `0009_controls`. Do not call `create_all` on startup.

Run the checks above before claiming a change is done. Tests must not need a paid key. Do not skip or delete a failing test to get a green suite. Do not commit secrets. Open a pull request. Do not force-push, and do not rewrite published history to make a review look clean.
