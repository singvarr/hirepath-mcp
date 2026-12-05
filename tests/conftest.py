from collections.abc import AsyncIterator

import pytest
from mcp import Client
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import StaticPool

from hirepath_mcp import server
from hirepath_mcp.config import Settings
from hirepath_mcp.models import Base


@pytest.fixture
def anyio_backend() -> str:
    # Async tests run through the anyio pytest plugin (anyio is already an MCP dependency).
    return "asyncio"


@pytest.fixture
async def engine() -> AsyncEngine:
    # StaticPool keeps one connection, so every session sees the same in-memory database.
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine  # the server lifespan disposes it


@pytest.fixture
async def client(engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Client]:
    """An in-process MCP client whose server lifespan uses the in-memory SQLite engine."""
    monkeypatch.setattr(
        server,
        "get_settings",
        lambda: Settings(postgres_user="test", postgres_password="test", postgres_db="test"),
    )
    monkeypatch.setattr(server, "create_engine", lambda _settings: engine)

    async with Client(server.mcp, raise_exceptions=True) as client:
        yield client
