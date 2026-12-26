"""RC6 hardening: interaction fencing and partial unique indexes.

Revision ID: 0010_rc6_hardening
Revises: 0009_controls
Create Date: 2026-12-26

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_rc6_hardening"
down_revision: str | None = "0009_controls"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add interaction attempt/lease columns and partial unique indexes.

    Existing interaction rows keep their immutable ``created_at``; the new
    ``updated_at`` is backfilled from it and ``attempt`` starts at 1. A
    reserved row from before this revision has no lease owner, so its lease
    is treated as already expired and it can be reclaimed once.
    """
    op.add_column(
        "interactions",
        sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column("interactions", sa.Column("lease_owner", sa.String(length=64), nullable=True))
    op.add_column(
        "interactions",
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "interactions",
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute("UPDATE interactions SET updated_at = created_at WHERE updated_at IS NULL")
    with op.batch_alter_table("interactions") as batch:
        batch.alter_column("updated_at", nullable=False)
        batch.create_check_constraint("ck_interactions_attempt", "attempt >= 1")
        batch.drop_constraint("uq_interactions_principal_idempotency", type_="unique")
    op.create_index(
        "uq_interactions_principal_idempotency",
        "interactions",
        ["principal_id", "idempotency_key"],
        unique=True,
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.drop_index("ix_interactions_conversation", table_name="interactions")
    op.create_index(
        "ix_interactions_conversation",
        "interactions",
        ["conversation_id", "created_at", "id"],
    )
    op.create_index("ix_interactions_lease", "interactions", ["error_code", "lease_expires_at"])
    with op.batch_alter_table("tasks") as batch:
        batch.drop_constraint("uq_tasks_principal_idempotency", type_="unique")
    op.create_index(
        "uq_tasks_principal_idempotency",
        "tasks",
        ["principal_id", "idempotency_key"],
        unique=True,
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "uq_approvals_pending_step",
        "approvals",
        ["plan_step_id"],
        unique=True,
        sqlite_where=sa.text("status = 'pending'"),
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index(
        "uq_executions_running_step",
        "executions",
        ["plan_step_id"],
        unique=True,
        sqlite_where=sa.text("status = 'running'"),
        postgresql_where=sa.text("status = 'running'"),
    )
    op.create_index(
        "uq_agent_invocations_running_subtask",
        "agent_invocations",
        ["subtask_id"],
        unique=True,
        sqlite_where=sa.text("status = 'running'"),
        postgresql_where=sa.text("status = 'running'"),
    )
    op.add_column(
        "devices",
        sa.Column("pairing_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "uq_devices_unpaired_code_hash",
        "devices",
        ["pairing_code_hash"],
        unique=True,
        sqlite_where=sa.text("pairing_state = 'unpaired' AND pairing_code_hash <> ''"),
        postgresql_where=sa.text("pairing_state = 'unpaired' AND pairing_code_hash <> ''"),
    )


def downgrade() -> None:
    """Remove RC6 columns/indexes and restore the previous unique constraints."""
    op.drop_index("uq_devices_unpaired_code_hash", table_name="devices")
    op.drop_column("devices", "pairing_expires_at")
    op.drop_index("uq_agent_invocations_running_subtask", table_name="agent_invocations")
    op.drop_index("uq_executions_running_step", table_name="executions")
    op.drop_index("uq_approvals_pending_step", table_name="approvals")
    op.drop_index("uq_tasks_principal_idempotency", table_name="tasks")
    with op.batch_alter_table("tasks") as batch:
        batch.create_unique_constraint(
            "uq_tasks_principal_idempotency", ["principal_id", "idempotency_key"]
        )
    op.drop_index("ix_interactions_lease", table_name="interactions")
    op.drop_index("ix_interactions_conversation", table_name="interactions")
    op.create_index(
        "ix_interactions_conversation",
        "interactions",
        ["conversation_id", "created_at"],
    )
    op.drop_index("uq_interactions_principal_idempotency", table_name="interactions")
    with op.batch_alter_table("interactions") as batch:
        batch.create_unique_constraint(
            "uq_interactions_principal_idempotency",
            ["principal_id", "idempotency_key"],
        )
        batch.drop_constraint("ck_interactions_attempt", type_="check")
        batch.drop_column("updated_at")
        batch.drop_column("lease_expires_at")
        batch.drop_column("lease_owner")
        batch.drop_column("attempt")
