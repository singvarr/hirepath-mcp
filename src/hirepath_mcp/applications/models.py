import enum
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Enum, Index, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from hirepath_mcp.db import Base


class ApplicationStatus(enum.StrEnum):
    WISHLIST = "wishlist"
    APPLIED = "applied"
    INTERVIEWING = "interviewing"
    OFFER = "offer"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


# Closed applications don't block re-applying to the same role at the same company.
INACTIVE_STATUSES = (ApplicationStatus.REJECTED, ApplicationStatus.WITHDRAWN)
ACTIVE_APPLICATION_PREDICATE = text(
    "status NOT IN (" + ", ".join(f"'{s.value}'" for s in INACTIVE_STATUSES) + ")"
)


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        Index("ix_cursor_key", "created_at", "id"),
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

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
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
    applied_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# The partial unique index as declared above: upserts read their ON CONFLICT target from it,
# since Postgres can only infer a partial index from its columns + predicate, not by name.
ACTIVE_APPLICATION_UNIQUE_INDEX = next(
    ix
    for ix in Application.__table__.indexes
    if ix.name == "uq_applications_user_id_company_role_active"
)
