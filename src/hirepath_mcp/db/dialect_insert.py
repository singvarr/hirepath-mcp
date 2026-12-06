from collections.abc import Callable
from typing import Any

from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncEngine

DialectInsert = Callable[[Any], postgresql.Insert | sqlite.Insert]
"""A dialect-specific `insert()`: unlike the generic one, it supports `on_conflict_do_*`."""

_DIALECT_INSERTS: dict[str, DialectInsert] = {
    "postgresql": postgresql.insert,
    "sqlite": sqlite.insert,
}


def get_dialect_insert(engine: AsyncEngine) -> DialectInsert:
    """Return the `insert()` construct matching the engine's dialect."""
    try:
        return _DIALECT_INSERTS[engine.dialect.name]
    except KeyError:
        raise ValueError(f"Unsupported database dialect: {engine.dialect.name}") from None
