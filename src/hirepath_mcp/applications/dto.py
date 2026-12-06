import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field, ConfigDict, field_validator

from hirepath_mcp.applications.models import ApplicationStatus
from hirepath_mcp.app.constants.max_applications_per_page import MAX_APPLICATIONS_PER_PAGE
from hirepath_mcp.app.dto import Filter
from hirepath_mcp.db.constants.default_pagination_limit import DEFAULT_PAGINATION_LIMIT


class CreateApplicationPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    company: str = Field(min_length=1, max_length=200, description="Company name")
    role: str = Field(min_length=1, max_length=200, description="Job title / role")
    url: str | None = Field(default=None, max_length=2048, description="Link to the job posting")
    applied_on: date | None = Field(default=None, description="Date the application was submitted")

    @field_validator("company")
    @classmethod
    def normalize_company(cls, value: str) -> str:
        return value.lower()


class UpdateApplicationStatusPayload(BaseModel):
    id: uuid.UUID = Field(description="Application ID")
    status: ApplicationStatus = Field(description="New application status")


class ApplicationStats(BaseModel):
    status: ApplicationStatus
    count: int = Field(description="Application count of each status")


class ApplicationDetails(BaseModel):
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


class CreateApplicationResponse(BaseModel):
    is_created: bool
    result: ApplicationDetails


class SearchApplicationsInput(BaseModel):
    filters: list[Filter] = []
    limit: int = Field(default=DEFAULT_PAGINATION_LIMIT, ge=1, le=MAX_APPLICATIONS_PER_PAGE)

