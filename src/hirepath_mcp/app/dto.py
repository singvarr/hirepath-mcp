from typing import Optional, TypeVar, Union

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    is_error: bool = Field(default=True, description="Indicated error response")
    reason: str = Field(description="Failure reason")
    payload: Optional[dict] = Field(
        default=None,
        description="Extra details about failed operation",
    )


T = TypeVar("T")

MCPResponse = Union[T, ErrorResponse]
