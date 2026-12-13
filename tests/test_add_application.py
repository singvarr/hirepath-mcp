import uuid
from datetime import date
from typing import Any, cast

import pytest
from mcp import Client
from mcp.types import CallToolResult, TextContent
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hirepath_mcp.applications.constants.application_status import (
    INACTIVE_STATUSES,
    ApplicationStatus,
)
from hirepath_mcp.applications.models import Application, ApplicationStatusChange
from tests.factories import ApplicationFactory

pytestmark = pytest.mark.anyio


PAST_WISHLIST_ACTIVE_STATUSES = [
    ApplicationStatus.APPLIED,
    ApplicationStatus.INTERVIEWING,
    ApplicationStatus.OFFER,
    ApplicationStatus.ACCEPTED,
]
"""Active statuses an application reaches only after leaving wishlist."""


async def _call_add_application(client: Client, **payload: Any) -> CallToolResult:
    """Call the `add_application` tool and return the raw result."""
    return await client.call_tool("add_application", {"input": payload})


async def _add_application(client: Client, **payload: Any) -> dict[str, Any]:
    """Call the `add_application` tool and return its structured result."""
    result = await _call_add_application(client, **payload)

    assert not result.is_error
    assert result.structured_content is not None
    return cast(dict[str, Any], result.structured_content)


async def _get_user_applications(db_session: AsyncSession, user_id: uuid.UUID) -> list[Application]:
    result = await db_session.scalars(
        select(Application)
        .where(Application.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    return list(result)


async def _get_status_changes(
    db_session: AsyncSession,
) -> list[tuple[uuid.UUID, ApplicationStatus]]:
    """All status history rows as (application_id, status), re-read after the tool commits."""
    result = await db_session.scalars(
        select(ApplicationStatusChange).execution_options(populate_existing=True)
    )
    return [(change.application_id, change.status) for change in result]


async def test_create_new_application_in_new_company(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """A user can create a new application to a new company"""
    response = await _add_application(
        client,
        company="acme",
        role="backend engineer",
        url="https://acme.example/jobs/1",
    )

    assert response["is_created"] is True
    created = response["result"]
    assert created["user_id"] == str(user_id)
    assert created["company"] == "acme"
    assert created["role"] == "backend engineer"
    assert created["url"] == "https://acme.example/jobs/1"
    assert created["status"] == ApplicationStatus.WISHLIST

    applications = await _get_user_applications(db_session, user_id)

    assert len(applications) == 1
    assert str(applications[0].id) == created["id"]


async def test_create_application_logs_wishlist_status(
    client: Client,
    db_session: AsyncSession,
) -> None:
    """Creating an application records the initial wishlist status in its history"""
    response = await _add_application(client, company="acme", role="backend engineer")

    history = list(
        await db_session.scalars(
            select(ApplicationStatusChange).where(
                ApplicationStatusChange.application_id == uuid.UUID(response["result"]["id"])
            )
        )
    )

    assert len(history) == 1
    assert history[0].status == ApplicationStatus.WISHLIST


@pytest.mark.parametrize("inactive_status", INACTIVE_STATUSES)
async def test_user_can_apply_if_there_is_inactive_application(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    inactive_status: ApplicationStatus,
) -> None:
    """
    A user can apply to a company if they submitted an application but it was withdrawn or rejected
    earlier
    """
    previous_application = await ApplicationFactory.create_async(
        user_id=user_id,
        company="acme",
        role="backend engineer",
        status=inactive_status,
    )

    response = await _add_application(client, company="acme", role="backend engineer")

    assert response["is_created"] is True
    assert response["result"]["id"] != str(previous_application.id)
    assert response["result"]["status"] == ApplicationStatus.WISHLIST

    applications = await _get_user_applications(db_session, user_id)

    assert len(applications) == 2
    assert sorted(a.status for a in applications) == sorted(
        [inactive_status, ApplicationStatus.WISHLIST],
    )


@pytest.mark.parametrize(
    "existing_status",
    [
        ApplicationStatus.WISHLIST,
        ApplicationStatus.APPLIED,
        ApplicationStatus.INTERVIEWING,
        ApplicationStatus.OFFER,
        ApplicationStatus.ACCEPTED,
    ],
)
async def test_user_can_create_one_active_application_per_company(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    existing_status: ApplicationStatus,
) -> None:
    """
    A user receives information about previously submitted application at the same role if they
    apply at the second time and their application isn't withdrawn or rejected (an accepted
    application also counts as active)
    """
    existing = await ApplicationFactory.create_async(
        user_id=user_id,
        company="acme",
        role="backend engineer",
        status=existing_status,
    )

    response = await _add_application(client, company="acme", role="backend engineer")

    assert response["is_created"] is False
    assert response["result"]["id"] == str(existing.id)
    assert response["result"]["status"] == existing_status

    applications = await _get_user_applications(db_session, user_id)

    assert len(applications) == 1
    assert applications[0].id == existing.id


async def test_user_can_apply_to_same_company_on_different_roles(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """
    A user can submit multiple applications to the same company on different roles
    """
    existing = await ApplicationFactory.create_async(
        user_id=user_id,
        company="acme",
        role="backend engineer",
        status=ApplicationStatus.APPLIED,
    )

    response = await _add_application(client, company="acme", role="frontend engineer")

    assert response["is_created"] is True
    assert response["result"]["id"] != str(existing.id)
    assert response["result"]["role"] == "frontend engineer"

    applications = await _get_user_applications(db_session, user_id)

    assert len(applications) == 2
    assert sorted(a.role for a in applications) == ["backend engineer", "frontend engineer"]


async def test_company_name_normalized(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """A company name is normalized when a user submits an application"""
    response = await _add_application(client, company="  ACME Corp  ", role="backend engineer")

    assert response["is_created"] is True
    assert response["result"]["company"] == "acme corp"

    applications = await _get_user_applications(db_session, user_id)

    assert applications[0].company == "acme corp"


async def test_create_applied_application(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """A user can add an application that was already submitted, with the date it was submitted"""
    applied_on = date(2026, 11, 1)

    response = await _add_application(
        client,
        company="acme",
        role="backend engineer",
        status=ApplicationStatus.APPLIED,
        applied_on=applied_on.isoformat(),
    )

    assert response["is_created"] is True
    created = response["result"]
    assert created["status"] == ApplicationStatus.APPLIED
    assert created["applied_on"] == applied_on.isoformat()

    applications = await _get_user_applications(db_session, user_id)

    assert len(applications) == 1
    assert applications[0].status == ApplicationStatus.APPLIED
    assert applications[0].applied_on == applied_on
    assert await _get_status_changes(db_session) == [
        (applications[0].id, ApplicationStatus.APPLIED)
    ]


async def test_create_applied_application_defaults_applied_on_to_today(
    client: Client,
) -> None:
    """An applied application added without applied_on is dated today"""
    response = await _add_application(
        client, company="acme", role="backend engineer", status=ApplicationStatus.APPLIED
    )

    assert response["result"]["applied_on"] == date.today().isoformat()


async def test_wishlist_application_has_no_applied_on(client: Client) -> None:
    """A wishlist application isn't dated until it leaves wishlist"""
    response = await _add_application(client, company="acme", role="backend engineer")

    assert response["result"]["status"] == ApplicationStatus.WISHLIST
    assert response["result"]["applied_on"] is None


@pytest.mark.parametrize("applied_on", [None, date(2026, 11, 1)], ids=["today", "given-date"])
async def test_applying_moves_wishlist_application_to_applied(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    applied_on: date | None,
) -> None:
    """
    Applying to a role that is on the wishlist moves that wishlist application to applied instead
    of creating a second one
    """
    wishlist = await ApplicationFactory.create_async(
        user_id=user_id,
        company="acme",
        role="backend engineer",
        status=ApplicationStatus.WISHLIST,
        applied_on=None,
    )
    payload: dict[str, Any] = {"status": ApplicationStatus.APPLIED}
    if applied_on is not None:
        payload["applied_on"] = applied_on.isoformat()

    response = await _add_application(client, company="acme", role="backend engineer", **payload)

    expected_applied_on = applied_on or date.today()
    assert response["is_created"] is False
    assert response["result"]["id"] == str(wishlist.id)
    assert response["result"]["status"] == ApplicationStatus.APPLIED
    assert response["result"]["applied_on"] == expected_applied_on.isoformat()

    applications = await _get_user_applications(db_session, user_id)

    assert len(applications) == 1
    assert applications[0].id == wishlist.id
    assert applications[0].status == ApplicationStatus.APPLIED
    assert applications[0].applied_on == expected_applied_on
    assert await _get_status_changes(db_session) == [(wishlist.id, ApplicationStatus.APPLIED)]


@pytest.mark.parametrize("existing_status", PAST_WISHLIST_ACTIVE_STATUSES)
async def test_applying_again_returns_existing_application_unchanged(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    existing_status: ApplicationStatus,
) -> None:
    """
    Applying to a role whose application is already past wishlist returns that application as it
    is: neither its status nor its applied_on change
    """
    existing = await ApplicationFactory.create_async(
        user_id=user_id,
        company="acme",
        role="backend engineer",
        status=existing_status,
        applied_on=date(2026, 10, 1),
    )

    response = await _add_application(
        client,
        company="acme",
        role="backend engineer",
        status=ApplicationStatus.APPLIED,
        applied_on="2026-11-01",
    )

    assert response["is_created"] is False
    assert response["result"]["id"] == str(existing.id)
    assert response["result"]["status"] == existing_status
    assert response["result"]["applied_on"] == "2026-10-01"

    applications = await _get_user_applications(db_session, user_id)

    assert len(applications) == 1
    assert applications[0].status == existing_status
    assert applications[0].applied_on == date(2026, 10, 1)
    assert await _get_status_changes(db_session) == []


async def test_adding_to_wishlist_again_records_no_status_change(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """Adding a role that is already on the wishlist leaves its history untouched"""
    await ApplicationFactory.create_async(
        user_id=user_id,
        company="acme",
        role="backend engineer",
        status=ApplicationStatus.WISHLIST,
        applied_on=None,
    )

    response = await _add_application(client, company="acme", role="backend engineer")

    assert response["is_created"] is False
    assert await _get_status_changes(db_session) == []


@pytest.mark.parametrize("inactive_status", INACTIVE_STATUSES)
async def test_applying_after_inactive_application_creates_new_one(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    inactive_status: ApplicationStatus,
) -> None:
    """A rejected or withdrawn application doesn't block applying to the same role again"""
    previous = await ApplicationFactory.create_async(
        user_id=user_id,
        company="acme",
        role="backend engineer",
        status=inactive_status,
    )

    response = await _add_application(
        client, company="acme", role="backend engineer", status=ApplicationStatus.APPLIED
    )

    assert response["is_created"] is True
    assert response["result"]["id"] != str(previous.id)
    assert response["result"]["status"] == ApplicationStatus.APPLIED

    applications = await _get_user_applications(db_session, user_id)

    assert sorted(a.status for a in applications) == sorted(
        [inactive_status, ApplicationStatus.APPLIED]
    )


async def test_applied_on_is_rejected_for_wishlist(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """applied_on may only be passed with the applied status; nothing is created otherwise"""
    result = await _call_add_application(
        client,
        company="acme",
        role="backend engineer",
        status=ApplicationStatus.WISHLIST,
        applied_on="2026-11-01",
    )

    assert result.is_error
    assert isinstance(result.content[0], TextContent)
    assert (
        f"applied_on can only be set with status {ApplicationStatus.APPLIED}, "
        f"not {ApplicationStatus.WISHLIST}"
    ) in result.content[0].text
    assert await _get_user_applications(db_session, user_id) == []


@pytest.mark.parametrize(
    "status",
    [
        s
        for s in ApplicationStatus
        if s not in (ApplicationStatus.WISHLIST, ApplicationStatus.APPLIED)
    ],
    ids=lambda s: s.value,
)
async def test_application_can_only_be_added_as_wishlist_or_applied(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
    status: ApplicationStatus,
) -> None:
    """An application starts in wishlist or applied; later statuses go through status updates"""
    result = await _call_add_application(
        client, company="acme", role="backend engineer", status=status
    )

    assert result.is_error
    assert await _get_user_applications(db_session, user_id) == []
