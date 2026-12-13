"""add accepted to applications.status check constraint

Revision ID: e5d8b3a6c912
Revises: 7b185716c4e4
Create Date: 2026-12-13 14:00:00.000000

"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5d8b3a6c912"
down_revision: Union[str, Sequence[str], None] = "7b185716c4e4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_STATUSES = ("wishlist", "applied", "interviewing", "offer", "rejected", "withdrawn")
NEW_STATUSES = ("wishlist", "applied", "interviewing", "offer", "accepted", "rejected", "withdrawn")


def _status_check(statuses: tuple[str, ...]) -> str:
    return "status IN (" + ", ".join(f"'{s}'" for s in statuses) + ")"


def upgrade() -> None:
    """Upgrade schema."""
    # ACCEPTED was added to ApplicationStatus after the table was created; autogenerate doesn't
    # compare CHECK constraints, so the non-native enum's constraint kept the old value list.
    op.drop_constraint(op.f("ck_applications_status"), "applications", type_="check")
    op.create_check_constraint(
        op.f("ck_applications_status"), "applications", _status_check(NEW_STATUSES)
    )


def downgrade() -> None:
    """Downgrade schema."""
    # Fails while any application is 'accepted': move those rows first, the data is not guessed.
    op.drop_constraint(op.f("ck_applications_status"), "applications", type_="check")
    op.create_check_constraint(
        op.f("ck_applications_status"), "applications", _status_check(OLD_STATUSES)
    )
