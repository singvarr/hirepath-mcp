import uuid
from datetime import date, datetime
from abc import ABC
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    computed_field,
    Field,
    model_validator,
    StringConstraints,
)

from hirepath_mcp.applications.constants.application_status import (
    ApplicationStatus,
    STATUS_TRANSITIONS,
)
from hirepath_mcp.app.constants.max_applications_per_page import MAX_APPLICATIONS_PER_PAGE
from hirepath_mcp.db.constants.default_pagination_limit import DEFAULT_PAGINATION_LIMIT
from hirepath_mcp.app.constants.resource_uri_schemas import RESOURCE_URI_SCHEMAS

CompanyName = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=200)
]
"""A company name as stored: stripped and lowercased, so lookups match regardless of case."""

RoleName = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=200)
]
"""A job title / role as stored: stripped and lowercased."""


class CreateApplicationPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    company: CompanyName = Field(description="Company name")
    role: RoleName = Field(description="Job title / role")
    url: str | None = Field(default=None, max_length=2048, description="Link to the job posting")
    status: Literal[ApplicationStatus.WISHLIST, ApplicationStatus.APPLIED] = Field(
        default=ApplicationStatus.WISHLIST,
        description="Initial application status",
    )
    applied_on: date | None = Field(
        default=None,
        description=(
            "Date the application was submitted; only for the applied status, defaults to today"
        ),
    )

    @model_validator(mode="after")
    def _applied_on_only_for_applied(self) -> Self:
        if self.applied_on and self.status != ApplicationStatus.APPLIED:
            raise ValueError(
                f"applied_on can only be set with status {ApplicationStatus.APPLIED}, "
                f"not {self.status}"
            )
        return self


class UpdateApplicationStatusPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID = Field(description="Application ID")
    status: Literal[
        ApplicationStatus.INTERVIEWING,
        ApplicationStatus.OFFER,
        ApplicationStatus.ACCEPTED,
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
    ] = Field(description="New application status")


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

    @computed_field(description="Statuses this application can move to; null if it is final")
    @property
    def allowed_status_transitions(self) -> tuple[ApplicationStatus, ...] | None:
        return STATUS_TRANSITIONS[self.status]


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

    company: CompanyName | None = Field(
        default=None,
        description="Searches by partial match of company name",
    )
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
