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
from hirepath_mcp.db.cursor_paginator import CursorPaginator
from hirepath_mcp.db.models import CursorPage
from hirepath_mcp.applications.constants.application_status import (
    ApplicationStatus,
    STATUS_TRANSITIONS,
)
from hirepath_mcp.applications.filters import ApplicationFilterSet
from hirepath_mcp.applications.models import (
    ACTIVE_APPLICATION_UNIQUE_INDEX,
    Application,
    ApplicationStatusChange,
)
from hirepath_mcp.db import DialectInsert


class ApplicationService:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        user_id: UUID,
        insert: DialectInsert,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._insert = insert

        self._user_id = user_id

    async def add_application(self, input: CreateApplicationPayload) -> CreateApplicationResponse:
        new_id = uuid4()

        stmt = self._insert(Application).values(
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

    async def update_application_status(
        self,
        input: UpdateApplicationStatusPayload,
    ) -> MCPResponse[ApplicationDetails]:
        async with self._sessionmaker() as session:
            application = await session.scalar(
                select(Application).where(Application.id == input.id)
            )

            if not application:
                return ErrorResponse(reason="Application not found")

            if (
                not STATUS_TRANSITIONS[application.status]
                or input.status not in STATUS_TRANSITIONS[application.status]
            ):
                return ErrorResponse(
                    reason=f"Cannot transfer application from {application.status} to {input.status}"
                )

            application.status = input.status
            session.add(ApplicationStatusChange(application_id=application.id, status=input.status))

            await session.commit()
            # updated_at is set by the database (onupdate), so it's expired after the commit.
            await session.refresh(application)

        return ApplicationDetails.model_validate(application)

    async def search_applications(
        self, input: SearchApplicationsInput
    ) -> CursorPage[ApplicationDetails]:
        base_stmt = select(Application).where(Application.user_id == self._user_id)
        # exclude_none: the filters don't skip None themselves (InFilter would emit `IN (NULL)`).
        filters = input.filters.model_dump(exclude_none=True)

        if filters:
            stmt = ApplicationFilterSet(base_stmt).filter_query(filters)
        else:
            stmt = base_stmt

        async with self._sessionmaker() as session:
            page = await CursorPaginator(session).paginate(
                stmt, limit=input.limit, cursor=input.cursor
            )

        return CursorPage[ApplicationDetails](
            items=[ApplicationDetails.model_validate(item) for item in page.items],
            has_next=page.has_next,
            next_cursor=page.next_cursor,
        )

    async def get_pipeline_stats(self) -> MCPResponse[list[ApplicationStats]]:
        async with self._sessionmaker() as session:
            result = await session.scalar(
                select(Application.status, func.count(Application.id).label("count")).group_by(
                    Application.status
                )
            )

            return result
