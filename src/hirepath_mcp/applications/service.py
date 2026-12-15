from datetime import date
from statistics import fmean
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from mcp.server.mcpserver.exceptions import ToolError

from hirepath_mcp.applications.dto import (
    ApplicationDetails,
    ApplicationStats,
    CreateApplicationPayload,
    CreateApplicationResponse,
    PipelineStats,
    UpdateApplicationStatusPayload,
    SearchApplicationsInput,
    ApplicationWithHistory,
)
from hirepath_mcp.db.cursor_paginator import CursorPaginator
from hirepath_mcp.db.models import CursorPage
from hirepath_mcp.applications.constants.application_status import (
    ApplicationStatus,
    INACTIVE_STATUSES,
    STATUS_TRANSITIONS,
)
from hirepath_mcp.applications.filters import ApplicationFilterSet
from hirepath_mcp.applications.models import (
    ACTIVE_APPLICATION_UNIQUE_INDEX,
    Application,
    ApplicationStatusChange,
)
from hirepath_mcp.db.dialect_insert import DialectInsert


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

    async def get_application_with_history(self, id: UUID) -> ApplicationWithHistory | None:
        stmt = (
            select(Application)
            .options(selectinload(Application.history))
            .where(Application.id == id, Application.user_id == self._user_id)
        )

        async with self._sessionmaker() as session:
            application = (await session.scalars(stmt)).one_or_none()

            if application:
                if application.user_id != self._user_id:
                    return None

                return ApplicationWithHistory.model_validate(application)

            return None

    async def add_application(self, input: CreateApplicationPayload) -> CreateApplicationResponse:
        new_id = uuid4()
        applied_on = (
            (input.applied_on or date.today())
            if input.status == ApplicationStatus.APPLIED
            else None
        )

        stmt = self._insert(Application).values(
            **input.model_dump(exclude={"applied_on"}),
            id=new_id,
            user_id=self._user_id,
            applied_on=applied_on,
        )

        upsert = stmt.on_conflict_do_update(
            index_elements=list(ACTIVE_APPLICATION_UNIQUE_INDEX.columns),
            index_where=ACTIVE_APPLICATION_UNIQUE_INDEX.dialect_options["postgresql"]["where"],
            set_={
                "status": stmt.excluded.status,
                "applied_on": stmt.excluded.applied_on,
                "updated_at": func.now(),
            },
            where=(Application.status == ApplicationStatus.WISHLIST)
            & (stmt.excluded.status != ApplicationStatus.WISHLIST),
        ).returning(Application)

        async with self._sessionmaker() as session:
            application = (await session.execute(upsert)).scalar_one_or_none()

            if application is None:
                existing = await session.scalar(
                    select(Application).where(
                        Application.user_id == self._user_id,
                        Application.company == input.company,
                        Application.role == input.role,
                        Application.status.not_in(INACTIVE_STATUSES),
                    )
                )
                await session.commit()

                return CreateApplicationResponse(
                    is_created=False,
                    result=ApplicationDetails.model_validate(existing),
                )

            # A returned row was either inserted with input.status or moved to it from WISHLIST.
            session.add(ApplicationStatusChange(application_id=application.id, status=input.status))

            await session.commit()

        return CreateApplicationResponse(
            is_created=application.id == new_id,
            result=ApplicationDetails.model_validate(application),
        )

    async def update_application_status(
        self,
        input: UpdateApplicationStatusPayload,
    ) -> ApplicationDetails:
        # TODO: allow to close wishlist item
        async with self._sessionmaker() as session:
            application = await session.scalar(
                select(Application).where(Application.id == input.id)
            )

            if not application:
                raise ToolError(
                    f"Application with id {input.id} does not exist. Find the application with the "
                    "search_applications tool"
                )

            if application.status == ApplicationStatus.WISHLIST:
                raise ToolError(
                    "Cannot update the status of a wishlist application. Mark it applied with "
                    "the add_application tool"
                )

            available_statuses = STATUS_TRANSITIONS[application.status]

            if not available_statuses:
                raise ToolError(
                    f"Cannot move an application out of final status {application.status}"
                )
            if input.status not in available_statuses:
                available_statuses_message = ", ".join(s.value for s in available_statuses)

                raise ToolError(
                    f"Cannot move application from {application.status} to {input.status}. "
                    f"Allowed statuses: {available_statuses_message}"
                )

            application.status = input.status

            session.add(ApplicationStatusChange(application_id=application.id, status=input.status))

            await session.commit()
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
            try:
                page = await CursorPaginator(session).paginate(
                    stmt, limit=input.limit, cursor=input.cursor
                )
            except ValueError:
                raise ToolError("Failed to decode cursor. Attempt to search without cursor")

        return CursorPage[ApplicationDetails](
            items=[ApplicationDetails.model_validate(item) for item in page.items],
            has_next=page.has_next,
            next_cursor=page.next_cursor,
        )

    async def _get_average_response_time(self) -> float | None:
        """Average days from applying to the first response (interviewing or rejected).

        Applications still waiting for a response are ignored. Returns None if no application
        has had a response yet.
        """
        # First response per application: an application can be interviewed and later rejected,
        # only the earlier of the two counts as the response.
        decisions = (
            select(
                ApplicationStatusChange.application_id,
                func.min(ApplicationStatusChange.created_at).label("decided_at"),
            )
            .where(
                ApplicationStatusChange.status.in_(
                    (ApplicationStatus.INTERVIEWING, ApplicationStatus.REJECTED)
                )
            )
            .group_by(ApplicationStatusChange.application_id)
            .subquery()
        )
        # Only present when the application moved wishlist -> applied.
        applied_changes = (
            select(
                ApplicationStatusChange.application_id,
                ApplicationStatusChange.created_at.label("applied_at"),
            )
            .where(ApplicationStatusChange.status == ApplicationStatus.APPLIED)
            .subquery()
        )

        stmt = (
            select(
                Application.applied_on,
                applied_changes.c.applied_at,
                Application.created_at,
                decisions.c.decided_at,
            )
            .join(decisions, decisions.c.application_id == Application.id)
            .outerjoin(applied_changes, applied_changes.c.application_id == Application.id)
            .where(Application.user_id == self._user_id)
        )

        async with self._sessionmaker() as session:
            rows = (await session.execute(stmt)).all()

        # Day arithmetic is done here rather than in SQL: date functions differ between
        # Postgres and SQLite (used in tests).
        response_days = []
        for applied_on, applied_at, created_at, decided_at in rows:
            # Applications start as WISHLIST and may be moved to APPLIED or skip it entirely, so
            # created_at is the last fallback when neither applied_on nor the APPLIED change exists.
            applied_date = applied_on or (applied_at or created_at).date()
            days = (decided_at.date() - applied_date).days
            # A decision dated before applying means bad data (e.g. applied_on set in the future).
            if days >= 0:
                response_days.append(days)

        return fmean(response_days) if response_days else None

    async def get_pipeline_stats(self) -> PipelineStats:
        async with self._sessionmaker() as session:
            result = await session.execute(
                select(Application.status, func.count(Application.id).label("count"))
                .where(Application.user_id == self._user_id)
                .group_by(Application.status)
            )
            statuses = [ApplicationStats(status=row.status, count=row.count) for row in result]

        return PipelineStats(
            statuses=statuses,
            average_response_days=await self._get_average_response_time(),
        )
