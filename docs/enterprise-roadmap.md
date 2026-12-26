# Enterprise roadmap (prioritized, not implemented)

This is a roadmap, not a capability claim. Nothing below is implemented
in `1.0.0rc6` unless `docs/status.md` says so. Items are ordered by
what blocks an enterprise deployment first.

1. **Identity and provisioning** — live OIDC validation against a real
   IdP, SCIM/user provisioning, group-to-grant mapping, key rotation
   drills. Today: configured-issuer JWKS with mocked tests; provisioning
   is operator/external (M3/M8).
2. **Tenancy isolation** — tenant-scoped data, grants, quotas, and audit
   boundaries, with cross-tenant denial tests. Today: one trust domain
   per deployment.
3. **HA and fencing** — multiple API/worker processes with per-instance
   lease fencing for tasks, goals, and interactions, plus a broker or
   equivalent. Today: one API, one worker, sequential goal waves.
4. **Observability and audit export** — metrics, traces with SLOs,
   alerting, and tamper-evident audit export to a SIEM. Today:
   structured logs, `/health`, `/ready`, runbooks.
5. **Supply chain** — signed images, SBOM publication, dependency
   audit in CI, SHA-pinned actions, least-privilege workflow
   permissions, Windows/macOS CI matrix. Today: lockfiles and
   Dependabot; workflow changes need the workflows permission, which
   the automation does not hold, so they are documented here rather
   than applied: set `permissions: contents: read` by default, pin
   actions by commit SHA, add concurrency cancellation, and add the
   Windows/macOS matrix once permission is granted.
6. **Capacity** — load tests, published capacity envelope, backpressure
   and rate limiting in the app. Today: no capacity claim; proxy rate
   limiting is an operator requirement.
7. **Backup/DR drills** — scheduled encrypted backups, restore drills
   on operator data, retention/legal-hold policy. Today: disposable
   dump/restore test only.
8. **Compliance controls** — data-residency, DLP/redaction policy,
   approval policy packs, and evidence collection mapped to a named
   framework, sequenced on named customer demand.
