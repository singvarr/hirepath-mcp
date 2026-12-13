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
    ApplicationStatus.WISHLIST,
    ApplicationStatus.APPLIED,
    ApplicationStatus.INTERVIEWING,
    ApplicationStatus.OFFER,
]
"""Statuses that can still move somewhere."""

TERMINAL_STATUSES = [
    ApplicationStatus.ACCEPTED,
    ApplicationStatus.REJECTED,
    ApplicationStatus.WITHDRAWN,
]
"""Statuses with no outgoing transitions."""

NEXT_STEP_TRANSITIONS = [
    (ApplicationStatus.WISHLIST, ApplicationStatus.APPLIED),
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
    applied_on: date | None = None,
) -> CallToolResult:
    """Call the `update_application_status` tool and return the raw result."""
    payload: dict[str, Any] = {"id": str(application_id), "status": status}
    if applied_on is not None:
        payload["applied_on"] = applied_on.isoformat()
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

    result = await _update_application_status(client, application_id, ApplicationStatus.APPLIED)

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

    assert _assert_error(result) == (
        f"Cannot move an application out of final status {current_status}"
    )
    assert (await _refresh(db_session, application)).status == current_status
    assert await _get_status_changes(db_session) == []


@pytest.mark.parametrize(
    ("current_status", "new_status"),
    [
        (ApplicationStatus.WISHLIST, ApplicationStatus.INTERVIEWING),
        (ApplicationStatus.WISHLIST, ApplicationStatus.OFFER),
        (ApplicationStatus.WISHLIST, ApplicationStatus.ACCEPTED),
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


@pytest.mark.parametrize(
    "new_status", [ApplicationStatus.APPLIED, *INACTIVE_STATUSES], ids=lambda s: s.value
)
async def test_leaving_wishlist_sets_applied_on(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    new_status: ApplicationStatus,
) -> None:
    """Any move out of wishlist, even one that skips applied, stamps today's date as applied_on"""
    application = await ApplicationFactory.create_async(
        user_id=user_id, status=ApplicationStatus.WISHLIST, applied_on=None
    )

    result = await _update_application_status(client, application.id, new_status)

    assert _unwrap(result)["applied_on"] == date.today().isoformat()
    assert (await _refresh(db_session, application)).applied_on == date.today()


async def test_applying_stores_given_applied_on(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """Moving to applied with an explicit applied_on stores that date instead of today"""
    applied_on = date(2026, 11, 1)
    application = await ApplicationFactory.create_async(
        user_id=user_id, status=ApplicationStatus.WISHLIST, applied_on=None
    )

    result = await _update_application_status(
        client, application.id, ApplicationStatus.APPLIED, applied_on=applied_on
    )

    assert _unwrap(result)["applied_on"] == applied_on.isoformat()
    assert (await _refresh(db_session, application)).applied_on == applied_on
    await _assert_status_change_recorded(db_session, application, ApplicationStatus.APPLIED)


@pytest.mark.parametrize(
    ("current_status", "new_status"),
    [
        (ApplicationStatus.WISHLIST, ApplicationStatus.REJECTED),
        (ApplicationStatus.WISHLIST, ApplicationStatus.WITHDRAWN),
        (ApplicationStatus.APPLIED, ApplicationStatus.INTERVIEWING),
        (ApplicationStatus.INTERVIEWING, ApplicationStatus.OFFER),
        (ApplicationStatus.OFFER, ApplicationStatus.ACCEPTED),
    ],
    ids=lambda s: s.value,
)
async def test_applied_on_is_rejected_for_other_statuses(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    current_status: ApplicationStatus,
    new_status: ApplicationStatus,
) -> None:
    """applied_on may only be passed with the applied status; otherwise nothing changes"""
    application = await ApplicationFactory.create_async(user_id=user_id, status=current_status)
    original_applied_on = application.applied_on

    result = await _update_application_status(
        client, application.id, new_status, applied_on=date(2026, 11, 1)
    )

    assert result.is_error
    assert isinstance(result.content[0], TextContent)
    assert (
        f"applied_on can only be set with status {ApplicationStatus.APPLIED}, not {new_status}"
        in result.content[0].text
    )
    refreshed = await _refresh(db_session, application)
    assert refreshed.status == current_status
    assert refreshed.applied_on == original_applied_on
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
