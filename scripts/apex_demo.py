"""One-command local demo for Apex tester evaluation.

Prepares a loopback-only SQLite demo (``.env`` + dev keys + schema) when they
do not exist yet, starts the API, verifies local ``dev-user`` token issuance
with the bootstrap value, and prints the exact next steps. It never
overwrites an existing ``.env`` or key pair, never prints the bootstrap
value or any token (so demo output is safe to screenshot), and refuses to
run against a production environment setting.

Usage: ``uv run python scripts/apex_demo.py``
Canonical first step: start the web UI, enter the bootstrap value from
``.env`` once (held in memory only), then run the authority checks.
Stop with Ctrl-C.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API_BASE = "http://127.0.0.1:8000"
CORS_ORIGINS = "http://127.0.0.1:5173,http://localhost:5173"
REQUIRED_KEYS = (
    "APEX_DATABASE_URL",
    "APEX_AUTH_PUBLIC_KEY_FILE",
    "APEX_AUTH_PRIVATE_KEY_FILE",
    "APEX_DEV_TOKEN_ISSUANCE",
    "APEX_DEV_TOKEN_BOOTSTRAP",
    "APEX_AUTH_ISSUER",
    "APEX_AUTH_AUDIENCE",
)


def parse_env(text: str) -> dict[str, str]:
    """Parse simple KEY=value lines; comments and blanks are ignored."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def render_env(bootstrap: str) -> str:
    """Render a fresh loopback-only demo .env. Caller supplies the bootstrap."""
    return "\n".join(
        [
            "# Local Apex demo only. Never commit this file or use it in production.",
            "APEX_ENVIRONMENT=development",
            "APEX_DATABASE_URL=sqlite+pysqlite:///./apex.local.db",
            "APEX_AUTH_ISSUER=https://apex.local/issuer",
            "APEX_AUTH_AUDIENCE=apex-api",
            "APEX_AUTH_PUBLIC_KEY_FILE=./dev-public.pem",
            "APEX_AUTH_PRIVATE_KEY_FILE=./dev-private.pem",
            "APEX_DEV_AUTH_ENABLED=true",
            "APEX_SEED_DEV_PRINCIPALS=true",
            "APEX_DEV_TOKEN_ISSUANCE=true",
            f"APEX_DEV_TOKEN_BOOTSTRAP={bootstrap}",
            f"APEX_CORS_ORIGINS={CORS_ORIGINS}",
            "APEX_MODEL_PROVIDER=mock",
            "",
        ]
    )


def missing_keys(values: dict[str, str]) -> list[str]:
    return [key for key in REQUIRED_KEYS if not values.get(key)]


_PLACEHOLDERS = frozenset(
    {
        "apex",
        "bootstrap",
        "change-me",
        "changeme",
        "demo",
        "dev",
        "development",
        "example",
        "local",
        "local-bootstrap",
        "local-bootstrap-value",
        "password",
        "placeholder",
        "replace-me",
        "secret",
        "test",
    }
)
_PLACEHOLDER_MARKERS = (
    "bootstrap",
    "changeme",
    "change-me",
    "example",
    "placeholder",
    "replace-me",
)
_LOOPBACK_ORIGIN = re.compile(r"^http://(127\.0\.0\.1|localhost)(:\d{1,5})?$")
# Settings that would silently redirect the demo away from its loopback shape:
# discrete Postgres parts override the database URL, inline PEMs bypass the
# key files, and an external secret provider is not part of the demo.
_FORBIDDEN_KEYS = (
    "APEX_POSTGRES_HOST",
    "APEX_POSTGRES_PORT",
    "APEX_POSTGRES_USER",
    "APEX_POSTGRES_DB",
    "APEX_POSTGRES_PASSWORD",
    "APEX_AUTH_PUBLIC_KEY_PEM",
    "APEX_AUTH_PRIVATE_KEY_PEM",
    "APEX_AUTH_JWKS_URL",
    "APEX_VAULT_ADDR",
)


def bootstrap_is_weak(value: str) -> bool:
    """True when a bootstrap is short or a known placeholder. Never prints it."""
    candidate = value.strip()
    lowered = candidate.lower()
    if len(candidate) < 24 or lowered in _PLACEHOLDERS:
        return True
    if any(marker in lowered for marker in _PLACEHOLDER_MARKERS):
        return True
    return len(set(candidate)) == 1


def duplicate_keys(text: str) -> list[str]:
    """Keys defined more than once; the later value would silently win."""
    seen: set[str] = set()
    duplicates: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key = stripped.partition("=")[0].strip()
        if key in seen and key not in duplicates:
            duplicates.append(key)
        seen.add(key)
    return duplicates


def _refuse(reason: str) -> None:
    raise SystemExit(
        f"Refusing to run the demo with the existing .env: {reason} "
        "Fix .env, or move it aside and re-run to generate a fresh demo .env."
    )


def _key_path(values: dict[str, str], key: str, root: Path) -> Path:
    raw = values.get(key, "")
    candidate = Path(raw)
    if not raw or candidate.is_absolute():
        _refuse(f"{key} must be a relative path inside the repository.")
    resolved = (root / candidate).resolve()
    if root.resolve() not in resolved.parents:
        _refuse(f"{key} must stay inside the repository.")
    return resolved


def validate_env_values(values: dict[str, str], root: Path = ROOT) -> None:
    """Refuse a pre-existing .env that is not the loopback demo shape.

    Messages name keys only; no configured value is echoed.
    """
    missing = missing_keys(values)
    if missing:
        _refuse("missing demo values: " + ", ".join(missing) + ".")
    if values.get("APEX_ENVIRONMENT") not in {"development", "test"}:
        _refuse("APEX_ENVIRONMENT must be development for the local demo.")
    for key in ("APEX_DEV_AUTH_ENABLED", "APEX_SEED_DEV_PRINCIPALS", "APEX_DEV_TOKEN_ISSUANCE"):
        if values.get(key, "").lower() != "true":
            _refuse(f"{key} must be true for the local demo.")
    if bootstrap_is_weak(values.get("APEX_DEV_TOKEN_BOOTSTRAP", "")):
        _refuse(
            "APEX_DEV_TOKEN_BOOTSTRAP must be at least 24 characters and not a known placeholder."
        )
    database = values.get("APEX_DATABASE_URL", "")
    prefix = next(
        (item for item in ("sqlite+pysqlite:///", "sqlite:///") if database.startswith(item)),
        None,
    )
    db_path = database[len(prefix) :] if prefix else ""
    if (
        prefix is None
        or not db_path
        or db_path.startswith("/")
        or db_path == ":memory:"
        or ".." in Path(db_path).parts
        or "?" in db_path
        or any(char.isspace() for char in db_path)
    ):
        _refuse("APEX_DATABASE_URL must be a relative local SQLite file for the demo.")
    private = _key_path(values, "APEX_AUTH_PRIVATE_KEY_FILE", root)
    public = _key_path(values, "APEX_AUTH_PUBLIC_KEY_FILE", root)
    if private == public:
        _refuse("the public and private key files must be different files.")
    issuer = values.get("APEX_AUTH_ISSUER", "")
    if not re.match(
        r"^(https://[^/\s]+|http://(127\.0\.0\.1|localhost)(:\d{1,5})?)(/\S*)?$", issuer
    ):
        _refuse("APEX_AUTH_ISSUER must use https (or loopback http) for the demo.")
    if any(char.isspace() for char in values.get("APEX_AUTH_AUDIENCE", "")):
        _refuse("APEX_AUTH_AUDIENCE must not contain whitespace.")
    for origin in values.get("APEX_CORS_ORIGINS", "").split(","):
        origin = origin.strip()
        if origin and not _LOOPBACK_ORIGIN.match(origin):
            _refuse("APEX_CORS_ORIGINS may only list loopback origins for the demo.")
    if values.get("APEX_MODEL_PROVIDER", "mock") != "mock":
        _refuse("APEX_MODEL_PROVIDER must be mock for the local demo.")
    for key in _FORBIDDEN_KEYS:
        if values.get(key):
            _refuse(f"{key} is not part of the local demo shape; remove it.")
    if values.get("APEX_SECRET_PROVIDER", "env") != "env":
        _refuse("APEX_SECRET_PROVIDER must be env for the local demo.")
    if values.get("APEX_REQUIRE_EXTERNAL_SECRETS", "false").lower() == "true":
        _refuse("APEX_REQUIRE_EXTERNAL_SECRETS must not be true for the local demo.")


def ensure_env(root: Path = ROOT) -> dict[str, str]:
    env_path = root / ".env"
    if not env_path.exists():
        # Exclusive create: never overwrite a file that appeared meanwhile.
        with env_path.open("x", encoding="utf-8") as handle:
            handle.write(render_env(secrets.token_urlsafe(24)))
        print("Created .env for the local demo (git-ignored; bootstrap not printed).")
    text = env_path.read_text(encoding="utf-8")
    duplicates = duplicate_keys(text)
    if duplicates:
        _refuse("duplicate keys: " + ", ".join(duplicates) + ".")
    values = parse_env(text)
    validate_env_values(values, root)
    if not values.get("APEX_CORS_ORIGINS"):
        print(
            "Note: APEX_CORS_ORIGINS is empty, so the web UI cannot call the API. "
            f"Add APEX_CORS_ORIGINS={CORS_ORIGINS} to .env and restart the API."
        )
    return values


def ensure_keys(values: dict[str, str], root: Path = ROOT) -> None:
    private = _key_path(values, "APEX_AUTH_PRIVATE_KEY_FILE", root)
    public = _key_path(values, "APEX_AUTH_PUBLIC_KEY_FILE", root)
    if private.exists() != public.exists():
        raise SystemExit(
            "Refusing to run the demo with a partial key pair: exactly one of "
            "the configured key files exists. Restore the missing file or move "
            "the existing one aside and re-run; existing keys are never overwritten."
        )
    if private.exists() and public.exists():
        if (
            b"PRIVATE KEY" not in private.read_bytes()[:64]
            or b"PUBLIC KEY" not in (public.read_bytes()[:64])
        ):
            raise SystemExit(
                "Refusing to run the demo: the configured key files do not look "
                "like a PEM private/public pair. Existing keys are never overwritten."
            )
        return
    from cryptography.hazmat.primitives import serialization as s
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private.parent.mkdir(parents=True, exist_ok=True)
    public.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive create both files; remove only the file this run created if
    # the second create fails, so no partial pair is left behind.
    with private.open("xb") as handle:
        handle.write(key.private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption()))
    try:
        with public.open("xb") as handle:
            handle.write(
                key.public_key().public_bytes(s.Encoding.PEM, s.PublicFormat.SubjectPublicKeyInfo)
            )
    except BaseException:
        private.unlink(missing_ok=True)
        raise
    print("Generated a local development RS256 key pair (git-ignored).")


def subprocess_env(
    values: dict[str, str], environ: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Environment for demo subprocesses.

    Inherited APEX_* (and provider) settings are scrubbed so the validated
    .env shape is exactly what runs; a stray APEX_ENVIRONMENT=production or
    APEX_POSTGRES_* in the shell cannot redirect the demo.
    """
    inherited = os.environ if environ is None else environ
    env = {
        key: value
        for key, value in inherited.items()
        if not key.startswith(("APEX_", "OPENAI_", "ANTHROPIC_"))
    }
    env.update({key: value for key, value in values.items() if key.startswith("APEX_")})
    return env


def api_healthy() -> bool:
    try:
        # Fixed loopback URL only.
        with urllib.request.urlopen(f"{API_BASE}/v1/health", timeout=2) as response:  # noqa: S310
            return response.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def mint_token(bootstrap: str, subject: str = "dev-user") -> str:
    request = urllib.request.Request(  # noqa: S310 - fixed loopback URL
        f"{API_BASE}/v1/dev/tokens",
        data=json.dumps({"subject": subject}).encode(),
        headers={
            "Content-Type": "application/json",
            "X-Apex-Dev-Bootstrap": bootstrap,
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
        payload = json.loads(response.read().decode())
    token = payload.get("access_token", "")
    if not token:
        raise SystemExit("The API did not return a token.")
    return str(token)


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True)
    os.chdir(ROOT)
    values = ensure_env()
    ensure_keys(values)
    env = subprocess_env(values)
    subprocess.run(  # noqa: S603 - fixed argv, local demo migration
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        check=True,
        env=env,
        cwd=ROOT,
    )
    process: subprocess.Popen[bytes] | None = None
    if api_healthy():
        # Refuse reuse: an already-running API may belong to another
        # checkout/configuration, and this script's bootstrap/token would
        # not match it. Port 8000 must be free, as the docs state.
        raise SystemExit(
            "An API is already answering on http://127.0.0.1:8000. "
            "Stop that process first; the demo does not reuse a running API "
            "because its configuration and bootstrap value may differ."
        )
    else:
        process = subprocess.Popen(  # noqa: S603 - fixed argv, local demo API
            [sys.executable, "-m", "apex.api.cli"],
            env=env,
            cwd=ROOT,
        )
        for _ in range(60):
            if api_healthy():
                break
            if process.poll() is not None:
                raise SystemExit("The API exited during startup; see its output above.")
            time.sleep(0.5)
        else:
            process.terminate()
            raise SystemExit("The API did not become healthy on http://127.0.0.1:8000.")
    # Verify issuance works end to end, then discard the token: printing it
    # would put a live credential in terminal scrollback and screenshots.
    # The canonical path mints in the UI from the .env bootstrap value.
    mint_token(values["APEX_DEV_TOKEN_BOOTSTRAP"])
    print()
    print("Apex local demo is running. The default provider is a deterministic mock.")
    print()
    print("Canonical next step — the one first path (needs Node.js 22, second terminal):")
    print("  1. Start the web UI:  cd web && npm ci && npm run dev")
    print("  2. Open http://127.0.0.1:5173 (Vite is pinned to that address).")
    print("  3. In '1. Start here', enter the bootstrap value from")
    print("     the APEX_DEV_TOKEN_BOOTSTRAP= line in .env (value not printed here),")
    print("     keep dev-user selected, and click 'Get local dev token'.")
    print("     It is held in memory only for that tab; reload clears it.")
    print("  4. Run '2. See authority decide', including the MCP fixture check.")
    print()
    print("Advanced only (curl/scripts): no token is printed here, so this")
    print("output is safe to screenshot. Mint one yourself with the bootstrap")
    print("value from .env, as in docs/testing.md ('Setup for the scenarios');")
    print("never share or screenshot a minted token or the bootstrap value.")
    print()
    print("Press Ctrl-C to stop the API.")
    try:
        process.wait()
    except KeyboardInterrupt:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
