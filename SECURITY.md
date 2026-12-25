# Security policy

Apex AI is a release candidate (`1.0.0rc1`), not a production deployment. The
operator checklist in [docs/release/v1.0.md](docs/release/v1.0.md) remains
open, and the supported topology is one API process and one worker.

## Development authentication is local-only

`APEX_DEV_AUTH_ENABLED`, `APEX_DEV_TOKEN_ISSUANCE`, the development key pair,
and the seeded development principals exist so you can evaluate Apex on your
own machine. Production startup refuses development signing, but that is not a
substitute for operator care:

- Never expose an API running with development auth beyond loopback
  (`127.0.0.1`). Anyone who can reach it and knows your bootstrap value can
  mint tokens for the seeded principals.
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
  operation.
- Model output cannot add a capability, skip approval, or mark a verification
  passed.
- Remote side effects are not exactly-once. An uncertain non-idempotent call
  stays uncertain for reconciliation and is not replayed.
- Memory purge does not erase backups or WAL. Deleting request media does not
  erase a provider's copy.
- Live OpenAI, Anthropic, Vault, and OIDC were not called in this candidate's
  tested path; their adapters are covered with mocked transports.
