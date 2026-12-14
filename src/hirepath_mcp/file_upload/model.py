from pydantic import BaseModel, ConfigDict, Field, field_validator


class UploadedFile(BaseModel):
    """A file received from a client, held in memory."""

    model_config = ConfigDict(frozen=True)

    filename: str = Field(min_length=1)
    content: bytes


class ValidationConfig(BaseModel):
    """Criteria an uploaded file must meet."""

    model_config = ConfigDict(frozen=True)

    # Without the dot, case-insensitive: "pdf" accepts "cv.PDF".
    required_extension: str = Field(min_length=1)
    max_size_bytes: int = Field(gt=0)

    @field_validator("required_extension")
    @classmethod
    def _normalize_extension(cls, value: str) -> str:
        return value.lstrip(".").lower()


class FileValidationError(ValueError):
    """The file does not meet its ValidationConfig."""
