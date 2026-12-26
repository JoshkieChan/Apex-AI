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
    values = demo.parse_env(demo.render_env("local-bootstrap-value"))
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
