# Tester guide: v1.0.0rc6

Apex AI is a provider-independent intelligence and execution runtime. A request
becomes a typed intent, a plan limited to registered capabilities, an authority
decision, a controlled execution, and an independent verification. Model output
cannot add a capability, skip approval, or mark a check passed. The default is
deny.

Prerequisites: Python 3.12 and [uv](https://docs.astral.sh/uv/); Node.js 22
with npm only for the web UI, which runs in a second terminal while the API
runs in the first. Port 8000 must be free — the demo/API binds
`127.0.0.1:8000`. Budget about 5 minutes from clone to the authority checks
on a cold machine; dependency downloads dominate.

This guide is for evaluating the `1.0.0rc6` release candidate locally.
Starting from nothing:

```bash
git clone https://github.com/JoshkieChan/Apex-AI.git
cd Apex-AI
# Until the operator publishes the v1.0.0rc6 tag, the same tree is the
# release/rc6-hardening branch; this falls back to it automatically.
git checkout v1.0.0rc6 2>/dev/null || git checkout release/rc6-hardening
uv sync
uv run python scripts/apex_demo.py
```

Repository: https://github.com/JoshkieChan/Apex-AI · Release (once the operator publishes the tag; until then use the
`release/rc6-hardening` branch above):
https://github.com/JoshkieChan/Apex-AI/releases/tag/v1.0.0rc6 ·
Development guide:
https://github.com/JoshkieChan/Apex-AI/blob/main/docs/development.md

Or follow the [development guide](development.md) for the manual setup —
the SQLite quickstart needs no Docker — then run the four scenarios below.
They use only task phrasings the local interpreter accepts; anything
outside that list completes as a clarification and does not execute.

On Windows, use Git Bash or WSL for the shell scenarios below, or use the
web UI instead. Development and testing are Linux-based; Windows/macOS are not yet in CI,
so platform reports are welcome.

## Honest scope of this candidate

- The default model provider is `mock`, a deterministic fixture. It does not
  measure model quality.
- OpenAI and Anthropic adapters exist and are tested with mocked HTTP. Live
  provider calls are unverified in this candidate.
- Limited in this candidate: remote MCP (explicitly registered Streamable HTTP
  servers only), multimodal input, Vault and OIDC (mocked clients; Vault is
  a read-only KV v2 `value` lookup with the token read from an environment
  variable — no dynamic secrets, lease renewal, or live Vault server), and
  backup/restore (disposable dump/restore is tested; operator backups are not
  taken by the app).
- Approval is a different-principal mechanism, not a four-eyes guarantee:
  locally you hold every seeded principal, so you will approve your own
  task as a different principal. It only separates people when different
  people hold the principals. An approval binds the exact canonical
  payload, bindings, and operation hash of one planned step; changing any
  of them needs a new approval.
- A grant's `resource_scope` filters delegated calls and approver
  eligibility; direct calls by the grant holder are not filtered by it.
- The development token issuer mints only for the seeded principals, only
  from loopback, and only with a generated bootstrap value of at least 24
  characters — placeholders are rejected. The development PostgreSQL
  Compose file publishes PostgreSQL on loopback only.
- Not in this candidate: A2A interoperability, video, real-time duplex voice,
  Kubernetes, horizontal scaling.
- Supported topology is one API process and one worker. This is not high
  availability and not exactly-once delivery of remote side effects. An
  uncertain non-idempotent call is not replayed.
- This is a release candidate, not a production deployment. The operator
  checklist in [the v1.0 candidate](release/v1.0.md) remains open.

## Setup for the scenarios

With the API running on `http://127.0.0.1:8000`, mint development tokens for
the seeded principals. `BOOTSTRAP` below is the value on the
`APEX_DEV_TOKEN_BOOTSTRAP=` line in your `.env` — if you ran the demo script
it generated that value for you; if you set up manually it is the value you
chose. It is never printed by the demo:

```bash
BOOTSTRAP=<value-from-the-APEX_DEV_TOKEN_BOOTSTRAP-line-in-.env>
token() {
  curl -s -X POST http://127.0.0.1:8000/v1/dev/tokens \
    -H "Content-Type: application/json" \
    -H "X-Apex-Dev-Bootstrap: $BOOTSTRAP" \
    -d "{\"subject\":\"$1\"}" | python3 -c "import sys,json;print(json.load(sys.stdin)['access_token'])"
}
USER=$(token dev-user)
RESTRICTED=$(token dev-restricted)
APPROVER=$(token dev-approver)
```

Seeded grants (the complete table is in the development guide): `dev-user`
may run `text.analyze` and `records.lookup`, and needs approval for
`records.export` and `records.update`. `dev-restricted` has no grants.
`dev-approver` may approve and grant. Tokens mint only for the seeded
principals. Development auth is local-only; never expose this API beyond
loopback with it enabled. Tokens expire in 1 hour — re-run the minting
block above when auth errors start. The bootstrap value must be generated
and at least 24 characters; if you set up manually, generate one with
`uv run python -c "import secrets; print(secrets.token_urlsafe(32))"` —
placeholder values are rejected.

Prefer clicking to curling? Use the one canonical path: second terminal
`cd web && npm ci && npm run dev`, open `http://127.0.0.1:5173` (Vite is pinned to that loopback host/port), enter the
bootstrap value from your `.env` once in **1. Start here**, and click
**Get local dev token**. Pasting `$USER` is advanced only. The UI holds that value in
memory only for the tab session (never written to storage; **Forget
bootstrap** clears it), so checks that mint for another principal —
`dev-approver` for approval, `dev-restricted` or `dev-denied` for denial —
need no re-entry while it is held. If you pasted a token instead, forgot
the value, or reloaded the tab, re-enter it from `.env`; that re-entry is
expected, not a failure.
Then run the **2. See authority decide** panel — the same four scenarios as
guided checks with plain-language result cards, plus a fifth: **MCP fixture
tool under authority**, which registers the in-process `records_lookup`
fixture tool as `dev-registrar` and runs it as `dev-user`. It is a fixture,
not a live MCP server; discovery alone registers and executes nothing. Note the chat box below the
panel is only the interaction surface: mock replies there do not show grant
decisions, so a restricted principal can still get a chat reply while the
authority panel correctly denies its task. The four scenarios below are
the aha — about 5 minutes from a cold clone, faster once dependencies are
cached: allowed-and-verified, default deny, approval by a different
principal, and delegation that cannot widen authority.

Reading the JSON: responses are full task views. The aha fields are
`status`, `outcome_kind`, `result`, `error`, `approvals[].status`,
`executions[].status`, and `verifications[].status`. With
[jq](https://jqlang.github.io/jq/) installed, pipe any scenario curl through
`| jq '{status, outcome_kind, result, error}'` to see just those.

## Scenario 1: allowed, executed, verified

```bash
curl -s -X POST http://127.0.0.1:8000/v1/tasks \
  -H "Authorization: Bearer $USER" -H "Content-Type: application/json" \
  -d '{"request":"Count the words in the following text: Apex keeps authority explicit","project_key":"demo"}'
```

Expect `status: "completed"`, `outcome_kind: "executed"`, a `word_count` of 4,
and a step verification of `"passed"` with evidence naming the capability and
operation hash. The verification is deterministic; the model cannot mark its
own work passed.

## Scenario 2: default deny

```bash
curl -s -X POST http://127.0.0.1:8000/v1/tasks \
  -H "Authorization: Bearer $RESTRICTED" -H "Content-Type: application/json" \
  -d '{"request":"Count the words in the following text: hello"}'
```

Expect the task to fail with `outcome_kind: "denied"` and error code
`permission_denied`. The HTTP status is still 201: the task was created, and
denial is its result, not a transport error — read `status`/`outcome_kind`
on the body. A missing grant is a denial, and a plan is not a grant:
permission is re-checked at execution time.

## Scenario 3: approval by a different principal

This request plans two steps; the export step requires approval:

```bash
curl -s -X POST http://127.0.0.1:8000/v1/tasks \
  -H "Authorization: Bearer $USER" -H "Content-Type: application/json" \
  -d '{"request":"Count the words in '\''alpha beta'\'' and export the analysis to the archive labeled team-archive"}'
```

Expect `status: "awaiting_approval"`, no executions yet, and an `approvals`
entry for `records.export`. Note its `id`, then try to approve it as the
requester — that must be refused — and approve it as `dev-approver`:

```bash
# Refused: the requesting principal cannot approve their own operation.
curl -s -X POST http://127.0.0.1:8000/v1/approvals/<approval-id>/decision \
  -H "Authorization: Bearer $USER" -H "Content-Type: application/json" \
  -d '{"decision":"approved","reason":"Approving my own export."}'

# Accepted: a different principal with authority.approve decides.
curl -s -X POST http://127.0.0.1:8000/v1/approvals/<approval-id>/decision \
  -H "Authorization: Bearer $APPROVER" -H "Content-Type: application/json" \
  -d '{"decision":"approved","reason":"The archive label and source text were reviewed."}'
```

Expect the task to complete with both executions passed. The approval is
bound to the capability, operation hash, canonical payload, and bindings of
that one planned step; changing any of them needs a new approval, and a
consumed approval cannot authorize another attempt. Note what this proves
and what it does not: the mechanism enforces a different principal, not a
different person — locally you hold both principals.

## Scenario 4: delegation cannot widen authority

Delegation is one hop, cannot widen a grant, and cannot carry control-plane
permissions. Each of these must be refused with 403 `delegation_forbidden`:

```bash
EXPIRES=$(python3 -c "from datetime import datetime,timedelta,UTC;print((datetime.now(UTC)+timedelta(hours=2)).isoformat())")

# Control-plane permission cannot be delegated, even by its holder.
curl -s -X POST http://127.0.0.1:8000/v1/delegations \
  -H "Authorization: Bearer $APPROVER" -H "Content-Type: application/json" \
  -d "{\"delegate_subject\":\"dev-user\",\"permission_key\":\"authority.approve\",\"resource_scope\":\"*\",\"expires_at\":\"$EXPIRES\"}"

# A principal cannot delegate a permission it does not hold.
curl -s -X POST http://127.0.0.1:8000/v1/delegations \
  -H "Authorization: Bearer $RESTRICTED" -H "Content-Type: application/json" \
  -d "{\"delegate_subject\":\"dev-user\",\"permission_key\":\"text.analyze\",\"resource_scope\":\"*\",\"expires_at\":\"$EXPIRES\"}"
```

A valid delegation (for example `dev-user` delegating `records.lookup` scoped
to one record, after the MCP fixture tool is registered) lets the delegate run
only that scoped operation, and the delegate cannot delegate it further. See
`tests/end_to_end/test_mcp_acceptance.py` for the full exercised path.

## Reporting what you find

Open a GitHub issue with the tester bug-report template
(https://github.com/JoshkieChan/Apex-AI/issues/new/choose). Include the
exact commit or tag, your OS, where you stopped, the commands you ran, and
the response body or log lines. Never paste tokens, keys, `.env` contents, or provider credentials into
an issue. Feedback on the authority model itself — where it overlaps tools you
already use, and what you would need to adopt it — is as valuable as bug
reports.
