from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hirepath_mcp.app.dto import ErrorResponse, MCPResponse
from hirepath_mcp.applications.dto import (
    ApplicationDetails,
    ApplicationStats,
    CreateApplicationPayload,
    CreateApplicationResponse,
    UpdateApplicationStatusPayload,
    SearchApplicationsInput,
)
from hirepath_mcp.db.models import CursorPage
from hirepath_mcp.applications.models import (
    ACTIVE_APPLICATION_UNIQUE_INDEX,
    Application,
    ApplicationStatus,
)
from hirepath_mcp.db import SQL_DIALECT_INSERTS


class ApplicationService:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        user_id: UUID,
        dialect_name: str,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._dialect_name = dialect_name

        self._user_id = user_id

    async def add_application(self, input: CreateApplicationPayload) -> CreateApplicationResponse:
        insert = SQL_DIALECT_INSERTS[self._dialect_name]

        new_id = uuid4()

        stmt = insert(Application).values(
            **input.model_dump(),
            id=new_id,
            status=ApplicationStatus.APPLIED,
            user_id=self._user_id,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=list(ACTIVE_APPLICATION_UNIQUE_INDEX.columns),
            index_where=ACTIVE_APPLICATION_UNIQUE_INDEX.dialect_options["postgresql"]["where"],
            # This is no-op DO UPDATE (role already equals excluded.role) exists only so RETURNING
            # yields the conflicting row in the same atomic statement: no follow-up SELECT, no
            # TOCTOU window. onupdate (updated_at) is not applied to ON CONFLICT updates, so the row
            # comes back unchanged.
            set_={"role": stmt.excluded.role},
        ).returning(Application)

        async with self._sessionmaker() as session:
            application = (await session.execute(stmt)).scalar_one()
            await session.commit()

        return CreateApplicationResponse(
            is_created=application.id == new_id,
            result=ApplicationDetails.model_validate(application),
        )

    async def update_application_status(self, input: UpdateApplicationStatusPayload) -> None:
        status_positions = list(enumerate(ApplicationStatus))
        update_status_position = next(
            position
            for position, status in status_positions
            if status == input.status
        )

        async with self._sessionmaker() as session:
            application = await session.scalar(
                select(Application).where(Application.id == input.id)
            )

            if not application:
                return ErrorResponse(reason="Application not found")

            application_status_position = next(
                position for position, status in status_positions if status == application.status
            )

            if update_status_position >= application_status_position:
                return ErrorResponse(
                    reason=f"Cannot transfer application from {application.status} to {input.status}"
                )

            application.status = input.status

            await session.commit()

            # return application

    async def search_applications(self, input: SearchApplicationsInput) -> CursorPage[Application]:
        pass

    async def get_pipeline_stats(self) -> MCPResponse[list[ApplicationStats]]:
        async with self._sessionmaker() as session:
            result = await session.scalar(
                select(Application.status, func.count(Application.id).label("count")).group_by(
                    Application.status
                )
            )

            return result
