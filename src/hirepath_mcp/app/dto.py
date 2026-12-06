from enum import StrEnum
from typing import Generic, Optional, TypeVar, Union

from pydantic import BaseModel, Field

T = TypeVar("T")


class Comparator(StrEnum):
    EQ = "EQ"
    NE = "NE"
    BETWEEN = "BETWEEN"
    GT = "GT"
    LT = "LT"
    GTE = "GTE"
    LTE = "LTE"
    IN = "IN"
    NIN = "NIN"


class Filter(BaseModel, Generic[T]):
    value: T
    comparator: Comparator


class ErrorResponse(BaseModel):
    is_error: bool = Field(default=True, description="Indicated error response")
    reason: str = Field(description="Failure reason")
    payload: Optional[dict] = Field(
        default=None,
        description="Extra details about failed operation",
    )


MCPResponse = Union[T, ErrorResponse]
