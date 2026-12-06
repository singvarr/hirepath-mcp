import uuid
from typing import Any

import pytest
from mcp import Client
from mcp.types import CallToolResult
from sqlalchemy.ext.asyncio import AsyncSession

from hirepath_mcp.applications.constants.application_status import (
    INACTIVE_STATUSES,
    ApplicationStatus,
)
from hirepath_mcp.applications.models import Application
from tests.factories import ApplicationFactory

pytestmark = pytest.mark.anyio

ACTIVE_STATUSES = [
    ApplicationStatus.WISHLIST,
    ApplicationStatus.APPLIED,
    ApplicationStatus.INTERVIEWING,
]
"""Statuses that can still move somewhere."""

TERMINAL_STATUSES = [
    ApplicationStatus.OFFER,
    ApplicationStatus.REJECTED,
    ApplicationStatus.WITHDRAWN,
]
"""Statuses with no outgoing transitions."""

NEXT_STEP_TRANSITIONS = [
    (ApplicationStatus.WISHLIST, ApplicationStatus.APPLIED),
    (ApplicationStatus.APPLIED, ApplicationStatus.INTERVIEWING),
    (ApplicationStatus.INTERVIEWING, ApplicationStatus.OFFER),
]
"""(current, next) pairs that move an application one step forward in the pipeline."""


async def _update_application_status(
    client: Client, application_id: uuid.UUID | str, status: ApplicationStatus
) -> CallToolResult:
    """Call the `update_application_status` tool and return the raw result."""
    return await client.call_tool(
        "update_application_status",
        {"input": {"id": str(application_id), "status": status}},
    )


def _unwrap(result: CallToolResult) -> dict[str, Any]:
    """Return the tool's payload; union return types come wrapped in a `result` key."""
    assert not result.is_error
    assert result.structured_content is not None
    return result.structured_content["result"]


def _assert_error(result: CallToolResult) -> dict[str, Any]:
    """Assert the tool answered with an `ErrorResponse` and return it."""
    error = _unwrap(result)
    assert error["is_error"] is True
    return error


async def _refresh(db_session: AsyncSession, application: Application) -> Application:
    """Re-read the row: the tool commits through its own session."""
    await db_session.refresh(application)
    return application


async def test_cannot_update_status_of_not_found_application(
    client: Client,
) -> None:
    """Updating the status of an application that doesn't exist returns an error"""
    result = await _update_application_status(client, uuid.uuid4(), ApplicationStatus.APPLIED)

    error = _assert_error(result)

    assert error["reason"] == "Application not found"


@pytest.mark.parametrize(
    ("current_status", "new_status"),
    NEXT_STEP_TRANSITIONS,
    ids=[f"{current}->{new}" for current, new in NEXT_STEP_TRANSITIONS],
)
async def test_application_can_be_transitioned_to_the_next_step(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    current_status: ApplicationStatus,
    new_status: ApplicationStatus,
) -> None:
    """An active application moves one step forward in the pipeline"""
    application = await ApplicationFactory.create_async(user_id=user_id, status=current_status)

    result = await _update_application_status(client, application.id, new_status)

    updated = _unwrap(result)
    assert updated["id"] == str(application.id)
    assert updated["status"] == new_status
    assert (await _refresh(db_session, application)).status == new_status


@pytest.mark.parametrize("new_status", INACTIVE_STATUSES)
@pytest.mark.parametrize("current_status", ACTIVE_STATUSES)
async def test_application_can_be_transitioned_to_terminal_status(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    current_status: ApplicationStatus,
    new_status: ApplicationStatus,
) -> None:
    """An active application can be closed out (rejected or withdrawn) at any step"""
    application = await ApplicationFactory.create_async(user_id=user_id, status=current_status)

    result = await _update_application_status(client, application.id, new_status)

    updated = _unwrap(result)
    assert updated["id"] == str(application.id)
    assert updated["status"] == new_status
    assert (await _refresh(db_session, application)).status == new_status


@pytest.mark.parametrize("new_status", list(ApplicationStatus))
@pytest.mark.parametrize("current_status", TERMINAL_STATUSES)
async def test_application_cannot_be_transitioned_from_terminal_status(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    current_status: ApplicationStatus,
    new_status: ApplicationStatus,
) -> None:
    """An application in a terminal status can't move to any other status"""
    application = await ApplicationFactory.create_async(user_id=user_id, status=current_status)

    result = await _update_application_status(client, application.id, new_status)

    error = _assert_error(result)
    assert error["reason"] == f"Cannot transfer application from {current_status} to {new_status}"
    assert (await _refresh(db_session, application)).status == current_status


@pytest.mark.parametrize(
    ("current_status", "new_status"),
    [
        (ApplicationStatus.WISHLIST, ApplicationStatus.INTERVIEWING),
        (ApplicationStatus.WISHLIST, ApplicationStatus.OFFER),
        (ApplicationStatus.APPLIED, ApplicationStatus.OFFER),
    ],
)
async def test_application_cannot_skip_intermediate_steps(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    current_status: ApplicationStatus,
    new_status: ApplicationStatus,
) -> None:
    """An active application can't jump over a step in the pipeline"""
    application = await ApplicationFactory.create_async(user_id=user_id, status=current_status)

    result = await _update_application_status(client, application.id, new_status)

    error = _assert_error(result)
    assert error["reason"] == f"Cannot transfer application from {current_status} to {new_status}"
    assert (await _refresh(db_session, application)).status == current_status
