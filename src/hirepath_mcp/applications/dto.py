import uuid
from abc import ABC
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, Field, ConfigDict, StringConstraints, computed_field

from hirepath_mcp.applications.constants.application_status import ApplicationStatus
from hirepath_mcp.app.constants.resource_uri_schemas import RESOURCE_URI_SCHEMAS
from hirepath_mcp.app.constants.max_applications_per_page import MAX_APPLICATIONS_PER_PAGE
from hirepath_mcp.db.constants.default_pagination_limit import DEFAULT_PAGINATION_LIMIT

CompanyName = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=200)
]
"""A company name as stored: stripped and lowercased, so lookups match regardless of case."""


class CreateApplicationPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    company: CompanyName = Field(description="Company name")
    role: str = Field(
        min_length=1,
        max_length=200,
        description="Job title / role",
        strip_whitespace=True,
        to_lower=True,
    )
    url: str | None = Field(default=None, max_length=2048, description="Link to the job posting")


class UpdateApplicationStatusPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID = Field(description="Application ID")
    status: ApplicationStatus = Field(description="New application status")


class ApplicationStats(BaseModel):
    status: ApplicationStatus
    count: int = Field(description="Application count of each status")


class PipelineStats(BaseModel):
    statuses: list[ApplicationStats] = Field(description="Application count per status")
    average_response_days: float | None = Field(
        description=(
            "Average days from applying to the first response (interviewing or rejected); "
            "null if no application has had a response yet"
        )
    )


class ApplicationBase(BaseModel, ABC):
    """Fields shared by every application DTOs"""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    company: str = Field(max_length=200)
    role: str = Field(max_length=200)
    status: ApplicationStatus
    url: str | None = Field(default=None, max_length=2048)
    notes: str | None = None
    applied_on: date | None = None
    created_at: datetime
    updated_at: datetime


class ApplicationStatusChangeDetails(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: ApplicationStatus
    created_at: datetime = Field(description="When the application moved to this status")


class ApplicationDetails(ApplicationBase):
    @computed_field(description="URI of the application resource, with its full status history")
    @property
    def resource_link(self) -> str:
        return RESOURCE_URI_SCHEMAS["application"].format(id=self.id)


class ApplicationWithHistory(ApplicationBase):
    history: list[ApplicationStatusChangeDetails] = Field(
        description="Status history sorted by creation date"
    )


class CreateApplicationResponse(BaseModel):
    is_created: bool
    result: ApplicationDetails


class ApplicationFilters(BaseModel):
    """Field names match `ApplicationFilterSet` filters; unset (None) fields aren't applied."""

    model_config = ConfigDict(extra="forbid")

    company: CompanyName | None = Field(default=None, description="Exact company name")
    applied_between: tuple[date, date] | None = Field(
        default=None,
        description="Inclusive (from, to) range of the date the application was submitted",
    )
    statuses: list[ApplicationStatus] | None = Field(
        default=None, min_length=1, description="Match any of these statuses"
    )


class SearchApplicationsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filters: ApplicationFilters = Field(
        default_factory=ApplicationFilters,
        description="Filters combined with AND; unset filters aren't applied",
    )
    limit: int = Field(
        default=DEFAULT_PAGINATION_LIMIT,
        ge=1,
        le=MAX_APPLICATIONS_PER_PAGE,
        description="Maximum amount of items returned",
    )
    cursor: str | None = Field(default=None, description="next_cursor from the previous page")
