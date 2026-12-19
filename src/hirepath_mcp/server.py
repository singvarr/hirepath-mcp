import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID
import asyncio

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ResourceNotFoundError, ToolError
from mcp.types import ToolAnnotations
from mcp.types import EmbeddedResource, TextResourceContents
from mcp.server.mcpserver.prompts.base import Message, UserMessage
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from hirepath_mcp.app.constants.resource_uri_schemas import RESOURCE_URI_SCHEMAS
from hirepath_mcp.applications.service import ApplicationService
from hirepath_mcp.applications.dto import (
    ApplicationDetails,
    ApplicationWithHistory,
    CreateApplicationPayload,
    CreateApplicationResponse,
    PipelineStats,
    SearchApplicationsInput,
    UpdateApplicationStatusPayload,
)
from hirepath_mcp.config import get_settings
from hirepath_mcp.cv.dto import CVDetails, UploadCVPayload
from hirepath_mcp.cv.service import CVService
from hirepath_mcp.db.bootstrap import create_engine, create_sessionmaker
from hirepath_mcp.db.dialect_insert import get_dialect_insert
from hirepath_mcp.db.models import CursorPage
from hirepath_mcp.file_upload.implementations.local import LocalFileStorage
from hirepath_mcp.prompts.interview_prep import INTERVIEW_PREP_PROMPT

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
    cvs: CVService


# The running server's AppContext. Static resources (no URI params) get no Context in this SDK,
# so they read the lifespan state from here; tools keep using ctx.request_context.
_app_context: AppContext | None = None


def _get_app_context() -> AppContext:
    if _app_context is None:
        raise RuntimeError("The server lifespan has not started")
    return _app_context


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

        app_context = AppContext(
            engine=engine,
            sessionmaker=sessionmaker,
            user_id=settings.user_id,
            applications=ApplicationService(
                sessionmaker=sessionmaker,
                user_id=settings.user_id,
                insert=insert,
            ),
            cvs=CVService(
                sessionmaker=sessionmaker,
                user_id=settings.user_id,
                storage=LocalFileStorage(settings.uploads_path),
            ),
        )

        global _app_context
        _app_context = app_context
        try:
            yield app_context
        finally:
            _app_context = None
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
    ),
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


@mcp.tool(
    title="Upload CV",
    description=(
        "Uploads the user's CV as a Markdown (.md) file, max 5 MB. Every upload is stored as a "
        "new version; the latest version is the current CV"
    ),
    annotations=ToolAnnotations(destructive_hint=False, open_world_hint=False),
)
async def upload_cv(ctx: Context[AppContext], input: UploadCVPayload) -> CVDetails:
    app = ctx.request_context.lifespan_context
    return await app.cvs.upload_cv(input)


@mcp.resource(
    uri=RESOURCE_URI_SCHEMAS["application"],
    # last_modified=lambda application: application.updated_at,
    name="application_details",
    title="Application details",
    mime_type="application/json",
    description=(
        "Returns application details by application id with its history and possible status "
        "transitions"
    ),
)
async def get_application(ctx: Context[AppContext], id: UUID) -> ApplicationWithHistory:
    app = ctx.request_context.lifespan_context
    result = await app.applications.get_application_with_history(id=id)

    if not result:
        raise ResourceNotFoundError(
            f"Application {id} is not found. Ask assistant to find a list of applications"
        )

    return result


@mcp.resource(
    RESOURCE_URI_SCHEMAS["current_cv"],
    name="current_user_cv",
    title="Current CV",
    description="Markdown text of the user's latest CV version",
    mime_type="text/markdown",
)
async def get_current_cv() -> str:
    try:
        cv = await _get_app_context().cvs.get_current_cv()
    except ToolError as e:
        raise ResourceNotFoundError(str(e)) from e

    return cv.content


@mcp.prompt(
    name="interview_prep",
    title=(
        "Asks to prepare to job interview, analyze fit and find missing parts by comparing current "
        "version of CV and application"
    )
)
async def interview_prep(ctx: Context[AppContext], application_id: UUID) -> list[Message]:
    app = ctx.request_context.lifespan_context
    application, cv = await asyncio.gather(
        app.applications.get_application_with_history(id=application_id),
        app.cvs.get_current_cv(),
    )

    if not application:
        pass
    if not cv:
        pass

    return [
        UserMessage(
            content=EmbeddedResource(
                resource=TextResourceContents(
                    uri=RESOURCE_URI_SCHEMAS["current_cv"].format(id=application.id),
                    mime_type="application/json",
                    text=application.model_dump_json(),
                )
            )
        ),
        UserMessage(
            content=EmbeddedResource(
                resource=TextResourceContents(
                    uri=RESOURCE_URI_SCHEMAS["current_cv"],
                    mime_type="text/markdown",
                    content=cv.content,
                ),
            )
        ),
        UserMessage(content=INTERVIEW_PREP_PROMPT),
    ]


def main() -> None:
    settings = get_settings()

    if settings.mcp_transport == "streamable-http":
        log.info("serving on http://%s:%s/mcp", settings.mcp_host, settings.mcp_port)
        mcp.run("streamable-http", host=settings.mcp_host, port=settings.mcp_port)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
