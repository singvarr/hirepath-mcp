import uuid
from typing import Any, cast

import pytest
from mcp import Client
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hirepath_mcp.applications.constants.application_status import (
    INACTIVE_STATUSES,
    ApplicationStatus,
)
from hirepath_mcp.applications.models import Application, ApplicationStatusChange
from tests.factories import ApplicationFactory

pytestmark = pytest.mark.anyio


async def _add_application(client: Client, **payload: Any) -> dict[str, Any]:
    """Call the `add_application` tool and return its structured result."""
    result = await client.call_tool("add_application", {"input": payload})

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


async def test_create_new_application_in_new_company(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """A user can create a new application to a new company"""
    response = await _add_application(
        client,
        company="acme",
        role="Backend Engineer",
        url="https://acme.example/jobs/1",
    )

    assert response["is_created"] is True
    created = response["result"]
    assert created["user_id"] == str(user_id)
    assert created["company"] == "acme"
    assert created["role"] == "Backend Engineer"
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
    response = await _add_application(client, company="acme", role="Backend Engineer")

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
        role="Backend Engineer",
        status=inactive_status,
    )

    response = await _add_application(client, company="acme", role="Backend Engineer")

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
        role="Backend Engineer",
        status=existing_status,
    )

    response = await _add_application(client, company="acme", role="Backend Engineer")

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
        role="Backend Engineer",
        status=ApplicationStatus.APPLIED,
    )

    response = await _add_application(client, company="acme", role="Frontend Engineer")

    assert response["is_created"] is True
    assert response["result"]["id"] != str(existing.id)
    assert response["result"]["role"] == "Frontend Engineer"

    applications = await _get_user_applications(db_session, user_id)

    assert len(applications) == 2
    assert sorted(a.role for a in applications) == ["Backend Engineer", "Frontend Engineer"]


async def test_company_name_normalized(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """A company name is normalized when a user submits an application"""
    response = await _add_application(client, company="  ACME Corp  ", role="Backend Engineer")

    assert response["is_created"] is True
    assert response["result"]["company"] == "acme corp"

    applications = await _get_user_applications(db_session, user_id)

    assert applications[0].company == "acme corp"
