"""Development token issuance is local, explicit, and absent from production."""

from __future__ import annotations

import logging
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from tests.support_auth import AUDIENCE, ISSUER, PRIVATE_PEM, PUBLIC_PEM

from apex.api.app import create_app
from apex.clock import utcnow
from apex.config import Settings, assert_runtime_is_allowed
from apex.persistence.models import Principal
from apex.persistence.session import create_session_factory
from apex.runtime_ids import new_id


def test_issuance_requires_a_local_bootstrap(engine: Engine) -> None:
    application = create_app(settings=_settings(dev_token_issuance=True), engine=engine)
    with TestClient(application) as local:
        missing = local.post("/v1/dev/tokens", json={"subject": "dev-user"})
        assert missing.status_code == 404
        minted = local.post(
            "/v1/dev/tokens",
            headers={"X-Apex-Dev-Bootstrap": "test-mint-value-0123456789abcdef"},
            json={"subject": "dev-user"},
        )
        assert minted.status_code == 200
        assert minted.json()["token_type"] == "Bearer"
        assert minted.json()["access_token"]

    remote = TestClient(application, client=("10.2.3.4", 5000))
    rejected = remote.post(
        "/v1/dev/tokens",
        headers={
            "X-Apex-Dev-Bootstrap": "test-mint-value-0123456789abcdef",
            "X-Forwarded-For": "127.0.0.1",
        },
        json={"subject": "dev-user"},
    )
    assert rejected.status_code == 404
    forwarded = TestClient(application, client=("10.2.3.4", 5000))
    via = forwarded.post(
        "/v1/dev/tokens",
        headers={
            "X-Apex-Dev-Bootstrap": "test-mint-value-0123456789abcdef",
            "Via": "1.1 shared-proxy",
        },
        json={"subject": "dev-user"},
    )
    assert via.status_code == 404


def test_loopback_with_a_proxy_header_cannot_mint(engine: Engine) -> None:
    application = create_app(settings=_settings(dev_token_issuance=True), engine=engine)
    with TestClient(application, client=("127.0.0.1", 9)) as local:
        response = local.post(
            "/v1/dev/tokens",
            headers={
                "X-Apex-Dev-Bootstrap": "test-mint-value-0123456789abcdef",
                "X-Forwarded-For": "127.0.0.1",
            },
            json={"subject": "dev-user"},
        )
    assert response.status_code == 404


def test_issuance_is_off_unless_explicitly_enabled(engine: Engine) -> None:
    application = create_app(settings=_settings(dev_token_issuance=False), engine=engine)
    with TestClient(application) as local:
        response = local.post(
            "/v1/dev/tokens",
            headers={"X-Apex-Dev-Bootstrap": "test-mint-value-0123456789abcdef"},
            json={"subject": "dev-user"},
        )
    assert response.status_code == 404


def test_production_rejects_issuance_configuration(engine: Engine) -> None:
    try:
        create_app(
            settings=_settings(
                environment="production",
                dev_auth_enabled=False,
                seed_dev_principals=False,
                auth_private_key_pem="",
                dev_token_issuance=True,
            ),
            engine=engine,
        )
    except RuntimeError as exc:
        assert "issuance" in str(exc)
    else:
        raise AssertionError("production accepted development token issuance")


def test_invalid_signing_configuration_fails_closed(engine: Engine) -> None:
    application = create_app(
        settings=_settings(dev_token_issuance=True, auth_private_key_pem=""),
        engine=engine,
    )
    with TestClient(application) as local:
        response = local.post(
            "/v1/dev/tokens",
            headers={"X-Apex-Dev-Bootstrap": "test-mint-value-0123456789abcdef"},
            json={"subject": "dev-user"},
        )
    assert response.status_code == 401
    assert response.json()["error"] == "authentication_not_configured"


def test_mint_allowlist_is_only_the_five_seeded_principals(engine: Engine) -> None:
    application = create_app(settings=_settings(dev_token_issuance=True), engine=engine)
    factory = create_session_factory(engine)
    with factory() as session:
        session.add(
            Principal(
                id=new_id(),
                external_key="custom-user",
                display_name="Custom",
                kind="user",
                created_at=utcnow(),
            )
        )
        session.commit()
    headers = {"X-Apex-Dev-Bootstrap": "test-mint-value-0123456789abcdef"}
    with TestClient(application) as local:
        for subject in (
            "dev-user",
            "dev-restricted",
            "dev-approver",
            "dev-registrar",
            "dev-denied",
        ):
            minted = local.post("/v1/dev/tokens", headers=headers, json={"subject": subject})
            assert minted.status_code == 200, subject
        for subject in ("custom-user", "nobody"):
            rejected = local.post("/v1/dev/tokens", headers=headers, json={"subject": subject})
            assert rejected.status_code == 401, subject
            assert rejected.json()["error"] == "unknown_principal"


def test_mint_is_throttled_and_audited_by_subject_only(engine: Engine) -> None:
    application = create_app(settings=_settings(dev_token_issuance=True), engine=engine)
    headers = {"X-Apex-Dev-Bootstrap": "test-mint-value-0123456789abcdef"}
    records: list[logging.LogRecord] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    logger = logging.getLogger("apex.api.admin")
    handler = Capture()
    logger.addHandler(handler)
    try:
        with TestClient(application) as local:
            minted = local.post("/v1/dev/tokens", headers=headers, json={"subject": "dev-denied"})
            assert minted.status_code == 200
            token = minted.json()["access_token"]
            statuses = [
                local.post(
                    "/v1/dev/tokens", headers=headers, json={"subject": "dev-denied"}
                ).status_code
                for _ in range(30)
            ]
    finally:
        logger.removeHandler(handler)
    assert statuses[-1] == 429
    messages = [record.getMessage() for record in records]
    assert any("dev token minted subject=dev-denied" in message for message in messages)
    assert all("test-mint-value" not in message for message in messages)
    assert all(token not in message for message in messages)


@pytest.mark.parametrize(
    "bootstrap",
    ["", "short", "x" * 23, "placeholder-value-0123456789", "local-bootstrap-value-0123456"],
)
def test_weak_bootstrap_is_refused_when_issuance_enabled(bootstrap: str) -> None:
    with pytest.raises(RuntimeError, match="24 characters"):
        assert_runtime_is_allowed(_settings(dev_token_issuance=True, dev_token_bootstrap=bootstrap))


def test_strong_bootstrap_and_loopback_cors_are_allowed() -> None:
    assert_runtime_is_allowed(
        _settings(
            dev_token_issuance=True,
            cors_origins="http://127.0.0.1:5173,http://localhost:5173",
        )
    )


@pytest.mark.parametrize("cors", ["*", "http://127.0.0.1:5173,*"])
def test_wildcard_cors_is_refused_when_issuance_enabled(cors: str) -> None:
    with pytest.raises(RuntimeError, match="CORS"):
        assert_runtime_is_allowed(_settings(dev_token_issuance=True, cors_origins=cors))


def test_production_vault_requires_https() -> None:
    with pytest.raises(RuntimeError, match="Vault"):
        assert_runtime_is_allowed(
            Settings(
                _env_file=None,
                environment="production",
                secret_provider="vault",
                vault_addr="http://vault.internal:8200",
            )
        )
    assert_runtime_is_allowed(
        Settings(
            _env_file=None,
            environment="production",
            secret_provider="vault",
            vault_addr="https://vault.internal:8200",
        )
    )


def test_default_instance_id_is_unique_per_process() -> None:
    first = Settings(_env_file=None)
    second = Settings(_env_file=None)
    assert first.instance_id != "local"
    assert first.instance_id == second.instance_id
    env = {key: value for key, value in os.environ.items() if not key.startswith("APEX_")}
    other = subprocess.run(
        [
            sys.executable,
            "-c",
            "from apex.config import Settings; print(Settings(_env_file=None).instance_id)",
        ],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    ).stdout.strip()
    assert other != first.instance_id
    with pytest.raises(RuntimeError, match="INSTANCE"):
        assert_runtime_is_allowed(Settings(_env_file=None, instance_id=""))


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "_env_file": None,
        "environment": "test",
        "dev_auth_enabled": True,
        "dev_token_issuance": False,
        "dev_token_bootstrap": "test-mint-value-0123456789abcdef",
        "auth_issuer": ISSUER,
        "auth_audience": AUDIENCE,
        "auth_public_key_pem": PUBLIC_PEM,
        "auth_private_key_pem": PRIVATE_PEM,
        "seed_dev_principals": True,
        "database_url": "sqlite+pysqlite:///:memory:",
        "model_provider": "mock",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]
