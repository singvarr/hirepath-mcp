import uuid

import pytest
from mcp import Client
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.anyio


async def test_user_can_get_application_by_id(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """A user retrieves their own application by its ID"""
    ...


async def test_cannot_get_not_found_application(
    client: Client,
    db_session: AsyncSession,
) -> None:
    """Retrieving an application that doesn't exist returns an error"""
    ...


async def test_cannot_get_application_of_another_user(
    client: Client,
    db_session: AsyncSession,
) -> None:
    """A user cannot retrieve an application that belongs to another user"""
    ...


async def test_cannot_get_application_with_invalid_id(
    client: Client,
    db_session: AsyncSession,
) -> None:
    """Retrieving an application with an ID that isn't a valid UUID returns an error"""
    ...
