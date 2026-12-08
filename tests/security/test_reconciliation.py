"""Uncertain external work is reconciled from fixture state, not from the lost response."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session
from tests.conftest import auth

from apex.mcp import fixture, registration
from apex.mcp.fixture import read_record, set_drop_after_write
from apex.persistence.models import Execution, Goal, GoalSubtask, ReconciliationAttempt, Task
from apex.runtime_ids import new_id

UPDATE = "Update fixture record beta status to released"


def test_lost_update_is_reconciled_from_independent_state(
    client: TestClient, session: Session
) -> None:
    _register_update(client)
    set_drop_after_write(True)
    created = client.post("/v1/tasks", headers=auth(), json={"request": UPDATE})
    approval = created.json()["approvals"][0]["id"]
    uncertain = client.post(
        f"/v1/approvals/{approval}/decision",
        headers=auth("dev-approver"),
        json={"decision": "approved", "reason": "apply it"},
    )
    body = uncertain.json()
    assert body["status"] == "uncertain"
    execution_id = body["executions"][0]["id"]
    assert body["executions"][0]["outcome_certainty"] == "possibly_sent"
    assert read_record("beta")["status"] == "released"
    denied = client.post(
        f"/v1/executions/{execution_id}/reconcile",
        headers=auth("dev-restricted"),
    )
    assert denied.status_code == 403
    confirmed = client.post(
        f"/v1/executions/{execution_id}/reconcile",
        headers=auth(),
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["outcome_certainty"] == "confirmed_success"
    assert confirmed.json()["evidence"]["observed_status"] == "released"
    again = client.post(f"/v1/executions/{execution_id}/reconcile", headers=auth())
    assert again.status_code == 200
    assert again.json()["attempts"] == 1
    stored = session.get(Execution, execution_id)
    assert stored is not None
    assert stored.outcome_certainty == "confirmed_success"
    assert session.query(ReconciliationAttempt).count() == 1
    viewed = client.get(f"/v1/tasks/{body['id']}", headers=auth())
    assert viewed.json()["status"] == "completed"


def test_reconciliation_confirms_failure_and_can_stay_inconclusive(
    client: TestClient, session: Session
) -> None:
    _register_update(client)
    set_drop_after_write(True)
    created = client.post("/v1/tasks", headers=auth(), json={"request": UPDATE})
    approval = created.json()["approvals"][0]["id"]
    uncertain = client.post(
        f"/v1/approvals/{approval}/decision",
        headers=auth("dev-approver"),
        json={"decision": "approved", "reason": "apply it"},
    )
    execution_id = uncertain.json()["executions"][0]["id"]
    fixture._applied.clear()
    fixture._records["beta"]["status"] = "held"
    failed = client.post(f"/v1/executions/{execution_id}/reconcile", headers=auth())
    assert failed.status_code == 200
    assert failed.json()["outcome_certainty"] == "confirmed_failure"
    assert (
        client.get(f"/v1/tasks/{uncertain.json()['id']}", headers=auth()).json()["status"]
        == "failed"
    )

    set_drop_after_write(True)
    second = client.post(
        "/v1/tasks",
        headers=auth(),
        json={"request": "Update fixture record alpha status to closed"},
    )
    approval_id = second.json()["approvals"][0]["id"]
    lost = client.post(
        f"/v1/approvals/{approval_id}/decision",
        headers=auth("dev-approver"),
        json={"decision": "approved", "reason": "close alpha"},
    )
    lost_id = lost.json()["executions"][0]["id"]
    fixture._applied.clear()
    held = client.post(f"/v1/executions/{lost_id}/reconcile", headers=auth())
    assert held.json()["outcome_certainty"] == "inconclusive"
    assert (
        client.get(f"/v1/tasks/{lost.json()['id']}", headers=auth()).json()["status"] == "uncertain"
    )


def test_expired_reconcile_grant_is_denied(client: TestClient, session: Session) -> None:
    """Grant expiry must deny reconciliation the same way AuthorityEngine does."""
    from apex.persistence.repository import get_grant, get_principal_by_key

    _register_update(client)
    set_drop_after_write(True)
    created = client.post("/v1/tasks", headers=auth(), json={"request": UPDATE})
    approval = created.json()["approvals"][0]["id"]
    uncertain = client.post(
        f"/v1/approvals/{approval}/decision",
        headers=auth("dev-approver"),
        json={"decision": "approved", "reason": "apply it"},
    )
    execution_id = uncertain.json()["executions"][0]["id"]
    user = get_principal_by_key(session, "dev-user")
    assert user is not None
    grant = get_grant(session, user.id, "operations.reconcile")
    assert grant is not None
    grant.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    session.commit()
    denied_status = client.get(f"/v1/executions/{execution_id}/reconciliation", headers=auth())
    assert denied_status.status_code == 403
    assert denied_status.json()["error"] == "permission_denied"
    denied = client.post(f"/v1/executions/{execution_id}/reconcile", headers=auth())
    assert denied.status_code == 403
    assert denied.json()["error"] == "permission_denied"
    stored = session.get(Execution, execution_id)
    assert stored is not None
    assert stored.outcome_certainty == "possibly_sent"


def test_not_sent_and_active_lease_are_not_retried_blindly(
    client: TestClient, session: Session
) -> None:
    _register_update(client)
    set_drop_after_write(True)
    created = client.post("/v1/tasks", headers=auth(), json={"request": UPDATE})
    approval = created.json()["approvals"][0]["id"]
    uncertain = client.post(
        f"/v1/approvals/{approval}/decision",
        headers=auth("dev-approver"),
        json={"decision": "approved", "reason": "apply it"},
    )
    execution_id = uncertain.json()["executions"][0]["id"]
    row = session.get(Execution, execution_id)
    assert row is not None
    row.reconcile_owner = "other-worker"
    row.reconcile_lease_expires = datetime.now(UTC) + timedelta(minutes=5)
    session.commit()
    leased = client.post(f"/v1/executions/{execution_id}/reconcile", headers=auth())
    assert leased.status_code == 409
    assert leased.json()["error"] == "conflict"
    row.reconcile_lease_expires = datetime.now(UTC) - timedelta(minutes=1)
    row.outcome_certainty = "not_sent"
    session.commit()
    blocked = client.post(f"/v1/executions/{execution_id}/reconcile", headers=auth())
    assert blocked.status_code == 409
    assert blocked.json()["error"] == "not_reconcilable"
    follow = client.get(f"/v1/tasks/{uncertain.json()['id']}", headers=auth())
    assert follow.json()["status"] == "uncertain"


def test_reconcile_settles_the_execution_and_the_owning_goal(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A confirmed read settles the execution with the task and finishes the goal."""
    _register_update(client)
    success = _owned_uncertain(client, session, UPDATE)
    calls = _count_adapter_calls(monkeypatch)
    before = session.query(Execution).count()
    snapshots: list[dict[str, str | None]] = []

    def _before_commit(db: Session) -> None:
        execution = db.get(Execution, success["execution_id"])
        task = db.get(Task, success["task_id"])
        goal = db.get(Goal, success["goal_id"])
        subtask = db.get(GoalSubtask, success["subtask_id"])
        if execution is None or task is None or goal is None or subtask is None:
            return
        snapshots.append(
            {
                "execution_status": execution.status,
                "outcome_certainty": execution.outcome_certainty,
                "task_status": task.status,
                "goal_status": goal.status,
                "goal_error": goal.error_code,
                "subtask_status": subtask.status,
            }
        )

    event.listen(Session, "before_commit", _before_commit)
    try:
        confirmed = client.post(
            f"/v1/executions/{success['execution_id']}/reconcile",
            headers=auth(),
        )
    finally:
        event.remove(Session, "before_commit", _before_commit)

    assert confirmed.status_code == 200
    assert confirmed.json()["outcome_certainty"] == "confirmed_success"
    assert calls["n"] == 0
    assert session.query(Execution).count() == before
    settled = next(item for item in snapshots if item["task_status"] != "uncertain")
    assert settled == {
        "execution_status": "succeeded",
        "outcome_certainty": "confirmed_success",
        "task_status": "failed",
        "goal_status": "failed",
        "goal_error": "verification_missing",
        "subtask_status": "completed",
    }
    session.expire_all()
    stored = session.get(Execution, success["execution_id"])
    goal = session.get(Goal, success["goal_id"])
    subtask = session.get(GoalSubtask, success["subtask_id"])
    task = session.get(Task, success["task_id"])
    assert stored is not None and goal is not None and subtask is not None and task is not None
    assert stored.outcome_certainty == "confirmed_success"
    assert stored.status == "succeeded"
    assert task.status == "failed"
    assert task.error_code == "verification_missing"
    assert subtask.status == "completed"
    assert goal.status == "failed"
    assert goal.error_code == "verification_missing"

    failed = _owned_uncertain(client, session, "Update fixture record alpha status to closed")
    fixture._applied.clear()
    fixture._records["alpha"]["status"] = "open"
    calls_before_failure = calls["n"]
    denied = client.post(f"/v1/executions/{failed['execution_id']}/reconcile", headers=auth())
    assert denied.status_code == 200
    assert denied.json()["outcome_certainty"] == "confirmed_failure"
    assert calls["n"] == calls_before_failure
    session.expire_all()
    failed_execution = session.get(Execution, failed["execution_id"])
    failed_goal = session.get(Goal, failed["goal_id"])
    failed_subtask = session.get(GoalSubtask, failed["subtask_id"])
    assert failed_execution is not None and failed_goal is not None and failed_subtask is not None
    assert failed_execution.status == "failed"
    assert failed_subtask.status == "failed"
    assert failed_goal.status == "failed"
    assert failed_goal.error_code == "confirmed_failure"

    held = _owned_uncertain(client, session, "Update fixture record beta status to archived")
    operation_id = session.get(Execution, held["execution_id"])
    assert operation_id is not None and operation_id.external_operation_id is not None
    fixture._applied.pop(operation_id.external_operation_id, None)
    calls_before_held = calls["n"]
    inconclusive = client.post(
        f"/v1/executions/{held['execution_id']}/reconcile",
        headers=auth(),
    )
    assert inconclusive.status_code == 200
    assert inconclusive.json()["outcome_certainty"] == "inconclusive"
    assert calls["n"] == calls_before_held
    session.expire_all()
    held_execution = session.get(Execution, held["execution_id"])
    held_goal = session.get(Goal, held["goal_id"])
    held_subtask = session.get(GoalSubtask, held["subtask_id"])
    held_task = session.get(Task, held["task_id"])
    assert (
        held_execution is not None
        and held_goal is not None
        and held_subtask is not None
        and held_task is not None
    )
    assert held_execution.status == "uncertain"
    assert held_execution.outcome_certainty == "inconclusive"
    assert held_subtask.status == "uncertain"
    assert held_goal.status == "uncertain"
    assert held_goal.error_code == "outcome_uncertain"
    assert held_task.status == "uncertain"


def _owned_uncertain(client: TestClient, session: Session, request: str) -> dict[str, str]:
    set_drop_after_write(True)
    created = client.post("/v1/tasks", headers=auth(), json={"request": request})
    assert created.status_code == 201, created.text
    approval = created.json()["approvals"][0]["id"]
    uncertain = client.post(
        f"/v1/approvals/{approval}/decision",
        headers=auth("dev-approver"),
        json={"decision": "approved", "reason": "apply it"},
    )
    body = uncertain.json()
    assert body["status"] == "uncertain", body
    execution_id = body["executions"][0]["id"]
    task = session.get(Task, body["id"])
    execution = session.get(Execution, execution_id)
    assert task is not None and execution is not None
    assert execution.status == "uncertain"
    now = datetime.now(UTC)
    goal_id = new_id()
    subtask_id = new_id()
    session.add(
        Goal(
            id=goal_id,
            principal_id=task.principal_id,
            task_id=task.id,
            original_request=request,
            objective=request,
            project_key=None,
            status="uncertain",
            revision=1,
            autonomy="supervised",
            allow_partial=False,
            result_payload=None,
            error_code="outcome_uncertain",
            lease_owner=None,
            lease_expires_at=None,
            recovery_attempts=0,
            created_at=now,
            updated_at=now,
        )
    )
    session.add(
        GoalSubtask(
            id=subtask_id,
            goal_id=goal_id,
            subtask_key="s0",
            agent_key="executor",
            description="Update the fixture record.",
            capability_id=execution.capability_id,
            permission_key="records.update",
            input_payload=dict(execution.input_payload),
            depends_on=[],
            acceptance={"kind": "record_status"},
            status="uncertain",
            plan_step_id=execution.plan_step_id,
            execution_id=execution.id,
            output_payload=None,
            error_code="outcome_uncertain",
            attempt_count=1,
            created_at=now,
            updated_at=now,
        )
    )
    session.commit()
    return {
        "task_id": task.id,
        "execution_id": execution.id,
        "goal_id": goal_id,
        "subtask_id": subtask_id,
    }


def _count_adapter_calls(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    calls = {"n": 0}
    original = registration.invoke_fixture_tool

    def _counting(tool_name: str, arguments: dict[str, object], timeout_seconds: float) -> dict:
        calls["n"] += 1
        return original(tool_name, arguments, timeout_seconds)

    monkeypatch.setattr(registration, "invoke_fixture_tool", _counting)
    return calls


def _register_update(client: TestClient) -> None:
    client.post(
        "/v1/mcp/servers",
        headers=auth("dev-registrar"),
        json={"server_key": "fixture", "display_name": "Fixture"},
    )
    discovered = client.post("/v1/mcp/servers/fixture/discover", headers=auth("dev-registrar"))
    tool = next(
        item for item in discovered.json()["tools"] if item["tool_name"] == "records_update"
    )
    client.post(
        f"/v1/mcp/tools/{tool['id']}/register",
        headers=auth("dev-registrar"),
        json={
            "risk": "high",
            "permission_key": "records.update",
            "verification_kind": "records.update",
        },
    )
