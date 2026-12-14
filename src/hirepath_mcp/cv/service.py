from uuid import UUID

from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hirepath_mcp.cv.constants.validation_config import CV_VALIDATION_CONFIG
from hirepath_mcp.cv.dto import CurrentCV, CVDetails, UploadCVPayload
from hirepath_mcp.cv.models import CV
from hirepath_mcp.file_upload.model import FileValidationError, UploadedFile
from hirepath_mcp.file_upload.storage import FileStorage


class CVService:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        user_id: UUID,
        storage: FileStorage,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._user_id = user_id
        self._storage = storage

    async def upload_cv(self, input: UploadCVPayload) -> CVDetails:
        file = UploadedFile(filename=input.filename, content=input.content.encode("utf-8"))

        try:
            self._storage.validate(file, CV_VALIDATION_CONFIG)
        except FileValidationError as e:
            raise ToolError(str(e)) from e

        key = await self._storage.save(file, directory=f"cv/{self._user_id}")

        try:
            async with self._sessionmaker() as session:
                cv = CV(user_id=self._user_id, file_key=key)
                session.add(cv)
                await session.commit()
        except BaseException as e:
            # No row points at the file, so it would never be read or cleaned up.
            await self._storage.remove(key)
            if isinstance(e, IntegrityError):
                # Another upload took the same version number at the same moment.
                raise ToolError("Another CV upload happened at the same time. Try again") from e
            raise

        return CVDetails.model_validate(cv)

    async def get_current_cv(self) -> CurrentCV:
        async with self._sessionmaker() as session:
            cv = await session.scalar(
                select(CV).where(CV.user_id == self._user_id).order_by(CV.version.desc()).limit(1)
            )

        if cv is None:
            raise ToolError("No CV is uploaded. Upload one with the upload_cv tool")

        try:
            content = await self._storage.read(cv.file_key)
        except FileNotFoundError as e:
            raise ToolError(
                f"The file of CV version {cv.version} is missing. Upload the CV again"
            ) from e

        return CurrentCV(
            id=cv.id,
            version=cv.version,
            created_at=cv.created_at,
            content=content.decode("utf-8"),
        )
