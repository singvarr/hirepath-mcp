from collections.abc import Sequence
from typing import Any, TypeVar

from sqlalchemy import ColumnElement, Select

from hirepath_mcp.app.dto import Comparator, Filter

T = TypeVar("T")


def _as_sequence(value: Any, comparator: Comparator) -> Sequence[Any]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ValueError(f"{comparator} filter expects a list of values")

    return value


def _build_condition(column: ColumnElement[Any], filter_: Filter[Any]) -> ColumnElement[bool]:
    value = filter_.value

    match filter_.comparator:
        case Comparator.EQ:
            return column == value
        case Comparator.NE:
            return column != value
        case Comparator.GT:
            return column > value
        case Comparator.LT:
            return column < value
        case Comparator.GTE:
            return column >= value
        case Comparator.LTE:
            return column <= value
        case Comparator.IN:
            return column.in_(_as_sequence(value, filter_.comparator))
        case Comparator.NIN:
            return column.not_in(_as_sequence(value, filter_.comparator))
        case Comparator.BETWEEN:
            bounds = _as_sequence(value, filter_.comparator)
            if len(bounds) != 2:
                raise ValueError("BETWEEN filter expects exactly two values")

            return column.between(bounds[0], bounds[1])

    raise ValueError(f"Unsupported comparator: {filter_.comparator}")


def apply_filter(
    stmt: Select[T],
    column: ColumnElement[Any],
    filter_: Filter[Any],
) -> Select[T]:
    """Return `stmt` narrowed by `filter_` applied to `column`."""
    return stmt.where(_build_condition(column, filter_))
