import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.types import ToolAnnotations
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from hirepath_mcp.app.constants.resource_uri_schemas import RESOURCE_URI_SCHEMAS
from hirepath_mcp.applications.service import ApplicationService
from hirepath_mcp.applications.dto import (
    ApplicationDetails,
    CreateApplicationPayload,
    CreateApplicationResponse,
    PipelineStats,
    SearchApplicationsInput,
    UpdateApplicationStatusPayload,
)
from hirepath_mcp.config import get_settings
from hirepath_mcp.db.bootstrap import create_engine, create_sessionmaker
from hirepath_mcp.db.dialect_insert import get_dialect_insert
from hirepath_mcp.db.models import CursorPage

# stderr only: stdout is reserved for the protocol on stdio
logging.basicConfig(stream=sys.stderr, level=logging.INFO)
log = logging.getLogger("hirepath")


@dataclass(frozen=True)
class AppContext:
    """Lifespan state, available in tools as `ctx.request_context.lifespan_context`."""

    engine: AsyncEngine
    sessionmaker: async_sessionmaker[AsyncSession]
    user_id: UUID
    applications: ApplicationService


@asynccontextmanager
async def lifespan(_: MCPServer[AppContext]) -> AsyncIterator[AppContext]:
    settings = get_settings()
    engine = create_engine(settings)
    try:
        # Fail fast at startup if the database is unreachable, instead of on the first tool call.
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

        log.info(
            "connected to DB at %s:%s/%s",
            settings.postgres_host,
            settings.postgres_port,
            settings.postgres_db,
        )

        sessionmaker = create_sessionmaker(engine)
        insert = get_dialect_insert(engine)

        yield AppContext(
            engine=engine,
            sessionmaker=sessionmaker,
            user_id=settings.user_id,
            applications=ApplicationService(
                sessionmaker=sessionmaker,
                user_id=settings.user_id,
                insert=insert,
            ),
        )
    finally:
        await engine.dispose()
        log.info("database engine disposed")


mcp = MCPServer(
    "hirepath",
    instructions="Tracks the user's job applications. Use tools to read and update the pipeline.",
    lifespan=lifespan,
)


@mcp.tool(
    annotations=ToolAnnotations(
        idempotent_hint=True,
        destructive_hint=False,
        open_world_hint=False,
    ),
    description=(
        "Creates a new application as applied one or in wishlist. Returns existing one if the "
        "application was submitted earlier."
    )
)
async def add_application(
    ctx: Context[AppContext],
    input: CreateApplicationPayload,
) -> CreateApplicationResponse:
    app = ctx.request_context.lifespan_context
    return await app.applications.add_application(input)


@mcp.tool(
    title="Searches user applications",
    annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False),
    description="Returns paginated list of user applications. Has filtering capabilities",
)
async def search_applications(
    ctx: Context[AppContext],
    input: SearchApplicationsInput,
) -> CursorPage[ApplicationDetails]:
    app = ctx.request_context.lifespan_context
    return await app.applications.search_applications(input)


@mcp.tool(
    title="Updates status of user application",
    description=(
        "Transits an applied application to specified status by application id. Wishlist "
        "applications are marked applied with add_application"
    ),
    annotations=ToolAnnotations(open_world_hint=False),
)
async def update_application_status(
    ctx: Context[AppContext],
    input: UpdateApplicationStatusPayload,
) -> ApplicationDetails:
    app = ctx.request_context.lifespan_context
    return await app.applications.update_application_status(input)


@mcp.tool(
    title="Returns statistics on applications",
    description="Returns application breakdown by status and average numbers of days to response",
    annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False),
)
async def get_pipeline_stats(ctx: Context[AppContext]) -> PipelineStats:
    app = ctx.request_context.lifespan_context
    return await app.applications.get_pipeline_stats()


@mcp.resource(RESOURCE_URI_SCHEMAS["application"], name="get application by id")
async def get_application(id: UUID):
    pass


@mcp.resource(
    RESOURCE_URI_SCHEMAS["current_cv"], name="get current CV", mime_type="application/pdf"
)
async def get_current_cv():
    pass


def main() -> None:
    settings = get_settings()

    if settings.mcp_transport == "streamable-http":
        log.info("serving on http://%s:%s/mcp", settings.mcp_host, settings.mcp_port)
        mcp.run("streamable-http", host=settings.mcp_host, port=settings.mcp_port)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
