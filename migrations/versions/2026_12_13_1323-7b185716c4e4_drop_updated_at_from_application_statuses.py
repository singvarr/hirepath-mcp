"""drop updated_at from application_statuses

Revision ID: 7b185716c4e4
Revises: c4f2a9e1b7d3
Create Date: 2026-12-13 13:23:44.666967

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "7b185716c4e4"
down_revision: Union[str, Sequence[str], None] = "c4f2a9e1b7d3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # A status change is written once and never updated, so it needs only created_at.
    op.drop_column("application_statuses", "updated_at")


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column(
        "application_statuses",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
