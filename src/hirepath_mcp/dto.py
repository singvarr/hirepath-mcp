import uuid
from datetime import date
from typing import Optional, TypeVar, Union

from pydantic import BaseModel, Field

from hirepath_mcp.models import ApplicationStatus


class CreateApplicationPayload(BaseModel):
    company: str = Field(min_length=1, max_length=200, description="Company name")
    role: str = Field(min_length=1, max_length=200, description="Job title / role")
    url: str | None = Field(default=None, max_length=2048, description="Link to the job posting")
    applied_on: date | None = Field(default=None, description="Date the application was submitted")


class UpdateApplicationStatusPayload(BaseModel):
    id: uuid.UUID = Field(description="Application ID")
    status: ApplicationStatus = Field(description="New application status")


class ErrorResponse(BaseModel):
    is_error: bool = Field(default=True, description="Indicated error response")
    reason: str = Field(description="Failure reason")
    payload: Optional[dict] = Field(
        default=None,
        description="Extra details about failed operation",
    )


class ApplicationStats(BaseModel):
    status: ApplicationStatus
    count: int = Field(description="Application count of each status")


T = TypeVar(name="T")

MCPResponse = Union[T, ErrorResponse]
