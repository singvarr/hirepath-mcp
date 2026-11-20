import base64
import json
from datetime import datetime
from uuid import UUID
from sqlalchemy import and_, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession


class CursorPagination:
    @staticmethod
    def encode_cursor(created_at: datetime, item_id: UUID) -> str:
        payload = json.dumps({"timestamps": created_at.isoformat(), "id": item_id}).encode()

        return base64.urlsafe_b64encode(payload).decode()

    @staticmethod
    def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
        try:
            raw = base64.urlsafe_b64decode(cursor.encode())
            data = json.loads(raw)

            return datetime.fromisoformat(data["timestamps"]), UUID(data["id"])
        except Exception as exception:
            raise ValueError("Invalid cursor") from exception


async def list_items(
    session: AsyncSession,
    limit: int = 20,
    cursor: str | None = None,
) -> dict:
    stmt = select(Item).order_by(desc(Item.created_at), desc(Item.id))

    if cursor:
        last_ts, last_id = CursorPagination.decode_cursor(cursor)
        # For DESC order, fetch rows strictly "after" the cursor point:
        # either earlier timestamp, or same timestamp with smaller id
        stmt = stmt.where(
            or_(
                Item.created_at < last_ts,
                and_(Item.created_at == last_ts, Item.id < last_id),
            )
        )

    rows = list((await session.scalars(stmt.limit(limit + 1))).all())
    has_next = len(rows) > limit
    items = rows[:limit]

    next_cursor = (
        encode_cursor(items[-1].created_at, items[-1].id)
        if has_next and items
        else None
    )

    return {
        "items": items,
        "next_cursor": next_cursor,
        "has_next": has_next,
    }

