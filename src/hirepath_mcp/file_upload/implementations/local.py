import asyncio
import uuid
from pathlib import Path, PurePosixPath

from hirepath_mcp.file_upload.model import UploadedFile
from hirepath_mcp.file_upload.storage import FileStorage


class LocalFileStorage(FileStorage):
    """Stores files in a folder on the local disk (development; production uses cloud storage)."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    async def save(self, file: UploadedFile, directory: str = "") -> str:
        # The client's filename is never used as a path: only its extension is kept.
        extension = PurePosixPath(file.filename).suffix.lower()
        key = str(PurePosixPath(directory, f"{uuid.uuid4().hex}{extension}"))
        path = self._path(key)
        await asyncio.to_thread(self._write, path, file.content)
        return key

    async def read(self, key: str) -> bytes:
        return await asyncio.to_thread(self._path(key).read_bytes)

    async def remove(self, key: str) -> None:
        await asyncio.to_thread(self._path(key).unlink, missing_ok=True)

    async def exists(self, key: str) -> bool:
        return await asyncio.to_thread(self._path(key).is_file)

    def _path(self, key: str) -> Path:
        """Map a key onto a path inside the root, refusing keys that would escape it."""
        path = (self._root / key).resolve()
        if not path.is_relative_to(self._root) or path == self._root:
            raise ValueError(f"Invalid file key: {key!r}")
        return path

    @staticmethod
    def _write(path: Path, content: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        # "xb": never overwrite an existing file, even on a key collision.
        with path.open("xb") as f:
            f.write(content)
