from __future__ import annotations

import base64
import json
from datetime import datetime
from typing import Any, Optional, TypeVar
from uuid import UUID

from sqlalchemy import Select, and_, desc, or_
from sqlalchemy.ext.asyncio import AsyncSession

from hirepath_mcp.db.base import Base
from hirepath_mcp.db.models import CursorPage
from hirepath_mcp.db.constants.default_pagination_limit import DEFAULT_PAGINATION_LIMIT

T = TypeVar("T", bound=Base)


class CursorPaginator:
    """Keyset pagination over any ORM entity with `created_at` and `id` columns."""

    def __init__(self, session: AsyncSession):
        self._session = session

    @staticmethod
    def encode_cursor(created_at: datetime, item_id: UUID) -> str:
        payload = json.dumps({"timestamps": created_at.isoformat(), "id": str(item_id)}).encode()

        return base64.urlsafe_b64encode(payload).decode()

    @staticmethod
    def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
        try:
            raw = base64.urlsafe_b64decode(cursor.encode())
            data = json.loads(raw)

            return datetime.fromisoformat(data["timestamps"]), UUID(data["id"])
        except Exception as exception:
            raise ValueError("Invalid cursor") from exception

    @staticmethod
    def _entity_of(stmt: Select[Any]) -> type[Base]:
        """Infer the ORM model from a statement like `select(Model)`."""
        descriptions = stmt.column_descriptions
        entity = descriptions[0].get("entity") if len(descriptions) == 1 else None

        if (
            not isinstance(entity, type)
            or not issubclass(entity, Base)
            or descriptions[0]["expr"] is not entity
        ):
            raise TypeError(
                "Cursor pagination expects a statement selecting exactly one ORM entity"
            )

        return entity

    async def paginate(
        self,
        stmt: Select[T],
        limit: int = DEFAULT_PAGINATION_LIMIT,
        cursor: Optional[str] = None,
    ) -> CursorPage[T]:
        model = CursorPaginator._entity_of(stmt)

        stmt = stmt.order_by(None).order_by(desc(model.created_at), desc(model.id))

        if cursor:
            last_timestamp, last_id = CursorPaginator.decode_cursor(cursor)
            stmt = stmt.where(
                or_(
                    model.created_at < last_timestamp,
                    and_(model.created_at == last_timestamp, model.id < last_id),
                )
            )

        rows = list((await self._session.scalars(stmt.limit(limit + 1))).all())
        has_next = len(rows) > limit
        items = rows[:limit]

        next_cursor = (
            CursorPaginator.encode_cursor(items[-1].created_at, items[-1].id)
            if has_next and items
            else None
        )

        return CursorPage(items=items, has_next=has_next, next_cursor=next_cursor)
