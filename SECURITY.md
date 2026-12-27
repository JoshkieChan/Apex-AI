# Security policy

Apex AI is a release candidate (`1.0.0rc6`), not a production deployment. The
operator checklist in [docs/release/v1.0.md](docs/release/v1.0.md) remains
open, and the supported topology is one API process and one worker.

## Supported versions

Only the latest release candidate (`1.0.0rc6`) receives security fixes.
Earlier release candidates (`1.0.0rc1`–`1.0.0rc5`) are not supported.
There is no general-availability or production support claim for any
version in this repository.

## Development authentication is local-only

`APEX_DEV_AUTH_ENABLED`, `APEX_DEV_TOKEN_ISSUANCE`, the development key pair,
and the seeded development principals exist so you can evaluate Apex on your
own machine. Production startup refuses development signing, but that is not a
substitute for operator care:

- Never expose an API running with development auth beyond loopback
  (`127.0.0.1`). Anyone who can reach it and knows your bootstrap value can
  mint tokens for the seeded development principals — and only those
  principals; the issuer does not mint for arbitrary subjects.
- Use a generated bootstrap value of at least 24 characters (the demo script
  generates one; the development guide shows the command for manual setup).
  Empty, short, and known placeholder values such as `change-me`
  are rejected. Treat the value like a local password: never commit or share
  it. In the web UI it is held in memory only for the tab session (never written to storage; **Forget bootstrap** clears it);
  if you pasted a token instead, forgot it, or reloaded the tab, re-enter
  it for checks that mint for another principal (approver, restricted).
- The development PostgreSQL Compose file publishes PostgreSQL on loopback
  (`127.0.0.1:5432`) only. Do not widen that binding; the development
  database password is a local-only value.
- Never commit `.env`, `*.pem` key files, tokens, or provider credentials.
  They are git-ignored; keep it that way.
- The development token issuer is not a production identity provider. A real
  deployment needs production identity (OIDC/JWKS), a production secret
  provider, TLS with a proxy and rate limit in front of the API, and the rest
  of the operator checklist.

## Reporting a vulnerability

Please do not open a public issue for a suspected vulnerability. Use GitHub's
private vulnerability reporting for this repository (Security tab → Report a
vulnerability) if it is enabled; otherwise contact the repository owner
through GitHub without including exploit details in a public place.

Include the exact commit or tag, the affected route or module, and the
smallest reproduction you have. Do not include real tokens, keys, or provider
credentials in a report — describe them instead.

## What Apex does and does not claim

- Default deny: a missing grant is a denial, permission is re-checked at
  execution time, and the requesting principal cannot approve their own
  operation. Approval is a different-principal mechanism, not a four-eyes
  guarantee: it separates principals, and only separates people if different
  people actually hold those principals (in the local demo, one person holds
  them all). An approval binds the exact canonical payload, bindings, and
  operation hash of one planned step; changing any of them needs a new
  approval, and a consumed approval cannot authorize another attempt.
- A grant's `resource_scope` filters delegated calls and approver
  eligibility. Direct calls by the grant holder are not filtered by that
  scope, so do not treat a scoped direct grant as a resource boundary.
- Model output cannot add a capability, skip approval, or mark a verification
  passed.
- Remote side effects are not exactly-once. An uncertain non-idempotent call
  stays uncertain for reconciliation and is not replayed.
- Memory purge does not erase backups or WAL. Deleting request media does not
  erase a provider's copy.
- Live OpenAI, Anthropic, Vault, and OIDC were not called in this candidate's
  tested path; their adapters are covered with mocked transports. Vault
  support is limited to a read-only KV v2 lookup of a `value` field, with the
  Vault token read from an environment variable — no dynamic secrets, lease
  renewal, or rotation, and no live Vault server is provisioned here.
