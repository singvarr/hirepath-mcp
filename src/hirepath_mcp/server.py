import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from hirepath_mcp.config import get_settings
from hirepath_mcp.db import create_engine, create_sessionmaker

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
        log.info("connected to postgres at %s:%s/%s", settings.postgres_host, settings.postgres_port, settings.postgres_db)
        yield AppContext(engine=engine, sessionmaker=create_sessionmaker(engine))
    finally:
        await engine.dispose()
        log.info("database engine disposed")


mcp = MCPServer(
    "hirepath",
    instructions="Tracks the user's job applications. Use tools to read and update the pipeline.",
    lifespan=lifespan,
)


class PingResult(BaseModel):
    message: str = Field(description="Echoed message")
    server_time: datetime
    database_ok: bool = Field(description="Whether a trivial query against Postgres succeeded")


@mcp.tool()
async def ping(ctx: Context[AppContext], message: str = "pong") -> PingResult:
    """Health check. Echoes the message along with the server's UTC time and database status."""
    log.info("ping called with %r", message)
    app = ctx.request_context.lifespan_context
    try:
        async with app.sessionmaker() as session:
            await session.execute(text("SELECT 1"))
        database_ok = True
    except Exception:
        log.exception("database health check failed")
        database_ok = False
    return PingResult(message=message, server_time=datetime.now(UTC), database_ok=database_ok)

@mcp.tool()
async def add_application(ctx: Context[AppContext], input):
    app = ctx.request_context.lifespan_context

    async with app.sessionmaker() as session:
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
