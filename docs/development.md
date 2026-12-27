# Development

Local setup for the `1.0.0rc6` release candidate. Production identity, secret custody, and deployment choices stay in [operations](operations/README.md) and the [release candidate](release/v1.0.md).

Starting from nothing? Clone first — every command below runs inside the clone:

```bash
git clone https://github.com/JoshkieChan/Apex-AI.git
cd Apex-AI
# Until the operator publishes the v1.0.0rc6 tag, the same tree is the
# release/rc6-hardening branch; this falls back to it automatically.
git checkout v1.0.0rc6 2>/dev/null || git checkout release/rc6-hardening
```

Repository: https://github.com/JoshkieChan/Apex-AI · Release (once the operator publishes the tag; until then the `release/rc6-hardening` branch above is the same tree): https://github.com/JoshkieChan/Apex-AI/releases/tag/v1.0.0rc6 · Tester guide: https://github.com/JoshkieChan/Apex-AI/blob/main/docs/testing.md

Budget about 5 minutes from clone to the authority checks on a cold machine (dependency downloads dominate; faster once cached). Port 8000 must be free — the demo/API binds `127.0.0.1:8000`, so stop anything already using it before you start, or startup will fail or, worse, you will talk to the wrong process.

## Prerequisites

- Python 3.12
- [uv](https://docs.astral.sh/uv/)
- Docker, only for the PostgreSQL path and the deployment probe. The SQLite
  quickstart below does not need it.
- Node.js 22 with npm, for the web UI (and if you change `web/`); the UI runs
  in a second terminal while the API/demo keeps running in the first
- `curl` for the examples (`curl.exe` on Windows PowerShell, where plain
  `curl` is an alias for a different command)

Windows: use Git Bash or WSL for the shell commands in this guide and the
tester guide, or use the web UI. Development and testing are Linux-based; Windows/macOS are not yet in CI
(adding that matrix needs workflows permission on the GitHub App), so
platform reports are welcome via the tester template.

Tests must run without a paid API key. The mock provider is the model fixture.

## Setup: SQLite quickstart (no Docker)

This is the fastest way to evaluate the release candidate. It uses a local
SQLite file instead of PostgreSQL; the supported deployment topology remains
one API process, one worker, and PostgreSQL (see below).

**Fastest path.** After cloning (above) and `uv sync`, run:

```bash
uv run python scripts/apex_demo.py
```

It creates a loopback-only `.env` and development keys if they do not exist
(it never overwrites yours), migrates the SQLite database, starts the API on
`http://127.0.0.1:8000` (port 8000 must be free), starts the API and prints the one canonical next step: start the web UI,
enter the bootstrap value from `.env` once, then run the authority checks.
No token is printed (the demo only verifies local issuance works), so a
screenshot of the demo output contains no credential. For advanced curl
use, mint a token yourself with the bootstrap value as shown below.
There is no account and no provided token: your own local API mints it, it expires in 1 hour,
and development auth must never be exposed beyond loopback. The demo
generates a strong bootstrap value into `.env` and never prints it; you will
need that value again in the web UI. If you mint through the UI helper it is
held in memory only for the tab session (never written to storage; **Forget
bootstrap** clears it), so the approver and denial checks mint without
re-entry. If you paste a token instead, forget the value, or reload
the tab, re-enter it from the `APEX_DEV_TOKEN_BOOTSTRAP=` line in `.env` for
those checks. Press Ctrl-C to stop. The manual steps below do the same thing
piece by piece.

```bash
uv sync
cp .env.example .env        # PowerShell: copy .env.example .env
```

First generate a strong bootstrap value — at least 24 characters, generated,
not invented and not a placeholder. Empty, short, and placeholder values
(such as `change-me`) are rejected:

```bash
uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Then edit `.env`, paste the generated value as `APEX_DEV_TOKEN_BOOTSTRAP`,
and set these values (everything else can stay as shipped):

```ini
APEX_DATABASE_URL=sqlite+pysqlite:///./apex.local.db
APEX_AUTH_PUBLIC_KEY_FILE=./dev-public.pem
APEX_AUTH_PRIVATE_KEY_FILE=./dev-private.pem
APEX_DEV_TOKEN_ISSUANCE=true
APEX_DEV_TOKEN_BOOTSTRAP=<paste-the-generated-value-here>
APEX_CORS_ORIGINS=http://127.0.0.1:5173,http://localhost:5173
```

Keep the bootstrap value in `.env` only: never commit it, never paste it
into an issue. In the web UI it is held in memory only for the tab session;
when it is not held, re-enter it for the approver and denial checks.

The CORS line is what lets the local web UI (Vite, port 5173) call the API
from your browser. Without it the UI loads but every request is blocked by
the browser.

Generate the development RS256 key pair. The shipped `.env.example` has empty
key settings, and protected routes refuse tokens until both keys exist. This
command works on every platform because it uses the `cryptography` package
that `uv sync` already installed:

```bash
uv run python -c "from cryptography.hazmat.primitives.asymmetric import rsa; from cryptography.hazmat.primitives import serialization as s; k=rsa.generate_private_key(public_exponent=65537,key_size=2048); open('dev-private.pem','wb').write(k.private_bytes(s.Encoding.PEM,s.PrivateFormat.PKCS8,s.NoEncryption())); open('dev-public.pem','wb').write(k.public_key().public_bytes(s.Encoding.PEM,s.PublicFormat.SubjectPublicKeyInfo))"
```

The `.pem` files and `.env` are git-ignored. Never commit them, and never use
this development key pair or the development token issuer outside your own
machine.

Create the schema and start the API:

```bash
uv run alembic upgrade head
uv run apex-api
```

The API listens on `http://127.0.0.1:8000`.

**Mint your token now — this is the key to everything below.** There is no
account and nobody sends you a token; your local API mints one when you
present the bootstrap value from `.env` (set `BOOTSTRAP` to the
`APEX_DEV_TOKEN_BOOTSTRAP=` value first; do not paste the value into shared
logs or issues). Tokens are minted only for the seeded development
principals listed under Configuration — arbitrary subjects are refused:

```bash
curl -s -X POST http://127.0.0.1:8000/v1/dev/tokens \
  -H "Content-Type: application/json" \
  -H "X-Apex-Dev-Bootstrap: $BOOTSTRAP" \
  -d '{"subject":"dev-user"}'
```

On Windows PowerShell use `curl.exe` and escape the JSON quotes:
`-d "{\"subject\":\"dev-user\"}"`. The returned `access_token` is your bearer
token. It **expires in 1 hour**; when requests start failing with an auth
error, re-run this curl (or the demo script) for a fresh one. `dev-user` is
the principal to use first: it may run `text.analyze` and `records.lookup`,
and needs approval from a different principal for export/update. The other
seeded principals are listed under Configuration below.

**Web UI — the canonical path.** In a second terminal, from `web/`, run
`npm ci` (the lockfile-exact install; use it instead of `npm install` so you
test what this tree pins), then `npm run dev`, and open
`http://127.0.0.1:5173` (Vite is pinned to that loopback host/port). In **1. Start here**, enter the
bootstrap value from your `.env` once, keep `dev-user` selected, and click
**Get local dev token**; it mints and loads the token for you. Pasting a
token is advanced only, under the chat section's collapsed field. (the bootstrap value is then held in memory only for the tab session,
never written to storage; **Forget bootstrap** clears it). Send stays
disabled until a token is loaded — that is default-deny working, not a
broken page. With the value held, minting for another principal needs no
re-entry — `dev-approver` to complete the approval check, and
`dev-restricted` or `dev-denied` for the denial check. If you pasted a
token instead, forgot the value, or reloaded the tab, re-enter it from
`.env` for those mints. Then use the
**2. See authority decide** panel: run allowed+verified, approval, and
delegation as `dev-user`, switch to `dev-restricted` or `dev-denied` for the
denial check (switching principals starts a fresh conversation). The chat
below the panel is only the interaction surface — replies come from the
deterministic mock provider and do not by themselves show grant decisions;
the authority panel runs real tasks where grants, approval, delegation, and
verification are visible. The bootstrap value the UI helper asks for is the
`APEX_DEV_TOKEN_BOOTSTRAP=` line in `.env`.

Note that Alembic reads
`APEX_DATABASE_URL` from the process environment, not from `.env`; with no
environment variable set it falls back to `sqlite+pysqlite:///./apex.local.db`
from `alembic.ini`, which is the same file the quickstart `.env` points the
API at. If you change the database URL, export it in your shell before running
Alembic so both tools migrate and use the same database.

## Setup: PostgreSQL with Docker

This Compose file starts PostgreSQL only. It publishes PostgreSQL on
loopback only (`127.0.0.1:5432`) and uses the volume `apex_pg_data`. Do not
widen that binding — the development database password is a local-only
value. It does not start the API or the worker.

```bash
uv sync
cp .env.example .env        # PowerShell: copy .env.example .env
docker compose -f infrastructure/docker/compose.yaml up -d
```

Keep the shipped `APEX_DATABASE_URL` (it points at the Compose database), set
the key-file, token-issuance, and generated bootstrap values (at least 24
characters, placeholders rejected) exactly as in the SQLite quickstart,
generate the key pair, then export the database URL so Alembic
migrates PostgreSQL rather than its SQLite fallback:

```bash
export APEX_DATABASE_URL=postgresql+psycopg://apex:apex@localhost:5432/apex
uv run alembic upgrade head
uv run apex-api
```

On PowerShell, set it with
`$env:APEX_DATABASE_URL = "postgresql+psycopg://apex:apex@localhost:5432/apex"`.
Skipping the export is the easiest way to end up with a migrated SQLite file
and an unmigrated PostgreSQL database.

The local API finishes an eligible goal inside the request when `APEX_DEFER_GOAL_EXECUTION` is false. A one-shot resume of expired leases is `uv run apex-worker --once`.

The browser client is optional and is covered in the quickstart above (mint a
`dev-user` token first, or use its **Get local dev token** helper). It uses
the same API, holds no provider key, and defaults to
`http://127.0.0.1:8000`. For web development, `npm ci` once, then `npm test`, `npm run typecheck`,
and `npm run build` run from `web/`.

## Configuration

Copy `.env.example`. Do not commit `.env`, keys, or tokens.

Development principals are seeded when `APEX_SEED_DEV_PRINCIPALS=true`:

| External key | Grants |
| --- | --- |
| `dev-user` | `text.analyze` allow; `records.lookup` allow; `records.export` and `records.update` require approval; `operations.reconcile` allow; `memory.read`, `memory.create`, `memory.update`, `memory.delete` allow |
| `dev-restricted` | none |
| `dev-approver` | `authority.approve` allow, `authority.grant` allow, `text.analyze` allow, `memory.read` allow, `memory.manage` allow, `memory.verify` allow, `operations.suspend` allow |
| `dev-registrar` | `capability.register` allow |
| `dev-denied` | `text.analyze` deny |

That table is the complete seeded set. The development token issuer mints
only for these seeded principals. Note also what a grant's
`resource_scope` does and does not do: it filters delegated calls and
approver eligibility, but direct calls by the grant holder are not filtered
by that scope. And approval is a different-principal mechanism, not a
four-eyes guarantee — locally one person holds every seeded principal.

Local signing runs when `APEX_DEV_AUTH_ENABLED=true` and the issuer, audience, and both PEM keys are set. `POST /v1/dev/tokens` also requires `APEX_DEV_TOKEN_ISSUANCE=true` and an `X-Apex-Dev-Bootstrap` header matching `APEX_DEV_TOKEN_BOOTSTRAP`, from a loopback peer, for one of the seeded principals above. The bootstrap value must be generated and at least 24 characters; empty, short, and placeholder values are rejected — generate one with `uv run python -c "import secrets; print(secrets.token_urlsafe(32))"`. Without the header the route answers 404, the same as when issuance is disabled. It is refused when `APEX_ENVIRONMENT=production`. `X-Apex-Principal` is not an identity.

```bash
curl -s http://127.0.0.1:8000/v1/health
curl -s http://127.0.0.1:8000/ready
curl -s -X POST http://127.0.0.1:8000/v1/dev/tokens \
  -H "Content-Type: application/json" \
  -H "X-Apex-Dev-Bootstrap: $BOOTSTRAP" \
  -d '{"subject":"dev-user"}'
```

On Windows PowerShell use `curl.exe` and escape the JSON quotes:
`-d "{\"subject\":\"dev-user\"}"`.

Use the returned `access_token` as `Authorization: Bearer ...`. Then submit a
first task:

```bash
curl -s -X POST http://127.0.0.1:8000/v1/tasks \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{"request":"Count the words in the following text: Apex keeps authority explicit","project_key":"demo"}'
```

A completed task reports `status: completed`, a passed verification, and the
word count. For guided scenarios covering denial, approval, and delegation,
see the [tester guide](testing.md).

`APEX_MODEL_PROVIDER=mock` is the default. OpenAI and Anthropic adapters
exist and are tested with mocked HTTP; live calls are unverified. To try
your own key (your account, your cost; never commit or paste the key):
set `APEX_MODEL_PROVIDER=openai` with `OPENAI_API_KEY` and `OPENAI_MODEL`,
or `APEX_MODEL_PROVIDER=anthropic` with `ANTHROPIC_API_KEY` and
`ANTHROPIC_MODEL`, in `.env`, restart the API, and send a chat message —
the response names the provider/model. Modality flags
(`APEX_OPENAI_IMAGE_UNDERSTANDING` etc. in `.env.example`) stay off unless
you enable them. An empty key/model must fail the call; there is no
fallback to a hidden credential and no silent provider substitution. What
remains unverified until a design partner runs it live: vendor payload
drift, rate-limit/error shapes, image/audio quality, and cost. There is
no built-in local-model provider in this candidate; an OpenAI-compatible
local endpoint can be pointed at via `OPENAI_BASE_URL`, also unverified.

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

For the web client: `npm ci`, then `npm test`, `npm run typecheck`, and `npm run build` from `web/`.

## Contribution

Read [AGENTS.md](../AGENTS.md) and the [agent execution contract](engineering/agent-execution-contract.md) before changing behavior. Extend an existing module before adding a package. Schema changes go through Alembic. The current revision is `0010_rc6_hardening`. Do not call `create_all` on startup.

Run the checks above before claiming a change is done. Tests must not need a paid key. Do not skip or delete a failing test to get a green suite. Do not commit secrets. Open a pull request. Do not force-push, and do not rewrite published history to make a review look clean.
