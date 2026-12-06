import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from sqlalchemy import text, select, func
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from hirepath_mcp.config import get_settings
from hirepath_mcp.db import create_engine, create_sessionmaker
from hirepath_mcp.models import Application, ApplicationStatus
from hirepath_mcp.dto import (
    ApplicationStats,
    CreateApplicationPayload,
    ErrorResponse,
    UpdateApplicationStatusPayload,
    MCPResponse,
)

# stderr only: stdout is reserved for the protocol on stdio
logging.basicConfig(stream=sys.stderr, level=logging.INFO)
log = logging.getLogger("hirepath")


@dataclass(frozen=True)
class AppContext:
    """Lifespan state, available in tools as `ctx.request_context.lifespan_context`."""

    engine: AsyncEngine
    sessionmaker: async_sessionmaker[AsyncSession]


@asynccontextmanager
async def lifespan(_server: MCPServer[AppContext]) -> AsyncIterator[AppContext]:
    settings = get_settings()
    engine = create_engine(settings)
    try:
        # Fail fast at startup if the database is unreachable, instead of on the first tool call.
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        log.info(
            "connected to postgres at %s:%s/%s",
            settings.postgres_host,
            settings.postgres_port,
            settings.postgres_db,
        )
        yield AppContext(engine=engine, sessionmaker=create_sessionmaker(engine))
    finally:
        await engine.dispose()
        # log.info("database engine disposed")


mcp = MCPServer(
    "hirepath",
    instructions="Tracks the user's job applications. Use tools to read and update the pipeline.",
    lifespan=lifespan,
)


@mcp.tool()
async def add_application(ctx: Context[AppContext], input: CreateApplicationPayload):
    app = ctx.request_context.lifespan_context

    async with app.sessionmaker() as session:
        application = Application(**input.model_dump(), status=ApplicationStatus.APPLIED)
        session.add(application)

        await session.commit()


@mcp.tool()
async def update_application_status(
    ctx: Context[AppContext],
    input: UpdateApplicationStatusPayload,
) -> None:
    app = ctx.request_context.lifespan_context

    status_positions = list(enumerate(ApplicationStatus))
    update_status_position = next(
        position for position, status in status_positions if status == input.status
    )

    async with app.sessionmaker() as session:
        application = await session.scalar(select(Application).where(Application.id == input.id))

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


@mcp.tool()
async def get_pipeline_stats(ctx: Context[AppContext]) -> MCPResponse[list[ApplicationStats]]:
    app = ctx.request_context.lifespan_context

    async with app.sessionmaker() as session:
        result = await session.scalar(
            select(Application.status, func.count(Application.id).label("count")).group_by(
                Application.status
            )
        )

        return result


def main() -> None:
    settings = get_settings()
    if settings.mcp_transport == "streamable-http":
        log.info("serving on http://%s:%s/mcp", settings.mcp_host, settings.mcp_port)
        mcp.run("streamable-http", host=settings.mcp_host, port=settings.mcp_port)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
