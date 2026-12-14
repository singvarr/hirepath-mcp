from abc import ABC, abstractmethod
from pathlib import PurePosixPath

from hirepath_mcp.file_upload.model import FileValidationError, UploadedFile, ValidationConfig


class FileStorage(ABC):
    """Contract for storing uploaded files"""

    @abstractmethod
    async def save(self, file: UploadedFile, directory: str = "") -> str:
        """Store the file under a new unique key inside `directory` and return that key."""

    @abstractmethod
    async def read(self, key: str) -> bytes:
        """Return the content stored under `key`; raise FileNotFoundError if there is none."""

    @abstractmethod
    async def remove(self, key: str) -> None:
        """Delete the file stored under `key`; does nothing if there is none."""

    @abstractmethod
    async def exists(self, key: str) -> bool:
        """Whether a file is stored under `key`."""

    def validate(self, file: UploadedFile, validation_config: ValidationConfig) -> None:
        """Raise FileValidationError if the file breaks any rule in `validation_config`."""
        extension = PurePosixPath(file.filename).suffix.lstrip(".").lower()

        if extension != validation_config.required_extension:
            raise FileValidationError(
                f"Expected a .{validation_config.required_extension} file, "
                f"got {file.filename!r}"
            )

        size = len(file.content)

        if size == 0:
            raise FileValidationError("File is empty")
        if size > validation_config.max_size_bytes:
            raise FileValidationError(
                f"File is {size} bytes, the limit is {validation_config.max_size_bytes} bytes"
            )
