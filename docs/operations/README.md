# Operations and security

The supported shape is one API process, one worker, and PostgreSQL 16. Schema revision `0010_rc6_hardening`. The image runs as `nobody`. Development token issuance is off when `APEX_ENVIRONMENT=production`.

This page points at the existing records. The open release requirements live only in the [v1.0 checklist](../release/v1.0.md).

## Deployment

[Deployment](../architecture/deployment.md) describes the Compose services, loopback binding, lease recovery, and why a second worker is not a supported topology. `infrastructure/docker/compose.deploy.yml` is a local production-mode scaffold. It is not an internet deployment. TLS, a reverse proxy, and an external identity configuration are required before the API is reachable beyond the host.

## Permissions

[Security model](../security/model.md) covers bearer identity, default deny, delegation, approval, separation of duties, and the execution hold. A plan is not a grant. The requesting principal cannot approve their own operation. A logical-agent role is not a grant. `operations.suspend` cannot be delegated.

## Memory

[Data lifecycle](../security/data-lifecycle.md) separates four things that are easy to conflate: governed-memory deletion, derived-context redaction, operational audit retention, and infrastructure copies. Purging a memory removes that memory's content rows and leaves a tombstone. It does not erase task, execution, approval, or goal audit rows, and it does not rewrite backups or WAL.

## Backups and failure

[Backup and restore](backup.md) is the operator procedure. The application does not take the production dump. A disposable test that prints `backup-restore-ok` does not complete encrypted custody.

[Runbooks](runbooks.md) cover a database outage, a failed migration, an uncertain execution, and the execution hold. An uncertain non-idempotent call is not replayed.

## Still open before any production use

These remain unchecked in [docs/release/v1.0.md](../release/v1.0.md):

1. Encrypted backup custody, held by the operator.
2. Production identity and secret-provider settings. The repository does not contain them.
3. A proxy and rate limit in front of the API. The application does not provide one.
4. Live provider or connector validation with authorized credentials. CI uses mocks and the in-process fixtures.
5. An explicit choice to publish or deploy. This candidate does not make that choice.

Version `1.0.0rc6` is the release candidate. Merging code into `main` does not deploy it and does not publish a GitHub release.
