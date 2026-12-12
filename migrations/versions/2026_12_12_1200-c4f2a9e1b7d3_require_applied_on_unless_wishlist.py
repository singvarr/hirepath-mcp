"""require applied_on for every status except wishlist

Revision ID: c4f2a9e1b7d3
Revises: a3c1e7d94b20
Create Date: 2026-12-12 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4f2a9e1b7d3"
down_revision: Union[str, Sequence[str], None] = "a3c1e7d94b20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Backfill rows that would violate the new constraint with the date the application left
    # WISHLIST (its first non-wishlist status change), falling back to the row's creation date.
    op.execute("""
        UPDATE applications AS a
        SET applied_on = COALESCE(
            (
                SELECT MIN(s.created_at)::date
                FROM application_statuses AS s
                WHERE s.application_id = a.id AND s.status <> 'wishlist'
            ),
            a.created_at::date
        )
        WHERE a.status <> 'wishlist' AND a.applied_on IS NULL
        """)
    op.create_check_constraint(
        op.f("ck_applications_applied_on_required_unless_wishlist"),
        "applications",
        "status = 'wishlist' OR applied_on IS NOT NULL",
    )


def downgrade() -> None:
    """Downgrade schema."""
    # The backfilled dates are kept: they are valid data without the constraint too.
    op.drop_constraint(
        op.f("ck_applications_applied_on_required_unless_wishlist"),
        "applications",
        type_="check",
    )
