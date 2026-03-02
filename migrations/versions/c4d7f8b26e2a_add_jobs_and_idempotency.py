"""add jobs and idempotency tables

Revision ID: c4d7f8b26e2a
Revises: 950e571e37b4
Create Date: 2026-03-02 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4d7f8b26e2a"
down_revision: Union[str, Sequence[str], None] = "950e571e37b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "product_jobs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organisation_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("endpoint", sa.String(length=50), nullable=False),
        sa.Column("input_text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("result", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("credits_charged", sa.Integer(), nullable=False),
        sa.Column("refunded", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("idempotency_key", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_product_jobs_organisation_id"), "product_jobs", ["organisation_id"], unique=False)
    op.create_index(op.f("ix_product_jobs_user_id"), "product_jobs", ["user_id"], unique=False)
    op.create_index(op.f("ix_product_jobs_idempotency_key"), "product_jobs", ["idempotency_key"], unique=False)
    op.create_index(
        "ix_product_jobs_org_status_created",
        "product_jobs",
        ["organisation_id", "status", "created_at"],
        unique=False,
    )

    op.create_table(
        "idempotency_records",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organisation_id", sa.UUID(), nullable=False),
        sa.Column("endpoint", sa.String(length=50), nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=True),
        sa.Column("response_body", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index(op.f("ix_idempotency_records_organisation_id"), "idempotency_records", ["organisation_id"], unique=False)
    op.create_index(
        "ix_idempotency_org_endpoint_created",
        "idempotency_records",
        ["organisation_id", "endpoint", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_idempotency_org_endpoint_created", table_name="idempotency_records")
    op.drop_index(op.f("ix_idempotency_records_organisation_id"), table_name="idempotency_records")
    op.drop_table("idempotency_records")

    op.drop_index("ix_product_jobs_org_status_created", table_name="product_jobs")
    op.drop_index(op.f("ix_product_jobs_idempotency_key"), table_name="product_jobs")
    op.drop_index(op.f("ix_product_jobs_user_id"), table_name="product_jobs")
    op.drop_index(op.f("ix_product_jobs_organisation_id"), table_name="product_jobs")
    op.drop_table("product_jobs")
