import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from mcp import Client
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import StaticPool

from hirepath_mcp import server
from hirepath_mcp.config import Settings
from hirepath_mcp.db.base import Base
from tests.factories import ApplicationFactory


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

    # SQLite ignores foreign keys (and so ON DELETE CASCADE) unless enabled per connection.
    @event.listens_for(engine.sync_engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine  # the server lifespan disposes it


@pytest.fixture
async def db_session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """A session on the test engine; `ApplicationFactory.create_async()` persists through it."""
    async with AsyncSession(engine, expire_on_commit=False) as session:
        ApplicationFactory.__async_session__ = session
        yield session

    ApplicationFactory.__async_session__ = None


@pytest.fixture
def user_id() -> uuid.UUID:
    """The user the server acts for (stands in for USER_ID from .env)."""
    return uuid.uuid4()


@pytest.fixture
async def client(
    engine: AsyncEngine,
    user_id: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> AsyncIterator[Client]:
    """An in-process MCP client whose server lifespan uses the in-memory SQLite engine."""
    monkeypatch.setattr(
        server,
        "get_settings",
        lambda: Settings(
            postgres_user="test",
            postgres_password="test",  # pyright: ignore[reportArgumentType]
            postgres_db="test",
            user_id=user_id,
            uploads_path=tmp_path,
        ),
    )
    monkeypatch.setattr(server, "create_engine", lambda _settings: engine)

    async with Client(server.mcp, raise_exceptions=True) as client:
        yield client
