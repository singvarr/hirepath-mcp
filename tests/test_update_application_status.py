import uuid
from datetime import date
from typing import Any, cast

import pytest
from mcp import Client
from mcp.types import CallToolResult, TextContent
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from hirepath_mcp.applications.constants.application_status import (
    INACTIVE_STATUSES,
    STATUS_TRANSITIONS,
    ApplicationStatus,
)
from hirepath_mcp.applications.models import Application, ApplicationStatusChange
from tests.factories import ApplicationFactory

pytestmark = pytest.mark.anyio

ACTIVE_STATUSES = [
    ApplicationStatus.APPLIED,
    ApplicationStatus.INTERVIEWING,
    ApplicationStatus.OFFER,
]
"""Statuses that can still move somewhere through a status update."""

TERMINAL_STATUSES = [
    ApplicationStatus.ACCEPTED,
    ApplicationStatus.REJECTED,
    ApplicationStatus.WITHDRAWN,
]
"""Statuses with no outgoing transitions."""

TARGET_STATUSES = [
    ApplicationStatus.INTERVIEWING,
    ApplicationStatus.OFFER,
    *TERMINAL_STATUSES,
]
"""Statuses the tool accepts as the new status."""

NEXT_STEP_TRANSITIONS = [
    (ApplicationStatus.APPLIED, ApplicationStatus.INTERVIEWING),
    (ApplicationStatus.INTERVIEWING, ApplicationStatus.OFFER),
    (ApplicationStatus.OFFER, ApplicationStatus.ACCEPTED),
]
"""(current, next) pairs that move an application one step forward in the pipeline."""

TOOL_ERROR_PREFIX = "Error executing tool update_application_status: "
"""The SDK puts this in front of a raised `ToolError`'s message."""


async def _update_application_status(
    client: Client,
    application_id: uuid.UUID | str,
    status: ApplicationStatus,
) -> CallToolResult:
    """Call the `update_application_status` tool and return the raw result."""
    payload: dict[str, Any] = {"id": str(application_id), "status": status}
    return await client.call_tool("update_application_status", {"input": payload})


def _unwrap(result: CallToolResult) -> dict[str, Any]:
    """Return the tool's structured payload."""
    assert not result.is_error
    assert result.structured_content is not None
    return cast(dict[str, Any], result.structured_content)


def _assert_error(result: CallToolResult) -> str:
    """Assert the tool raised a `ToolError` and return its message without the SDK's prefix."""
    assert result.is_error
    assert result.structured_content is None
    assert len(result.content) == 1
    assert isinstance(result.content[0], TextContent)
    text = result.content[0].text
    assert text.startswith(TOOL_ERROR_PREFIX)
    return text.removeprefix(TOOL_ERROR_PREFIX)


async def _refresh(db_session: AsyncSession, application: Application) -> Application:
    """Re-read the row: the tool commits through its own session."""
    await db_session.refresh(application)
    return application


async def _get_status_changes(db_session: AsyncSession) -> list[ApplicationStatusChange]:
    """All status history rows, re-read since the tool commits through its own session."""
    result = await db_session.scalars(
        select(ApplicationStatusChange).execution_options(populate_existing=True)
    )
    return list(result)


async def _assert_status_change_recorded(
    db_session: AsyncSession, application: Application, status: ApplicationStatus
) -> None:
    status_changes = await _get_status_changes(db_session)

    assert [(s.application_id, s.status) for s in status_changes] == [(application.id, status)]


async def test_cannot_update_status_of_not_found_application(
    client: Client,
    db_session: AsyncSession,
) -> None:
    """Updating the status of an application that doesn't exist returns an error"""
    application_id = uuid.uuid4()

    result = await _update_application_status(
        client, application_id, ApplicationStatus.INTERVIEWING
    )

    assert _assert_error(result) == (
        f"Application with id {application_id} does not exist. Find the application with the "
        "search_applications tool"
    )
    assert await _get_status_changes(db_session) == []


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
    await _assert_status_change_recorded(db_session, application, new_status)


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
    await _assert_status_change_recorded(db_session, application, new_status)


@pytest.mark.parametrize("new_status", TARGET_STATUSES)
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

    assert _assert_error(result) == (
        f"Cannot move an application out of final status {current_status}"
    )
    assert (await _refresh(db_session, application)).status == current_status
    assert await _get_status_changes(db_session) == []


@pytest.mark.parametrize(
    ("current_status", "new_status"),
    [
        (ApplicationStatus.APPLIED, ApplicationStatus.OFFER),
        (ApplicationStatus.APPLIED, ApplicationStatus.ACCEPTED),
        (ApplicationStatus.INTERVIEWING, ApplicationStatus.ACCEPTED),
    ],
)
async def test_application_cannot_skip_intermediate_steps(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    current_status: ApplicationStatus,
    new_status: ApplicationStatus,
) -> None:
    """An active application can't jump over a step and is told where it can go instead"""
    application = await ApplicationFactory.create_async(user_id=user_id, status=current_status)

    result = await _update_application_status(client, application.id, new_status)

    allowed_statuses = STATUS_TRANSITIONS[current_status]
    assert allowed_statuses is not None
    assert _assert_error(result) == (
        f"Cannot move application from {current_status} to {new_status}. "
        f"Allowed statuses: {', '.join(allowed_statuses)}"
    )
    assert (await _refresh(db_session, application)).status == current_status
    assert await _get_status_changes(db_session) == []


@pytest.mark.parametrize("new_status", TARGET_STATUSES, ids=lambda s: s.value)
async def test_wishlist_application_cannot_be_updated(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    new_status: ApplicationStatus,
) -> None:
    """A wishlist application leaves the wishlist through add_application, not a status update"""
    application = await ApplicationFactory.create_async(
        user_id=user_id, status=ApplicationStatus.WISHLIST, applied_on=None
    )

    result = await _update_application_status(client, application.id, new_status)

    assert _assert_error(result) == (
        "Cannot update the status of a wishlist application. Mark it applied with "
        "the add_application tool"
    )
    refreshed = await _refresh(db_session, application)
    assert refreshed.status == ApplicationStatus.WISHLIST
    assert refreshed.applied_on is None
    assert await _get_status_changes(db_session) == []


@pytest.mark.parametrize(
    "new_status", [ApplicationStatus.WISHLIST, ApplicationStatus.APPLIED], ids=lambda s: s.value
)
async def test_cannot_update_to_wishlist_or_applied(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    new_status: ApplicationStatus,
) -> None:
    """Wishlist and applied aren't accepted as the new status"""
    application = await ApplicationFactory.create_async(
        user_id=user_id, status=ApplicationStatus.APPLIED
    )

    result = await _update_application_status(client, application.id, new_status)

    assert result.is_error
    assert isinstance(result.content[0], TextContent)
    assert "input.status" in result.content[0].text
    assert (await _refresh(db_session, application)).status == ApplicationStatus.APPLIED
    assert await _get_status_changes(db_session) == []


async def test_applied_on_is_not_accepted(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """applied_on is set when an application is added, not when its status is updated"""
    applied_on = date(2026, 11, 1)
    application = await ApplicationFactory.create_async(
        user_id=user_id, status=ApplicationStatus.APPLIED, applied_on=applied_on
    )

    result = await client.call_tool(
        "update_application_status",
        {
            "input": {
                "id": str(application.id),
                "status": ApplicationStatus.INTERVIEWING,
                "applied_on": "2026-12-01",
            }
        },
    )

    assert result.is_error
    assert isinstance(result.content[0], TextContent)
    assert "input.applied_on" in result.content[0].text
    refreshed = await _refresh(db_session, application)
    assert refreshed.status == ApplicationStatus.APPLIED
    assert refreshed.applied_on == applied_on
    assert await _get_status_changes(db_session) == []


@pytest.mark.parametrize(
    "new_status", [ApplicationStatus.INTERVIEWING, *INACTIVE_STATUSES], ids=lambda s: s.value
)
async def test_later_transitions_keep_applied_on(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    new_status: ApplicationStatus,
) -> None:
    """Transitions after applying keep the original applied_on date"""
    applied_on = date(2026, 11, 1)
    application = await ApplicationFactory.create_async(
        user_id=user_id, status=ApplicationStatus.APPLIED, applied_on=applied_on
    )

    result = await _update_application_status(client, application.id, new_status)

    assert _unwrap(result)["applied_on"] == applied_on.isoformat()
    assert (await _refresh(db_session, application)).applied_on == applied_on


@pytest.mark.parametrize(
    "status",
    [s for s in ApplicationStatus if s != ApplicationStatus.WISHLIST],
    ids=lambda s: s.value,
)
@pytest.mark.usefixtures("db_session")
async def test_non_wishlist_status_requires_applied_on(
    user_id: uuid.UUID,
    status: ApplicationStatus,
) -> None:
    """The database rejects any application past wishlist without an applied_on date"""
    with pytest.raises(IntegrityError, match="ck_applications_applied_on_required_unless_wishlist"):
        await ApplicationFactory.create_async(user_id=user_id, status=status, applied_on=None)


async def test_wishlist_allows_missing_applied_on(
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """Only a wishlist application may leave applied_on empty"""
    application = await ApplicationFactory.create_async(
        user_id=user_id, status=ApplicationStatus.WISHLIST, applied_on=None
    )

    assert (await _refresh(db_session, application)).applied_on is None
