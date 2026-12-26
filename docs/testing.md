# Tester guide: v1.0.0rc3

Apex AI is a provider-independent intelligence and execution runtime. A request
becomes a typed intent, a plan limited to registered capabilities, an authority
decision, a controlled execution, and an independent verification. Model output
cannot add a capability, skip approval, or mark a check passed. The default is
deny.

Prerequisites: Python 3.12 and [uv](https://docs.astral.sh/uv/); Node.js
only for the web UI, which runs in a second terminal while the API runs.

This guide is for evaluating the `1.0.0rc3` release candidate locally. Follow
the [development guide](development.md) first — the SQLite quickstart needs no
Docker — then run the four scenarios below. They use only task phrasings the
local interpreter accepts; anything outside that list completes as a
clarification and does not execute.

## Honest scope of this candidate

- The default model provider is `mock`, a deterministic fixture. It does not
  measure model quality.
- OpenAI and Anthropic adapters exist and are tested with mocked HTTP. Live
  provider calls are unverified in this candidate.
- Limited in this candidate: remote MCP (explicitly registered Streamable HTTP
  servers only), multimodal input, Vault and OIDC (mocked clients), and
  backup/restore (disposable dump/restore is tested; operator backups are not
  taken by the app).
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

Seeded grants: `dev-user` may run `text.analyze` and `records.lookup`, and
needs approval for `records.export` and `records.update`. `dev-restricted`
has no grants. `dev-approver` may approve and grant. Development auth is
local-only; never expose this API beyond loopback with it enabled. Tokens
expire in 1 hour — re-run the minting block above when auth errors start.

Prefer clicking to curling? The same `$USER` token goes into the web UI
(second terminal: `cd web && npm install && npm run dev`), or use the UI's
**Get local dev token** helper with the bootstrap value from your `.env`.
Then run the **2. See authority decide** panel — the same four scenarios as
guided checks with plain-language result cards. Note the chat box below the
panel is only the interaction surface: mock replies there do not show grant
decisions, so a restricted principal can still get a chat reply while the
authority panel correctly denies its task. The four scenarios below are the
2-minute aha: allowed-and-verified, default deny, approval by a different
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

Expect the task to complete with both executions passed. The approval is bound
to the capability, operation hash, and payload; changing the operation needs a
new approval.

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

Open a GitHub issue with the tester bug-report template. Include the exact
commit or tag, your OS, the commands you ran, and the response body or log
lines. Never paste tokens, keys, `.env` contents, or provider credentials into
an issue. Feedback on the authority model itself — where it overlaps tools you
already use, and what you would need to adopt it — is as valuable as bug
reports.
