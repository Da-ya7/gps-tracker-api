"""Associate vehicles with routes and allow shared assignments.

Revision ID: 7c91e43a2d10
Revises: 2f3a5c9e8b41
"""
import warnings
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "7c91e43a2d10"
down_revision: Union[str, None] = "2f3a5c9e8b41"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _normalize_existing_emails() -> None:
    connection = op.get_bind()
    users = connection.execute(
        sa.text("SELECT id, email FROM users ORDER BY id")
    ).all()
    skipped = 0
    for user_id, email in users:
        normalized_email = email.lower()
        if normalized_email == email:
            continue
        conflict = connection.execute(
            sa.text(
                "SELECT id FROM users "
                "WHERE LOWER(email) = LOWER(:email) AND id <> :user_id LIMIT 1"
            ),
            {"email": normalized_email, "user_id": user_id},
        ).first()
        if conflict is not None:
            skipped += 1
            continue
        connection.execute(
            sa.text("UPDATE users SET email = :email WHERE id = :user_id"),
            {"email": normalized_email, "user_id": user_id},
        )
    if skipped:
        warnings.warn(
            f"Skipped lowercasing {skipped} existing email(s) because of "
            "case-insensitive conflicts.",
            RuntimeWarning,
            stacklevel=2,
        )


def upgrade() -> None:
    op.create_index(
        "ix_assignments_vehicle_id",
        "assignments",
        ["vehicle_id"],
        unique=False,
    )
    op.add_column(
        "vehicles",
        sa.Column("route_id", sa.Integer(), nullable=True),
    )
    op.execute(
        sa.text(
            "UPDATE vehicles AS vehicle "
            "JOIN assignments AS assignment ON assignment.vehicle_id = vehicle.id "
            "SET vehicle.route_id = assignment.route_id"
        )
    )
    op.create_foreign_key(
        "fk_vehicles_route_id_routes",
        "vehicles",
        "routes",
        ["route_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_vehicles_route_id", "vehicles", ["route_id"])
    op.drop_constraint(
        "uq_assignments_vehicle_id",
        "assignments",
        type_="unique",
    )
    _normalize_existing_emails()


def downgrade() -> None:
    connection = op.get_bind()
    shared_vehicle = connection.execute(
        sa.text(
            "SELECT vehicle_id FROM assignments "
            "GROUP BY vehicle_id HAVING COUNT(*) > 1 LIMIT 1"
        )
    ).first()
    if shared_vehicle is not None:
        raise RuntimeError(
            "Cannot downgrade route/shared-vehicle migration while multiple "
            "users share a vehicle; reassign users before downgrading."
        )

    op.create_unique_constraint(
        "uq_assignments_vehicle_id",
        "assignments",
        ["vehicle_id"],
    )
    op.drop_index("ix_assignments_vehicle_id", table_name="assignments")
    op.drop_constraint(
        "fk_vehicles_route_id_routes",
        "vehicles",
        type_="foreignkey",
    )
    op.drop_index("ix_vehicles_route_id", table_name="vehicles")
    op.drop_column("vehicles", "route_id")
