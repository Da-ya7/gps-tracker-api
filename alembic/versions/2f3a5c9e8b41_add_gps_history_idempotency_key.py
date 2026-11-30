"""Add an idempotency key to GPS history records.

Revision ID: 2f3a5c9e8b41
Revises: 6456062601dd
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "2f3a5c9e8b41"
down_revision: Union[str, None] = "6456062601dd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "gps_history",
        sa.Column("idempotency_key", sa.String(length=64), nullable=True),
    )
    op.create_unique_constraint(
        "uq_gps_history_idempotency_key",
        "gps_history",
        ["idempotency_key"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_gps_history_idempotency_key",
        "gps_history",
        type_="unique",
    )
    op.drop_column("gps_history", "idempotency_key")
