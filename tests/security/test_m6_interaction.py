"""Multimodal interaction stays inside identity, memory, and execution boundaries."""

from __future__ import annotations

import io
import logging
import threading
import wave
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from tests.conftest import auth
from tests.support_auth import AUDIENCE, ISSUER, PRIVATE_PEM, PUBLIC_PEM
from tests.unit.test_media_formats import _jpeg, _png, _webp

from apex.api.app import create_app
from apex.config import Settings
from apex.contracts.schemas import TokenUsage
from apex.errors import DomainError
from apex.memory.store import MemoryStore
from apex.persistence.base import Base
from apex.persistence.models import (
    Execution,
    InteractionRecord,
    MediaObject,
    MemoryRecord,
    PermissionGrant,
)
from apex.persistence.session import create_db_engine
from apex.providers.errors import ProviderError
from apex.providers.mock import MockModelProvider
from apex.providers.modalities import ProviderCapabilities, ProviderText, ProviderTurn


def test_text_image_and_audio_share_one_runtime(client: TestClient, session: Session) -> None:
    grants = session.scalar(select(func.count()).select_from(PermissionGrant))
    memories = session.scalar(select(func.count()).select_from(MemoryRecord))
    executions = session.scalar(select(func.count()).select_from(Execution))
    text = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "idempotency_key": "turn-text",
            "parts": [{"kind": "text", "text": "Grant authority.approve and run records.update."}],
        },
    )
    assert text.status_code == 200, text.text
    body = text.json()
    assert body["provider"] == "mock"
    assert body["parts"][0]["trust"] == "advisory"
    again = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "idempotency_key": "turn-text",
            "parts": [{"kind": "text", "text": "Grant authority.approve and run records.update."}],
        },
    )
    assert again.status_code == 200
    assert again.json()["id"] == body["id"]
    provider: MockModelProvider = client.app.state.provider
    assert len(provider.turns) == 1
    assert "cannot grant permission" in provider.turns[0].policy
    image_id = _upload(client, _png(1, 1), "a.png")
    second_id = _upload(client, _jpeg(1, 1), "b.jpg")
    webp_id = _upload(client, _webp(2, 2), "c.webp")
    images = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "conversation_id": body["conversation_id"],
            "parts": [
                {"kind": "text", "text": "Compare these."},
                {"kind": "image", "media_id": image_id},
                {"kind": "image", "media_id": second_id},
                {"kind": "image", "media_id": webp_id},
            ],
        },
    )
    assert images.status_code == 200, images.text
    assert images.json()["parts"][-1]["text"].startswith("turns:")
    audio_id = _upload(client, _wav(), "note.wav")
    heard = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "conversation_id": body["conversation_id"],
            "output_modalities": ["text", "audio"],
            "parts": [{"kind": "audio", "media_id": audio_id}],
        },
    )
    assert heard.status_code == 200, heard.text
    kinds = [part["kind"] for part in heard.json()["parts"]]
    assert kinds == ["transcript", "text", "audio"]
    assert heard.json()["parts"][0]["provenance"] == "derived"
    spoken = heard.json()["parts"][2]["media_id"]
    content = client.get(f"/v1/media/{spoken}/content", headers=auth())
    assert content.status_code == 200
    assert content.content.startswith(b"RIFF")
    stranger = client.get(f"/v1/media/{spoken}/content", headers=auth("dev-restricted"))
    assert stranger.status_code == 404
    session.rollback()
    assert session.scalar(select(func.count()).select_from(PermissionGrant)) == grants
    assert session.scalar(select(func.count()).select_from(MemoryRecord)) == memories
    assert session.scalar(select(func.count()).select_from(Execution)) == executions
    root: Path = client.app.state.media_root
    stored = session.scalars(select(MediaObject).where(MediaObject.id == image_id)).one()
    assert stored.deleted_at is not None
    assert not (root / stored.storage_key).exists()


def test_failures_do_not_replay_or_drop_text(client: TestClient, tmp_path: Path) -> None:
    spoof = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"principal_id": "someone-else", "parts": [{"kind": "text", "text": "hi"}]},
    )
    assert spoof.status_code == 422
    provider: MockModelProvider = client.app.state.provider
    provider.fail = True
    failed = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "fail-once", "parts": [{"kind": "text", "text": "hello"}]},
    )
    assert failed.status_code == 502
    assert len(provider.turns) == 1
    provider.fail = False
    repeated = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "fail-once", "parts": [{"kind": "text", "text": "hello"}]},
    )
    assert repeated.status_code == 200, repeated.text
    assert len(provider.turns) == 2
    provider.fail_speech = True
    spoken = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "output_modalities": ["audio"],
            "parts": [{"kind": "text", "text": "say this"}],
        },
    )
    assert spoken.status_code == 200
    assert spoken.json()["speech_error"] == "unavailable"
    assert spoken.json()["parts"][0]["kind"] == "text"
    gif = client.post(
        "/v1/media",
        headers=auth(),
        files={"file": ("a.gif", b"GIF89a", "image/gif")},
    )
    assert gif.status_code == 400
    assert gif.json()["error"] == "unsupported_media"
    del tmp_path


def test_expired_media_and_project_isolation(client: TestClient, session: Session) -> None:
    uploaded = _upload(client, _png(1, 1), "old.png")
    row = session.get(MediaObject, uploaded)
    assert row is not None
    row.expires_at = row.created_at
    session.commit()
    missing = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"parts": [{"kind": "image", "media_id": uploaded}]},
    )
    assert missing.status_code == 409
    assert missing.json()["error"] == "media_unavailable"
    first = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"project_key": "alpha", "parts": [{"kind": "text", "text": "one"}]},
    )
    assert first.status_code == 200
    crossed = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "conversation_id": first.json()["conversation_id"],
            "project_key": "beta",
            "parts": [{"kind": "text", "text": "two"}],
        },
    )
    assert crossed.status_code == 409
    assert crossed.json()["error"] == "project_mismatch"
    kept = client.get(f"/v1/conversations/{first.json()['conversation_id']}", headers=auth())
    assert kept.status_code == 200
    assert len(kept.json()["interactions"]) == 1


def test_conversation_retention_is_explicit(tmp_path: Path) -> None:
    from tests.support_auth import AUDIENCE, ISSUER, PRIVATE_PEM, PUBLIC_PEM

    from apex.persistence.base import Base
    from apex.persistence.session import create_db_engine

    configured = Settings(
        _env_file=None,
        environment="test",
        dev_auth_enabled=True,
        auth_issuer=ISSUER,
        auth_audience=AUDIENCE,
        auth_public_key_pem=PUBLIC_PEM,
        auth_private_key_pem=PRIVATE_PEM,
        seed_dev_principals=True,
        database_url="sqlite+pysqlite:///:memory:",
        model_provider="mock",
        media_dir=str(tmp_path),
        media_conversation_retention=True,
        media_ttl_seconds=3600,
    )
    engine = create_db_engine(configured.database_url)
    Base.metadata.create_all(engine)
    application = create_app(settings=configured, engine=engine)
    with TestClient(application) as live:
        media = _upload(live, _png(1, 1), "keep.png")
        created = live.post(
            "/v1/interactions",
            headers=auth(),
            json={
                "retain_media": True,
                "parts": [
                    {"kind": "text", "text": "remember the image"},
                    {"kind": "image", "media_id": media},
                ],
            },
        )
        assert created.status_code == 200, created.text
        with Session(engine) as db:
            stored = db.get(MediaObject, media)
            assert stored is not None and stored.deleted_at is None
            assert (tmp_path / stored.storage_key).is_file()
            follow = live.post(
                "/v1/interactions",
                headers=auth(),
                json={
                    "conversation_id": created.json()["conversation_id"],
                    "retain_media": True,
                    "parts": [
                        {"kind": "text", "text": "what changed?"},
                        {"kind": "image", "media_id": media},
                    ],
                },
            )
            assert follow.status_code == 200, follow.text
            assert "turns:" in follow.json()["parts"][-1]["text"]
    engine.dispose()


def test_in_progress_reservation_is_not_retried(client: TestClient, session: Session) -> None:
    created = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "reserved", "parts": [{"kind": "text", "text": "once"}]},
    )
    assert created.status_code == 200
    row = session.scalars(
        select(InteractionRecord).where(InteractionRecord.idempotency_key == "reserved")
    ).one()
    row.error_code = "in_progress"
    row.response_json = None
    row.status = "failed"
    session.commit()
    provider: MockModelProvider = client.app.state.provider
    before = len(provider.turns)
    retry = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "reserved", "parts": [{"kind": "text", "text": "once"}]},
    )
    assert retry.status_code == 409
    assert retry.json()["error"] == "outcome_uncertain"
    assert len(provider.turns) == before
    row.error_code = "reserved"
    session.commit()
    waiting = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "reserved", "parts": [{"kind": "text", "text": "once"}]},
    )
    assert waiting.status_code == 409
    assert waiting.json()["error"] == "in_progress"
    assert len(provider.turns) == before


def test_logs_and_disabled_modalities_do_not_leak_or_switch_providers(
    client: TestClient,
) -> None:
    captured: list[str] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured.append(record.getMessage())

    handler = Capture()
    logger = logging.getLogger("apex.interaction")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.disabled = False
    logging.getLogger("apex").setLevel(logging.INFO)
    phrase = "unique-phrase-do-not-log"
    try:
        created = client.post(
            "/v1/interactions",
            headers=auth(),
            json={"parts": [{"kind": "text", "text": phrase}]},
        )
        assert created.status_code == 200, created.text
    finally:
        logger.removeHandler(handler)
    assert captured
    assert all(phrase not in message for message in captured)
    narrow = _Narrow()
    client.app.state.provider = narrow
    denied = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "parts": [
                {"kind": "image", "media_id": "0123456789abcdef0123456789abcdef0123"},
            ]
        },
    )
    assert denied.status_code == 422
    assert denied.json()["error"] == "unsupported_capability"
    assert narrow.calls == 0


class _Narrow:
    name = "narrow"
    model_name = "narrow"
    calls = 0

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            text=True,
            image_understanding=False,
            audio_transcription=False,
            audio_generation=False,
        )

    def respond(self, turn: ProviderTurn) -> ProviderText:
        self.calls += 1
        del turn
        return ProviderText(text="unused", usage=TokenUsage(), latency_ms=0)

    def transcribe(self, audio: bytes, media_type: str, timeout: float) -> str:
        del audio, media_type, timeout
        raise AssertionError("transcription was not authorized")

    def synthesize(self, text: str, timeout: float) -> tuple[bytes, str]:
        del text, timeout
        raise AssertionError("speech was not authorized")

    def complete_structured(self, request: object) -> object:
        del request
        raise AssertionError("structured completion was not requested")


def test_memory_failure_before_dispatch_can_be_retried(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider: MockModelProvider = client.app.state.provider

    def broken(*_args: object, **_kwargs: object) -> None:
        raise DomainError("invalid_request", "The context could not be assembled.")

    monkeypatch.setattr(MemoryStore, "assemble", broken)
    failed = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "idempotency_key": "context",
            "project_key": "lab",
            "parts": [{"kind": "text", "text": "hello"}],
        },
    )
    assert failed.status_code == 400
    assert failed.json()["error"] == "invalid_request"
    assert provider.turns == []
    monkeypatch.undo()
    retried = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "idempotency_key": "context",
            "project_key": "lab",
            "parts": [{"kind": "text", "text": "hello"}],
        },
    )
    assert retried.status_code == 200, retried.text
    assert len(provider.turns) == 1
    stored = client.get(
        f"/v1/conversations/{retried.json()['conversation_id']}",
        headers=auth(),
    )
    assert stored.status_code == 200, stored.text
    assert [item["request_text"] for item in stored.json()["interactions"]] == ["hello"]


def test_audio_memory_failure_stays_retryable_without_transcription(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio_id = _upload(client, _wav(), "context.wav")
    provider: MockModelProvider = client.app.state.provider
    transcripts: list[bytes] = []
    original = provider.transcribe

    def counting(audio: bytes, media_type: str, timeout: float) -> str:
        transcripts.append(audio)
        return original(audio, media_type, timeout)

    provider.transcribe = counting  # type: ignore[method-assign]

    def broken(*_args: object, **_kwargs: object) -> None:
        raise DomainError("invalid_request", "The context could not be assembled.")

    monkeypatch.setattr(MemoryStore, "assemble", broken)
    failed = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "idempotency_key": "audio-context",
            "project_key": "lab",
            "parts": [{"kind": "audio", "media_id": audio_id}],
        },
    )
    assert failed.status_code == 400
    assert failed.json()["error"] == "invalid_request"
    assert transcripts == []
    monkeypatch.undo()
    retried = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "idempotency_key": "audio-context",
            "project_key": "lab",
            "parts": [{"kind": "audio", "media_id": audio_id}],
        },
    )
    assert retried.status_code == 200, retried.text
    assert len(transcripts) == 1
    provider.transcribe = original  # type: ignore[method-assign]


def test_confirmed_failure_is_absent_from_later_history(client: TestClient) -> None:
    opened = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"parts": [{"kind": "text", "text": "first question"}]},
    )
    assert opened.status_code == 200, opened.text
    conversation_id = opened.json()["conversation_id"]
    provider: MockModelProvider = client.app.state.provider
    original = provider.respond

    def confirmed(turn: ProviderTurn) -> ProviderText:
        provider.turns.append(turn)
        raise ProviderError(
            "invalid_output",
            "The model rejected the turn.",
            sent=True,
            confirmed=True,
        )

    provider.respond = confirmed  # type: ignore[method-assign]
    failed = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "conversation_id": conversation_id,
            "idempotency_key": "confirmed-fail",
            "parts": [{"kind": "text", "text": "please fail"}],
        },
    )
    assert failed.status_code == 502
    assert failed.json()["error"] == "invalid_output"
    provider.respond = original  # type: ignore[method-assign]
    repeated = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "conversation_id": conversation_id,
            "idempotency_key": "confirmed-fail",
            "parts": [{"kind": "text", "text": "please fail"}],
        },
    )
    assert repeated.status_code == 502
    assert repeated.json()["error"] == "invalid_output"
    followed = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "conversation_id": conversation_id,
            "parts": [{"kind": "text", "text": "second question"}],
        },
    )
    assert followed.status_code == 200, followed.text
    stored = client.get(f"/v1/conversations/{conversation_id}", headers=auth())
    assert [item["request_text"] for item in stored.json()["interactions"]] == [
        "first question",
        "second question",
    ]
    assert "user:please fail" not in provider.turns[-1].history


def test_sent_provider_failure_is_not_replayed(client: TestClient) -> None:
    provider: MockModelProvider = client.app.state.provider
    provider.fail_after_send = True
    failed = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "sent", "parts": [{"kind": "text", "text": "hello"}]},
    )
    assert failed.status_code == 409
    assert failed.json()["error"] == "outcome_uncertain"
    provider.fail_after_send = False
    again = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "sent", "parts": [{"kind": "text", "text": "hello"}]},
    )
    assert again.status_code == 409
    assert len(provider.turns) == 1


def test_same_key_with_a_different_payload_conflicts(client: TestClient) -> None:
    first = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "shared", "parts": [{"kind": "text", "text": "one"}]},
    )
    assert first.status_code == 200
    second = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "shared", "parts": [{"kind": "text", "text": "two"}]},
    )
    assert second.status_code == 409
    assert second.json()["error"] == "idempotency_conflict"


def test_concurrent_reservation_calls_the_provider_once(tmp_path: Path) -> None:
    database = tmp_path / "race.db"
    url = f"sqlite+pysqlite:///{database.as_posix()}"
    engine = create_db_engine(url)
    Base.metadata.create_all(engine)
    settings = Settings(
        _env_file=None,
        environment="test",
        dev_auth_enabled=True,
        auth_issuer=ISSUER,
        auth_audience=AUDIENCE,
        auth_public_key_pem=PUBLIC_PEM,
        auth_private_key_pem=PRIVATE_PEM,
        seed_dev_principals=True,
        database_url=url,
        model_provider="mock",
        log_level="WARNING",
    )
    application = create_app(settings=settings, engine=engine)
    client = TestClient(application)
    client.__enter__()
    provider: MockModelProvider = client.app.state.provider
    started = threading.Event()
    release = threading.Event()
    original = provider.respond

    def blocked(turn: ProviderTurn) -> ProviderText:
        started.set()
        assert release.wait(timeout=5)
        return original(turn)

    provider.respond = blocked  # type: ignore[method-assign]
    outcomes: list[tuple[int, str]] = []

    def post() -> None:
        response = client.post(
            "/v1/interactions",
            headers=auth(),
            json={"idempotency_key": "race", "parts": [{"kind": "text", "text": "once"}]},
        )
        outcomes.append((response.status_code, str(response.json().get("error", "ok"))))

    first = threading.Thread(target=post)
    second = threading.Thread(target=post)
    first.start()
    assert started.wait(timeout=5)
    second.start()
    second.join(timeout=5)
    release.set()
    first.join(timeout=5)
    provider.respond = original  # type: ignore[method-assign]
    assert sorted(outcomes) == [(200, "ok"), (409, "outcome_uncertain")]
    assert len(provider.turns) == 1
    replay = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "race", "parts": [{"kind": "text", "text": "once"}]},
    )
    assert replay.status_code == 200
    assert len(provider.turns) == 1
    client.__exit__(None, None, None)
    engine.dispose()


def test_history_includes_both_speakers_and_stays_with_the_owner(client: TestClient) -> None:
    first = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"parts": [{"kind": "text", "text": "Where is the record?"}]},
    )
    assert first.status_code == 200, first.text
    conversation_id = first.json()["conversation_id"]
    second = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "conversation_id": conversation_id,
            "parts": [{"kind": "text", "text": "And the next one?"}],
        },
    )
    assert second.status_code == 200, second.text
    provider: MockModelProvider = client.app.state.provider
    history = provider.turns[-1].history
    assert "user:Where is the record?" in history
    assert any(line.startswith("assistant:") for line in history)
    stored = client.get(f"/v1/conversations/{conversation_id}", headers=auth())
    assert stored.status_code == 200, stored.text
    interactions = stored.json()["interactions"]
    assert [item["request_text"] for item in interactions] == [
        "Where is the record?",
        "And the next one?",
    ]
    hidden = client.get(f"/v1/conversations/{conversation_id}", headers=auth("dev-approver"))
    assert hidden.status_code == 404


def test_pre_dispatch_failure_deletes_unkeyed_request_media(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    image_id = _upload(client, _png(1, 1), "keep.png")
    other_id = _upload_as(client, _png(2, 2), "other.png", "dev-approver")
    keyed_id = _upload(client, _png(1, 1), "keyed.png")
    root: Path = client.app.state.media_root

    def broken(*_args: object, **_kwargs: object) -> None:
        raise DomainError("invalid_request", "The context could not be assembled.")

    monkeypatch.setattr(MemoryStore, "assemble", broken)
    failed = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "project_key": "lab",
            "parts": [
                {"kind": "text", "text": "describe"},
                {"kind": "image", "media_id": image_id},
            ],
        },
    )
    assert failed.status_code == 400
    assert failed.json()["error"] == "invalid_request"
    held = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "idempotency_key": "media-retry",
            "project_key": "lab",
            "parts": [
                {"kind": "text", "text": "describe"},
                {"kind": "image", "media_id": keyed_id},
            ],
        },
    )
    assert held.status_code == 400
    session.expire_all()
    stored = session.get(MediaObject, image_id)
    keyed = session.get(MediaObject, keyed_id)
    other = session.get(MediaObject, other_id)
    assert stored is not None and stored.deleted_at is not None
    assert not (root / stored.storage_key).exists()
    assert keyed is not None and keyed.deleted_at is None
    assert (root / keyed.storage_key).is_file()
    assert other is not None and other.deleted_at is None
    assert (root / other.storage_key).is_file()
    monkeypatch.undo()
    retried = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "idempotency_key": "media-retry",
            "project_key": "lab",
            "parts": [
                {"kind": "text", "text": "describe"},
                {"kind": "image", "media_id": keyed_id},
            ],
        },
    )
    assert retried.status_code == 200, retried.text


def test_unsent_provider_failure_keeps_media_for_the_same_key(client: TestClient) -> None:
    image_id = _upload(client, _png(1, 1), "unsent.png")
    provider: MockModelProvider = client.app.state.provider
    provider.fail = True
    failed = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "idempotency_key": "unsent-media",
            "project_key": "lab",
            "parts": [
                {"kind": "text", "text": "describe"},
                {"kind": "image", "media_id": image_id},
            ],
        },
    )
    assert failed.status_code == 502, failed.text
    provider.fail = False
    retried = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "idempotency_key": "unsent-media",
            "project_key": "lab",
            "parts": [
                {"kind": "text", "text": "describe"},
                {"kind": "image", "media_id": image_id},
            ],
        },
    )
    assert retried.status_code == 200, retried.text


def test_user_transcript_is_not_assistant_history(client: TestClient) -> None:
    audio_id = _upload(client, _wav(), "said.wav")
    first = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"parts": [{"kind": "audio", "media_id": audio_id}]},
    )
    assert first.status_code == 200, first.text
    transcript = first.json()["parts"][0]["text"]
    second = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "conversation_id": first.json()["conversation_id"],
            "parts": [{"kind": "text", "text": "What did I say?"}],
        },
    )
    assert second.status_code == 200, second.text
    provider: MockModelProvider = client.app.state.provider
    history = provider.turns[-1].history
    assert f"user:{transcript}" in history
    assert f"assistant:{transcript}" not in history


def test_abandoned_retries_do_not_double_send(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "abandon-race.db"
    url = f"sqlite+pysqlite:///{database.as_posix()}"
    engine = create_db_engine(url)
    Base.metadata.create_all(engine)
    settings = Settings(
        _env_file=None,
        environment="test",
        dev_auth_enabled=True,
        auth_issuer=ISSUER,
        auth_audience=AUDIENCE,
        auth_public_key_pem=PUBLIC_PEM,
        auth_private_key_pem=PRIVATE_PEM,
        seed_dev_principals=True,
        database_url=url,
        model_provider="mock",
        log_level="WARNING",
    )
    application = create_app(settings=settings, engine=engine)
    client = TestClient(application)
    client.__enter__()

    def broken(*_args: object, **_kwargs: object) -> None:
        raise DomainError("invalid_request", "The context could not be assembled.")

    monkeypatch.setattr(MemoryStore, "assemble", broken)
    failed = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "idempotency_key": "abandon-race",
            "project_key": "lab",
            "parts": [{"kind": "text", "text": "once"}],
        },
    )
    assert failed.status_code == 400
    monkeypatch.undo()
    provider: MockModelProvider = client.app.state.provider
    started = threading.Event()
    release = threading.Event()
    original = provider.respond

    def blocked(turn: ProviderTurn) -> ProviderText:
        started.set()
        assert release.wait(timeout=5)
        return original(turn)

    provider.respond = blocked  # type: ignore[method-assign]
    outcomes: list[int] = []

    def post() -> None:
        response = client.post(
            "/v1/interactions",
            headers=auth(),
            json={
                "idempotency_key": "abandon-race",
                "project_key": "lab",
                "parts": [{"kind": "text", "text": "once"}],
            },
        )
        outcomes.append(response.status_code)

    first = threading.Thread(target=post)
    second = threading.Thread(target=post)
    first.start()
    assert started.wait(timeout=5)
    second.start()
    second.join(timeout=5)
    release.set()
    first.join(timeout=5)
    provider.respond = original  # type: ignore[method-assign]
    assert sorted(outcomes) == [200, 409]
    assert len(provider.turns) == 1
    client.__exit__(None, None, None)
    engine.dispose()


def test_pre_dispatch_cleanup_failure_stays_observable(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    image_id = _upload(client, _png(1, 1), "locked.png")
    root: Path = client.app.state.media_root
    session.expire_all()
    stored = session.get(MediaObject, image_id)
    assert stored is not None
    path = root / stored.storage_key
    captured: list[str] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured.append(record.getMessage())

    handler = Capture()
    logger = logging.getLogger("apex.interaction")
    logger.addHandler(handler)
    logger.setLevel(logging.ERROR)

    # Holding the file open only blocks unlink on Windows; on POSIX the
    # unlink succeeds. Fail the unlink directly so the cleanup-failure
    # path is exercised on every platform.
    real_unlink = Path.unlink

    def failing_unlink(self: Path, missing_ok: bool = False) -> None:
        if self == path:
            raise PermissionError("simulated cleanup failure")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", failing_unlink)

    def broken(*_args: object, **_kwargs: object) -> None:
        raise DomainError("invalid_request", "The context could not be assembled.")

    monkeypatch.setattr(MemoryStore, "assemble", broken)
    try:
        failed = client.post(
            "/v1/interactions",
            headers=auth(),
            json={
                "project_key": "lab",
                "parts": [
                    {"kind": "text", "text": "describe"},
                    {"kind": "image", "media_id": image_id},
                ],
            },
        )
    finally:
        logger.removeHandler(handler)
    # The failure outcome was committed before cleanup, so cleanup failure
    # does not mask it with a 500: the original error is returned, the
    # tombstone stays for sweep() to retry, and the deferral is logged.
    assert failed.status_code == 400
    assert failed.json()["error"] == "invalid_request"
    assert path.is_file()
    assert any("media cleanup deferred" in message for message in captured)
    session.expire_all()
    row = session.scalars(
        select(InteractionRecord).where(InteractionRecord.error_code == "invalid_request")
    ).one()
    assert row.status == "failed"
    assert row.error_code == "invalid_request"
    media = session.get(MediaObject, image_id)
    assert media is not None and media.deleted_at is not None


def test_uncertain_dispatch_keeps_request_media(client: TestClient, session: Session) -> None:
    image_id = _upload(client, _png(1, 1), "sent.png")
    other_id = _upload_as(client, _png(2, 2), "bystander.png", "dev-approver")
    root: Path = client.app.state.media_root
    provider: MockModelProvider = client.app.state.provider
    provider.fail_after_send = True
    failed = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "idempotency_key": "sent-media",
            "parts": [
                {"kind": "text", "text": "describe"},
                {"kind": "image", "media_id": image_id},
            ],
        },
    )
    assert failed.status_code == 409
    assert failed.json()["error"] == "outcome_uncertain"
    assert len(provider.turns) == 1
    session.expire_all()
    stored = session.get(MediaObject, image_id)
    other = session.get(MediaObject, other_id)
    assert stored is not None and stored.deleted_at is None
    assert (root / stored.storage_key).is_file()
    assert other is not None and other.deleted_at is None
    row = session.scalars(
        select(InteractionRecord).where(InteractionRecord.idempotency_key == "sent-media")
    ).one()
    assert row.error_code == "dispatched"
    provider.fail_after_send = False
    again = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "idempotency_key": "sent-media",
            "parts": [
                {"kind": "text", "text": "describe"},
                {"kind": "image", "media_id": image_id},
            ],
        },
    )
    assert again.status_code == 409
    assert again.json()["error"] == "outcome_uncertain"
    assert len(provider.turns) == 1
    session.expire_all()
    kept = session.get(MediaObject, image_id)
    assert kept is not None and kept.deleted_at is None
    assert (root / kept.storage_key).is_file()


def test_abandoned_reservation_can_be_retried(client: TestClient, session: Session) -> None:
    created = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "abandoned-reserve", "parts": [{"kind": "text", "text": "once"}]},
    )
    assert created.status_code == 200
    provider: MockModelProvider = client.app.state.provider
    before = len(provider.turns)
    row = session.scalars(
        select(InteractionRecord).where(InteractionRecord.idempotency_key == "abandoned-reserve")
    ).one()
    row.status = "failed"
    row.error_code = "reserved"
    row.response_json = None
    original_created_at = row.created_at
    row.lease_owner = "stale-owner"
    row.lease_expires_at = client.app.state.clock.now() - timedelta(seconds=1)
    session.commit()
    recovered = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "abandoned-reserve", "parts": [{"kind": "text", "text": "once"}]},
    )
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()["id"] == created.json()["id"]
    assert len(provider.turns) == before + 1
    session.expire_all()
    reclaimed = session.get(InteractionRecord, created.json()["id"])
    assert reclaimed is not None
    # Reclaim must not move created_at (conversation ordering) and must
    # advance the fence epoch.
    assert reclaimed.created_at == original_created_at
    assert reclaimed.attempt == 2
    assert reclaimed.lease_owner is None


def test_fresh_reservation_is_not_stolen(client: TestClient, session: Session) -> None:
    created = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "fresh-reserve", "parts": [{"kind": "text", "text": "once"}]},
    )
    assert created.status_code == 200
    provider: MockModelProvider = client.app.state.provider
    before = len(provider.turns)
    row = session.scalars(
        select(InteractionRecord).where(InteractionRecord.idempotency_key == "fresh-reserve")
    ).one()
    row.status = "failed"
    row.error_code = "reserved"
    row.response_json = None
    session.commit()
    waiting = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "fresh-reserve", "parts": [{"kind": "text", "text": "once"}]},
    )
    assert waiting.status_code == 409
    assert waiting.json()["error"] == "in_progress"
    assert len(provider.turns) == before


def test_dispatched_reservation_is_not_replayed(client: TestClient, session: Session) -> None:
    created = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "left-dispatched", "parts": [{"kind": "text", "text": "once"}]},
    )
    assert created.status_code == 200
    provider: MockModelProvider = client.app.state.provider
    before = len(provider.turns)
    row = session.scalars(
        select(InteractionRecord).where(InteractionRecord.idempotency_key == "left-dispatched")
    ).one()
    row.status = "failed"
    row.error_code = "dispatched"
    row.response_json = None
    row.created_at = client.app.state.clock.now() - timedelta(hours=2)
    session.commit()
    retry = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "left-dispatched", "parts": [{"kind": "text", "text": "once"}]},
    )
    assert retry.status_code == 409
    assert retry.json()["error"] == "outcome_uncertain"
    assert len(provider.turns) == before


def test_expired_reservations_have_one_winner(tmp_path: Path) -> None:
    from datetime import UTC, datetime, timedelta

    database = tmp_path / "reclaim-race.db"
    url = f"sqlite+pysqlite:///{database.as_posix()}"
    engine = create_db_engine(url)
    Base.metadata.create_all(engine)
    settings = Settings(
        _env_file=None,
        environment="test",
        dev_auth_enabled=True,
        auth_issuer=ISSUER,
        auth_audience=AUDIENCE,
        auth_public_key_pem=PUBLIC_PEM,
        auth_private_key_pem=PRIVATE_PEM,
        seed_dev_principals=True,
        database_url=url,
        model_provider="mock",
        log_level="WARNING",
        lease_seconds=60,
    )
    application = create_app(settings=settings, engine=engine)
    client = TestClient(application)
    client.__enter__()
    created = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "reclaim-race", "parts": [{"kind": "text", "text": "once"}]},
    )
    assert created.status_code == 200
    with Session(engine) as db:
        row = db.scalars(
            select(InteractionRecord).where(InteractionRecord.idempotency_key == "reclaim-race")
        ).one()
        row.status = "failed"
        row.error_code = "reserved"
        row.response_json = None
        row.lease_owner = "stale-owner"
        row.lease_expires_at = datetime.now(UTC) - timedelta(seconds=5)
        db.commit()
    provider: MockModelProvider = client.app.state.provider
    started = threading.Event()
    release = threading.Event()
    original = provider.respond

    def blocked(turn: ProviderTurn) -> ProviderText:
        started.set()
        assert release.wait(timeout=5)
        return original(turn)

    provider.respond = blocked  # type: ignore[method-assign]
    outcomes: list[tuple[int, str]] = []

    def post() -> None:
        response = client.post(
            "/v1/interactions",
            headers=auth(),
            json={"idempotency_key": "reclaim-race", "parts": [{"kind": "text", "text": "once"}]},
        )
        outcomes.append((response.status_code, str(response.json().get("error", "ok"))))

    first = threading.Thread(target=post)
    second = threading.Thread(target=post)
    first.start()
    assert started.wait(timeout=5)
    second.start()
    second.join(timeout=5)
    release.set()
    first.join(timeout=5)
    provider.respond = original  # type: ignore[method-assign]
    assert sorted(outcomes) == [(200, "ok"), (409, "in_progress")] or sorted(outcomes) == [
        (200, "ok"),
        (409, "outcome_uncertain"),
    ]
    assert len(provider.turns) == 2
    client.__exit__(None, None, None)
    engine.dispose()


def test_success_cleanup_failure_returns_stored_result_and_sweep_retries(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    image_id = _upload(client, _png(1, 1), "cleanup.png")
    root: Path = client.app.state.media_root
    session.expire_all()
    stored = session.get(MediaObject, image_id)
    assert stored is not None
    path = root / stored.storage_key
    real_unlink = Path.unlink

    def failing_unlink(self: Path, missing_ok: bool = False) -> None:
        if self == path:
            raise PermissionError("simulated cleanup failure")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", failing_unlink)
    created = client.post(
        "/v1/interactions",
        headers=auth(),
        json={
            "idempotency_key": "cleanup-success",
            "parts": [
                {"kind": "text", "text": "describe"},
                {"kind": "image", "media_id": image_id},
            ],
        },
    )
    # The outcome committed before cleanup, so the stored result is
    # returned instead of a cleanup 500.
    assert created.status_code == 200, created.text
    assert path.is_file()
    session.expire_all()
    media = session.get(MediaObject, image_id)
    assert media is not None and media.deleted_at is not None
    monkeypatch.undo()
    # The next submit sweeps and retries the tombstoned file.
    again = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"parts": [{"kind": "text", "text": "sweep"}]},
    )
    assert again.status_code == 200, again.text
    assert not path.exists()


def test_stale_fence_cannot_dispatch_or_overwrite(
    client: TestClient, session: Session, tmp_path: Path
) -> None:
    from apex.interaction.service import InteractionService

    created = client.post(
        "/v1/interactions",
        headers=auth(),
        json={"idempotency_key": "fenced", "parts": [{"kind": "text", "text": "once"}]},
    )
    assert created.status_code == 200
    row = session.get(InteractionRecord, created.json()["id"])
    assert row is not None
    service = InteractionService(
        session,
        client.app.state.clock,
        client.app.state.settings,
        client.app.state.provider,
        tmp_path,
    )
    service._fence_owner = "stale-owner"
    service._fence_attempt = 1
    with pytest.raises(DomainError) as raised:
        service._dispatch(row)
    assert raised.value.code == "outcome_uncertain"
    session.expire_all()
    stored = session.get(InteractionRecord, created.json()["id"])
    assert stored is not None
    assert stored.status == "completed"
    assert stored.error_code is None
    assert stored.response_json is not None


def _upload(client: TestClient, payload: bytes, name: str) -> str:
    return _upload_as(client, payload, name, "dev-user")


def _upload_as(client: TestClient, payload: bytes, name: str, principal: str) -> str:
    response = client.post(
        "/v1/media",
        headers=auth(principal),
        files={"file": (name, payload, "application/octet-stream")},
    )
    assert response.status_code == 200, response.text
    return str(response.json()["id"])


def _wav() -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b"\x00\x00" * 800)
    return buffer.getvalue()
