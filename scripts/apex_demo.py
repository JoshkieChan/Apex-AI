"""One-command local demo for Apex tester evaluation.

Prepares a loopback-only SQLite demo (``.env`` + dev keys + schema) when they
do not exist yet, starts the API, mints a ``dev-user`` token with the local
bootstrap value, and prints the exact next steps. It never overwrites an
existing ``.env`` or key pair, never prints the bootstrap value, and refuses
to run against a production environment setting.

Usage: ``uv run python scripts/apex_demo.py``
Stop with Ctrl-C. The printed token expires in 1 hour; run this again (or use
the web UI's "Get local dev token" helper) for a fresh one.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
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


def ensure_env() -> dict[str, str]:
    env_path = ROOT / ".env"
    if not env_path.exists():
        env_path.write_text(render_env(secrets.token_urlsafe(24)), encoding="utf-8")
        print("Created .env for the local demo (git-ignored; bootstrap not printed).")
    values = parse_env(env_path.read_text(encoding="utf-8"))
    if values.get("APEX_ENVIRONMENT") == "production":
        raise SystemExit("Refusing to run the demo against APEX_ENVIRONMENT=production.")
    missing = missing_keys(values)
    if missing:
        raise SystemExit(
            "Your existing .env is missing demo values: "
            + ", ".join(missing)
            + ". Add them per docs/development.md, or move .env aside and re-run."
        )
    if values.get("APEX_DEV_TOKEN_ISSUANCE", "").lower() != "true":
        raise SystemExit("Set APEX_DEV_TOKEN_ISSUANCE=true in .env for the local demo.")
    if not values.get("APEX_CORS_ORIGINS"):
        print(
            "Note: APEX_CORS_ORIGINS is empty, so the web UI cannot call the API. "
            f"Add APEX_CORS_ORIGINS={CORS_ORIGINS} to .env and restart the API."
        )
    return values


def ensure_keys(values: dict[str, str]) -> None:
    private = ROOT / values["APEX_AUTH_PRIVATE_KEY_FILE"]
    public = ROOT / values["APEX_AUTH_PUBLIC_KEY_FILE"]
    if private.exists() and public.exists():
        return
    from cryptography.hazmat.primitives import serialization as s
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private.write_bytes(key.private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption()))
    public.write_bytes(
        key.public_key().public_bytes(s.Encoding.PEM, s.PublicFormat.SubjectPublicKeyInfo)
    )
    print("Generated a local development RS256 key pair (git-ignored).")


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
    env = {**os.environ, "APEX_DATABASE_URL": values["APEX_DATABASE_URL"]}
    subprocess.run(  # noqa: S603 - fixed argv, local demo migration
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        check=True,
        env=env,
        cwd=ROOT,
    )
    process: subprocess.Popen[bytes] | None = None
    if api_healthy():
        print("API already running on http://127.0.0.1:8000; reusing it.")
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
    token = mint_token(values["APEX_DEV_TOKEN_BOOTSTRAP"])
    print()
    print("Apex local demo is running. The default provider is a deterministic mock.")
    print()
    print("Your dev-user bearer token (expires in 1 hour; local only, do not share):")
    print(token)
    print()
    print("See it work (needs Node.js for the web UI, in a second terminal):")
    print("  1. Web UI:  cd web && npm install && npm run dev")
    print("     Open the printed URL and paste the token into 'Bearer token'.")
    print("     Then run '2. See authority decide': allowed+verified, approval,")
    print("     and delegation as dev-user; switch to dev-restricted for denial.")
    print("     The UI helper and tester guide need the bootstrap value: it is the")
    print("     APEX_DEV_TOKEN_BOOTSTRAP= line in .env (value not printed here).")
    print("  2. The same 2-minute aha via curl: follow docs/testing.md.")
    print("     Its BOOTSTRAP= line takes that same .env value.")
    print()
    if process is None:
        print("The API was already running, so this script will not stop it.")
        return 0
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
