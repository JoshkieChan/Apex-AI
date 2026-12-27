"""RC6 audit regression tests (security, memory, governance templates)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session
from tests.conftest import EXPORT, auth

from apex.config import Settings
from apex.errors import DomainError
from apex.netpolicy import validate_remote_url
from apex.persistence.models import DeviceRecord, MemoryRecord, PermissionGrant, Principal
from apex.runtime_ids import new_id
from apex.secrets import validate_secret_reference

ROOT = Path(__file__).resolve().parents[2]


def _principal(session: Session, subject: str) -> Principal:
    row = session.query(Principal).filter_by(external_key=subject).one()
    return row


# --- H1 secret-reference allowlist -------------------------------------


@pytest.mark.parametrize(
    "reference",
    [
        "env:APEX_MCP_TOKEN",
        "file:MCP_TOKEN",
        "vault:apex/mcp/token",
        "vault:apex/mcp/team/server-1",
    ],
)
def test_secret_reference_allowlist_accepts_mcp_scoped(reference: str) -> None:
    validate_secret_reference(reference)


@pytest.mark.parametrize(
    "reference",
    [
        "env:MCP_TOKEN",
        "env:DATABASE_URL",
        "env:APEX_MCP_DATABASE_URL",
        "env:APEX_MCP_OPENAI_API_KEY",
        "env:APEX_MCP_BOOTSTRAP_TOKEN",
        "env:APEX_MCP_VAULT_TOKEN",
        "file:DATABASE_PASSWORD",
        "file:MCP_PRIVATE_KEY",
        "vault:mcp",
        "vault:apex/other/token",
        "vault:apex/mcp/../secret",
        "plain-secret-value",
    ],
)
def test_secret_reference_allowlist_rejects_process_credentials(reference: str) -> None:
    with pytest.raises(DomainError):
        validate_secret_reference(reference)


# --- H2/H3/L1 egress ----------------------------------------------------


def test_cgnat_and_special_ranges_are_not_global(settings: Settings) -> None:
    for url in (
        "https://100.64.1.2/mcp",
        "https://192.0.2.10/mcp",
        "https://198.51.100.7/mcp",
        "https://[::ffff:100.64.1.2]/mcp",
    ):
        with pytest.raises(DomainError):
            validate_remote_url(url, settings, allow_local_fixture=False)


@pytest.mark.parametrize(
    "url",
    ["https://example.com:99999/mcp", "https://[::1/mcp", "https://exa mple.com/mcp"],
)
def test_invalid_url_is_domain_error_not_value_error(settings: Settings, url: str) -> None:
    with pytest.raises(DomainError) as caught:
        validate_remote_url(url, settings, allow_local_fixture=False)
    assert caught.value.code == "endpoint_rejected"


def test_invalid_mcp_url_returns_400(client: TestClient) -> None:
    response = client.post(
        "/v1/mcp/servers",
        headers=auth("dev-registrar"),
        json={
            "server_key": "bad",
            "display_name": "Bad",
            "transport": "http",
            "endpoint": "https://example.com:99999/mcp",
        },
    )
    assert response.status_code == 400, response.text


def test_fetch_bounded_streams_and_caps(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from apex import netpolicy

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 4096)

    monkeypatch.setattr(
        netpolicy,
        "_PinnedTransport",
        lambda **kwargs: httpx.MockTransport(handler),
    )
    settings = Settings(_env_file=None, environment="test", database_url="sqlite+pysqlite://")
    with pytest.raises(DomainError):
        netpolicy.fetch_bounded(
            "https://example.com/jwks",
            settings,
            allow_local_fixture=False,
            timeout_seconds=5,
            max_bytes=1024,
            resolver=lambda host, port: ["93.184.216.34"],
        )


# --- M9 config bounds ---------------------------------------------------


@pytest.mark.parametrize(
    "overrides",
    [
        {"lease_seconds": 1},
        {"lease_seconds": 99999},
        {"approval_ttl_hours": 0},
        {"max_task_attempts": 0},
        {"mcp_timeout_seconds": 0},
        {"mcp_max_bytes": 10},
        {"auth_jwks_max_bytes": 10},
        {"log_level": "VERBOSE"},
        {"instance_id": "x" * 65},
    ],
)
def test_config_bounds_reject_out_of_range(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="test", **overrides)  # type: ignore[arg-type]


# --- MCP admin owner checks / 409 / omitted / revoke siblings -----------


def _fixture_tools(client: TestClient, principal: str = "dev-registrar") -> list[dict]:
    created = client.post(
        "/v1/mcp/servers",
        headers=auth(principal),
        json={"server_key": "fixture", "display_name": "Fixture", "transport": "inprocess"},
    )
    assert created.status_code == 200, created.text
    discovered = client.post("/v1/mcp/servers/fixture/discover", headers=auth(principal))
    assert discovered.status_code == 200, discovered.text
    return discovered.json()["tools"]


def test_mcp_admin_is_owner_scoped(client: TestClient, session: Session) -> None:
    tools = _fixture_tools(client)
    # A second registrar-role principal does not exist in the seed, so grant
    # dev-approver the registrar permission and verify owner scoping anyway.
    approver = _principal(session, "dev-approver")
    session.add(
        PermissionGrant(
            id=new_id(),
            principal_id=approver.id,
            permission_key="capability.register",
            effect="allow",
            created_at=datetime.now(UTC),
        )
    )
    session.commit()
    listed = client.get("/v1/mcp/tools", headers=auth("dev-approver"))
    assert listed.status_code == 200
    assert listed.json()["tools"] == []
    lookup = next(tool for tool in tools if tool["tool_name"] == "records_lookup")
    denied = client.post(
        f"/v1/mcp/tools/{lookup['id']}/register",
        headers=auth("dev-approver"),
        json={
            "risk": "low",
            "permission_key": "records.lookup",
            "verification_kind": "records.lookup",
        },
    )
    assert denied.status_code == 404, denied.text
    discover_denied = client.post("/v1/mcp/servers/fixture/discover", headers=auth("dev-approver"))
    assert discover_denied.status_code == 404, discover_denied.text


def test_mcp_server_mismatch_is_409(client: TestClient) -> None:
    body = {
        "server_key": "remote-a",
        "display_name": "Remote",
        "transport": "http",
        "endpoint": "https://8.8.8.8/mcp",
        "credential_ref": "env:APEX_MCP_TOKEN",
    }
    first = client.post("/v1/mcp/servers", headers=auth("dev-registrar"), json=body)
    assert first.status_code == 200, first.text
    again = client.post("/v1/mcp/servers", headers=auth("dev-registrar"), json=body)
    assert again.status_code == 200, again.text
    changed = client.post(
        "/v1/mcp/servers",
        headers=auth("dev-registrar"),
        json={**body, "endpoint": "https://1.1.1.1/mcp"},
    )
    assert changed.status_code == 409, changed.text


def test_omitted_tool_disabled_and_revoke_quiesces_siblings(
    client: TestClient, session: Session
) -> None:
    from apex.mcp.registration import McpRegistrationService

    tools = _fixture_tools(client)
    for tool in tools:
        risk = "low" if tool["tool_name"] == "records_lookup" else "high"
        permission = "records.lookup" if tool["tool_name"] == "records_lookup" else "records.update"
        kind = "records.lookup" if tool["tool_name"] == "records_lookup" else "records.update"
        registered = client.post(
            f"/v1/mcp/tools/{tool['id']}/register",
            headers=auth("dev-registrar"),
            json={"risk": risk, "permission_key": permission, "verification_kind": kind},
        )
        assert registered.status_code == 200, registered.text
    registrar = _principal(session, "dev-registrar")
    service = McpRegistrationService(session, client.app.state.registry, client.app.state.settings)
    lookup_schema = next(t for t in tools if t["tool_name"] == "records_lookup")
    from apex.persistence.models import McpToolRecord

    stored = session.get(McpToolRecord, lookup_schema["id"])
    assert stored is not None
    # Rediscovery that omits records_update disables it.
    service.discover(
        "fixture",
        [
            {
                "name": "records_lookup",
                "description": stored.description,
                "input_schema": dict(stored.input_schema),
            }
        ],
        datetime.now(UTC),
        actor_id=registrar.id,
    )
    session.commit()
    session.expire_all()
    rows = {row.tool_name: row for row in session.query(McpToolRecord).all()}
    assert rows["records_lookup"].registration_state == "registered"
    assert rows["records_update"].registration_state == "disabled"
    assert rows["records_update"].available is False
    # Revoking the remaining tool quiesces every sibling.
    service.revoke(actor_id=registrar.id, tool_id=rows["records_lookup"].id, now=datetime.now(UTC))
    session.commit()
    session.expire_all()
    rows = {row.tool_name: row for row in session.query(McpToolRecord).all()}
    assert all(row.registration_state == "revoked" for row in rows.values())
    assert all(row.available is False for row in rows.values())


# --- Pairing consume/expiry ---------------------------------------------


def test_pairing_code_expires(client: TestClient, session: Session) -> None:
    created = client.post(
        "/v1/connections",
        headers=auth("dev-registrar"),
        json={
            "connection_key": "expiry-device",
            "display_name": "Expiry device",
            "kind": "device",
            "endpoint": "apex-device://reference",
        },
    )
    assert created.status_code == 200, created.text
    device_id = created.json()["device_id"]
    code = created.json()["pairing_code"]
    device = session.get(DeviceRecord, device_id)
    assert device is not None and device.pairing_expires_at is not None
    device.pairing_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    session.commit()
    expired = client.post(
        f"/v1/devices/{device_id}/pair",
        headers=auth("dev-registrar"),
        json={"pairing_code": code},
    )
    assert expired.status_code == 403, expired.text


# --- Scoped approver read + CORS ----------------------------------------


def test_scoped_approver_cannot_read_out_of_scope_approval(
    client: TestClient, session: Session
) -> None:
    created = client.post("/v1/tasks", headers=auth(), json={"request": EXPORT})
    assert created.status_code == 201, created.text
    approval_id = created.json()["approvals"][0]["id"]
    # dev-restricted has no approve grant; give it a scoped one for a
    # different permission so it can approve something, but not this.
    restricted = _principal(session, "dev-restricted")
    session.add(
        PermissionGrant(
            id=new_id(),
            principal_id=restricted.id,
            permission_key="authority.approve",
            effect="allow",
            resource_scope="records.lookup",
            created_at=datetime.now(UTC),
        )
    )
    session.commit()
    denied = client.get(f"/v1/approvals/{approval_id}", headers=auth("dev-restricted"))
    assert denied.status_code == 404, denied.text
    allowed = client.get(f"/v1/approvals/{approval_id}", headers=auth("dev-approver"))
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["operation_hash"]


def test_cors_allows_patch_and_delete(settings: Settings, engine: object) -> None:
    from apex.api.app import create_app

    configured = settings.model_copy(update={"cors_origins": "http://127.0.0.1:5173"})
    app = create_app(settings=configured, engine=engine)  # type: ignore[arg-type]
    with TestClient(app) as cors_client:
        response = cors_client.options(
            "/v1/memory",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "PATCH",
            },
        )
    assert response.status_code == 200, response.text
    assert "PATCH" in response.headers.get("access-control-allow-methods", "")
    assert "DELETE" in response.headers.get("access-control-allow-methods", "")


# --- Memory forget/purge terminal ---------------------------------------


def test_forget_includes_superseded_and_purge_removes_terminal(
    client: TestClient, session: Session
) -> None:
    created = client.post(
        "/v1/memory",
        headers=auth(),
        json={
            "content": "Remember the alpha note",
            "scope_type": "personal",
            "category": "fact",
            "source_type": "user",
            "source_id": "note",
            "confirmed": True,
        },
    )
    assert created.status_code in {200, 201}, created.text
    memory_id = created.json()["id"]
    record = session.get(MemoryRecord, memory_id)
    assert record is not None
    record.lifecycle = "superseded"
    record.updated_at = datetime.now(UTC) - timedelta(days=30)
    session.commit()
    forgotten = client.post(
        "/v1/memory/forget",
        headers=auth(),
        json={"scope_type": "personal"},
    )
    assert forgotten.status_code == 200, forgotten.text
    assert forgotten.json()["deleted"] >= 1
    session.expire_all()
    record = session.get(MemoryRecord, memory_id)
    assert record is not None and record.lifecycle == "deleted"


# --- Governance templates ------------------------------------------------


def test_issue_template_frontmatter_is_valid_yaml() -> None:
    """Parse the issue-template frontmatter with a strict YAML subset.

    PyYAML is not a project dependency and no lockfile update is possible
    here, so this rejects the exact failure class that shipped in rc5:
    unbalanced quotes and an unquoted ``[rc5]`` flow-sequence title.
    """
    text = (ROOT / ".github/ISSUE_TEMPLATE/tester-bug-report.md").read_text()
    assert text.startswith("---\n")
    frontmatter = text.split("---\n", 2)[1]
    parsed: dict[str, str] = {}
    for line in frontmatter.splitlines():
        if not line.strip():
            continue
        key, separator, value = line.partition(":")
        assert separator and key.strip() and not key.startswith(" "), line
        value = value.strip()
        if value.startswith('"') or value.endswith('"'):
            assert len(value) >= 2 and value.startswith('"') and value.endswith('"'), line
            value = value[1:-1]
        else:
            assert not value.startswith("["), f"unquoted flow sequence: {line}"
            assert '"' not in value, line
        parsed[key.strip()] = value
    assert parsed["title"] == "[rc6] "
    assert "rc6" in parsed["about"]


def test_concurrent_pairing_exactly_one_wins(settings: Settings, tmp_path: Path) -> None:
    """Codex PR #10: concurrent pairing must consume the code exactly once."""
    import threading

    from sqlalchemy.exc import OperationalError

    from apex.api.app import create_app
    from apex.connectors.service import ConnectionService
    from apex.persistence.models import Base
    from apex.persistence.session import create_db_engine, create_session_factory

    engine = create_db_engine(f"sqlite+pysqlite:///{tmp_path / 'race.db'}")
    Base.metadata.create_all(engine)
    client = TestClient(create_app(settings=settings, engine=engine))
    client.__enter__()

    created = client.post(
        "/v1/connections",
        headers=auth("dev-registrar"),
        json={
            "connection_key": "race-device",
            "display_name": "Race device",
            "kind": "device",
            "endpoint": "apex-device://reference",
        },
    )
    assert created.status_code == 200, created.text
    device_id = created.json()["device_id"]
    code = created.json()["pairing_code"]
    factory = create_session_factory(engine)  # type: ignore[arg-type]
    barrier = threading.Barrier(4)
    outcomes: list[str] = []
    lock = threading.Lock()

    def attempt() -> None:
        db = factory()
        try:
            service = ConnectionService(db, client.app.state.registry, client.app.state.settings)
            owner = _principal(db, "dev-registrar")
            barrier.wait(timeout=10)
            try:
                service.pair(
                    actor_id=owner.id,
                    device_id=device_id,
                    pairing_code=code,
                    now=datetime.now(UTC),
                )
                db.commit()
                outcome = "paired"
            except DomainError as error:
                db.rollback()
                outcome = error.code
            except OperationalError:
                db.rollback()
                outcome = "locked"
            with lock:
                outcomes.append(outcome)
        finally:
            db.close()

    threads = [threading.Thread(target=attempt) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert outcomes.count("paired") == 1, outcomes
    assert all(o in {"pairing_rejected", "locked"} for o in outcomes if o != "paired")
    # Code cannot be reused after the race.
    reuse = client.post(
        f"/v1/devices/{device_id}/pair",
        headers=auth("dev-registrar"),
        json={"pairing_code": code},
    )
    assert reuse.status_code == 403, reuse.text
