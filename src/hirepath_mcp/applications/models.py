import uuid
from datetime import date, datetime
from typing import cast

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from hirepath_mcp.applications.constants.application_status import (
    INACTIVE_STATUSES,
    ApplicationStatus,
)
from hirepath_mcp.db.base import Base

ACTIVE_APPLICATION_PREDICATE = text(
    "status NOT IN (" + ", ".join(f"'{s.value}'" for s in INACTIVE_STATUSES) + ")"
)


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        Index("ix_cursor_key", "created_at", "id"),
        # Leaving WISHLIST stamps applied_on; only a WISHLIST row may be without that date.
        CheckConstraint(
            f"status = '{ApplicationStatus.WISHLIST.value}' OR applied_on IS NOT NULL",
            name="applied_on_required_unless_wishlist",
        ),
        # Partial unique index: one active application per (user, company, role).
        Index(
            "uq_applications_user_id_company_role_active",
            "user_id",
            "company",
            "role",
            unique=True,
            postgresql_where=ACTIVE_APPLICATION_PREDICATE,
            sqlite_where=ACTIVE_APPLICATION_PREDICATE,  # tests run on SQLite
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    company: Mapped[str] = mapped_column(String(200), index=True)
    role: Mapped[str] = mapped_column(String(200))
    status: Mapped[ApplicationStatus] = mapped_column(
        # VARCHAR + CHECK instead of a native PG enum: adding a status later is a simple migration.
        Enum(
            ApplicationStatus,
            name="status",
            native_enum=False,
            create_constraint=True,
            length=32,
            values_callable=lambda e: [m.value for m in e],
        ),
        default=ApplicationStatus.WISHLIST,
        server_default=ApplicationStatus.WISHLIST.value,
        index=True,
    )
    url: Mapped[str | None] = mapped_column(String(2048))
    notes: Mapped[str | None] = mapped_column(Text)
    applied_on: Mapped[date | None] = mapped_column(Date, default=None)

    history: Mapped[list["ApplicationStatusChange"]] = relationship(
        order_by="ApplicationStatusChange.created_at",
        lazy="raise",
        passive_deletes=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), sort_order=2
    )


# The partial unique index as declared above: upserts read their ON CONFLICT target from it,
# since Postgres can only infer a partial index from its columns + predicate, not by name.
ACTIVE_APPLICATION_UNIQUE_INDEX = next(
    ix
    for ix in cast(Table, Application.__table__).indexes
    if ix.name == "uq_applications_user_id_company_role_active"
)


class ApplicationStatusChange(Base):
    __tablename__ = "application_statuses"
    __table_args__ = (
        UniqueConstraint(
            "application_id", "status", name="uq_application_statuses_application_id_status"
        ),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE")
    )
    status: Mapped[ApplicationStatus] = mapped_column(
        Enum(
            ApplicationStatus,
            name="application_status_status",
            native_enum=False,
            create_constraint=True,
            length=32,
            values_callable=lambda e: [m.value for m in e],
        ),
    )
