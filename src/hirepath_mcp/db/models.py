from typing import Generic, TypeVar, Optional

from pydantic import BaseModel

T = TypeVar("T")


class CursorPage(BaseModel, Generic[T]):
    items: list[T]
    has_next: bool
    next_cursor: Optional[str] = None
