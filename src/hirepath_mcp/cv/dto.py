import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class UploadCVPayload(BaseModel):
    filename: str = Field(
        min_length=1, max_length=255, description="Name of the CV file, must end with .md"
    )
    content: str = Field(description="Full Markdown text of the CV")


class CVDetails(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    version: int = Field(description="Per-user CV version; the highest one is the current CV")
    created_at: datetime


class CurrentCV(CVDetails):
    content: str = Field(description="Markdown text of the CV")
