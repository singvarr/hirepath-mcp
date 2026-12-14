import uuid

from sqlalchemy import CheckConstraint, String, UniqueConstraint, func, select
from sqlalchemy.engine.default import DefaultExecutionContext
from sqlalchemy.orm import Mapped, mapped_column

from hirepath_mcp.db.base import Base


def _next_version(context: DefaultExecutionContext) -> int:
    """Next per-user version: the user's highest version + 1, starting at 1.

    Two concurrent uploads for one user can compute the same number; the unique
    (user_id, version) constraint rejects the second insert instead of storing a duplicate.
    """
    # SQLAlchemy ships this method without annotations.
    user_id = context.get_current_parameters()["user_id"]  # type: ignore[no-untyped-call]
    max_version = context.connection.execute(
        select(func.max(CV.version)).where(CV.user_id == user_id)
    ).scalar()
    return (max_version or 0) + 1


class CV(Base):
    __tablename__ = "cvs"
    __table_args__ = (
        UniqueConstraint("user_id", "version", name="uq_cvs_user_id_version"),
        CheckConstraint("version > 0", name="version_positive"),
    )

    # No separate index: uq_cvs_user_id_version leads with user_id and serves lookups by user.
    user_id: Mapped[uuid.UUID] = mapped_column()
    # Path of the uploaded file in storage, without scheme/host (e.g. "cvs/<user_id>/<uuid>.pdf"),
    # so the storage host can change without rewriting rows.
    file_key: Mapped[str] = mapped_column(String(1024), unique=True)
    version: Mapped[int] = mapped_column(default=_next_version)
