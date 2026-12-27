"""The demo launcher must prepare a loopback demo without leaking secrets."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType


def _load_demo() -> ModuleType:
    path = Path(__file__).resolve().parents[2] / "scripts" / "apex_demo.py"
    spec = importlib.util.spec_from_file_location("apex_demo", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_rendered_env_is_loopback_demo_with_all_required_keys() -> None:
    demo = _load_demo()
    values = demo.parse_env(demo.render_env("test-mint-value-0123456789abcdef"))
    assert demo.missing_keys(values) == []
    assert values["APEX_ENVIRONMENT"] == "development"
    assert values["APEX_DEV_TOKEN_ISSUANCE"] == "true"
    assert "127.0.0.1:5173" in values["APEX_CORS_ORIGINS"]
    assert values["APEX_MODEL_PROVIDER"] == "mock"


def test_parse_env_ignores_comments_and_reports_missing() -> None:
    demo = _load_demo()
    values = demo.parse_env("# comment\n\nAPEX_DATABASE_URL=sqlite:///./x.db\n")
    assert values == {"APEX_DATABASE_URL": "sqlite:///./x.db"}
    assert "APEX_DEV_TOKEN_BOOTSTRAP" in demo.missing_keys(values)


def _valid_values(demo: ModuleType) -> dict[str, str]:
    return demo.parse_env(demo.render_env("test-mint-value-0123456789abcdef"))


def test_existing_env_shape_is_validated(tmp_path: Path) -> None:
    import pytest

    demo = _load_demo()
    demo.validate_env_values(_valid_values(demo), tmp_path)
    unsafe = [
        {"APEX_ENVIRONMENT": "production"},
        {"APEX_DEV_TOKEN_BOOTSTRAP": "short"},
        {"APEX_DEV_TOKEN_BOOTSTRAP": "placeholder-value-0123456789"},
        {"APEX_DATABASE_URL": "postgresql+psycopg://apex@db.internal/apex"},
        {"APEX_DATABASE_URL": "sqlite+pysqlite:///:memory:"},
        {"APEX_DATABASE_URL": "sqlite+pysqlite:////etc/apex.db"},
        {"APEX_AUTH_PRIVATE_KEY_FILE": "/etc/apex/private.pem"},
        {"APEX_AUTH_PRIVATE_KEY_FILE": "../private.pem"},
        {"APEX_CORS_ORIGINS": "*"},
        {"APEX_CORS_ORIGINS": "https://evil.example"},
        {"APEX_MODEL_PROVIDER": "openai"},
        {"APEX_DEV_AUTH_ENABLED": "false"},
        {"APEX_POSTGRES_HOST": "db.internal"},
        {"APEX_AUTH_PRIVATE_KEY_PEM": "inline"},
        {"APEX_AUTH_ISSUER": "http://localhost.evil.example/issuer"},
    ]
    for override in unsafe:
        values = {**_valid_values(demo), **override}
        with pytest.raises(SystemExit):
            demo.validate_env_values(values, tmp_path)


def test_ensure_env_refuses_duplicates_and_never_overwrites(tmp_path: Path) -> None:
    import pytest

    demo = _load_demo()
    env_path = tmp_path / ".env"
    env_path.write_text(
        demo.render_env("test-mint-value-0123456789abcdef") + "APEX_ENVIRONMENT=production\n",
        encoding="utf-8",
    )
    before = env_path.read_text(encoding="utf-8")
    with pytest.raises(SystemExit):
        demo.ensure_env(tmp_path)
    assert env_path.read_text(encoding="utf-8") == before


def test_partial_key_pair_is_refused_and_existing_key_kept(tmp_path: Path) -> None:
    import pytest

    demo = _load_demo()
    values = _valid_values(demo)
    private = tmp_path / "dev-private.pem"
    private.write_bytes(b"-----BEGIN PRIVATE KEY-----\nexisting\n")
    with pytest.raises(SystemExit, match="partial key pair"):
        demo.ensure_keys(values, tmp_path)
    assert private.read_bytes() == b"-----BEGIN PRIVATE KEY-----\nexisting\n"
    assert not (tmp_path / "dev-public.pem").exists()


def test_generated_key_pair_is_not_overwritten(tmp_path: Path) -> None:
    demo = _load_demo()
    values = _valid_values(demo)
    demo.ensure_keys(values, tmp_path)
    private_before = (tmp_path / "dev-private.pem").read_bytes()
    public_before = (tmp_path / "dev-public.pem").read_bytes()
    demo.ensure_keys(values, tmp_path)
    assert (tmp_path / "dev-private.pem").read_bytes() == private_before
    assert (tmp_path / "dev-public.pem").read_bytes() == public_before


def test_subprocess_env_scrubs_inherited_apex_and_provider_settings() -> None:
    demo = _load_demo()
    values = _valid_values(demo)
    env = demo.subprocess_env(
        values,
        {
            "PATH": "/usr/bin",
            "APEX_ENVIRONMENT": "production",
            "APEX_POSTGRES_HOST": "db.internal",
            "OPENAI_API_KEY": "inherited",
            "ANTHROPIC_API_KEY": "inherited",
        },
    )
    assert env["PATH"] == "/usr/bin"
    assert env["APEX_ENVIRONMENT"] == "development"
    assert "APEX_POSTGRES_HOST" not in env
    assert "OPENAI_API_KEY" not in env
    assert "ANTHROPIC_API_KEY" not in env


def test_demo_never_prints_a_token() -> None:
    """Demo output must be screenshot-safe: issuance is verified, not printed."""
    source = (Path(__file__).resolve().parents[2] / "scripts" / "apex_demo.py").read_text(
        encoding="utf-8"
    )
    assert "print(token)" not in source
    assert "safe to screenshot" in source
    assert "127.0.0.1:5173" in source
