import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast

import pytest
from mcp import Client
from sqlalchemy.ext.asyncio import AsyncSession

from hirepath_mcp.applications.constants.application_status import ApplicationStatus
from hirepath_mcp.applications.models import Application
from tests.factories import ApplicationFactory

pytestmark = pytest.mark.anyio


async def _search(client: Client, **payload: Any) -> dict[str, Any]:
    """Call the `search_applications` tool and return its structured result."""
    result = await client.call_tool("search_applications", {"input": payload})

    assert not result.is_error
    assert result.structured_content is not None
    return cast(dict[str, Any], result.structured_content)


def _ids(page: dict[str, Any]) -> set[str]:
    return {item["id"] for item in page["items"]}


def _expected_ids(*applications: Application) -> set[str]:
    return {str(application.id) for application in applications}


async def test_search_without_filters_returns_only_own_applications(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """With no filters, a user sees all of their applications and none of other users'"""
    own = await ApplicationFactory.create_batch_async(3, user_id=user_id)
    await ApplicationFactory.create_async(user_id=uuid.uuid4())

    page = await _search(client)

    assert _ids(page) == _expected_ids(*own)
    assert page["has_next"] is False


async def test_filter_by_company(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """The company filter matches the normalized (lowercased, stripped) company name"""
    acme = await ApplicationFactory.create_async(user_id=user_id, company="acme")
    await ApplicationFactory.create_async(user_id=user_id, company="globex")

    page = await _search(client, filters={"company": "  ACME  "})

    assert _ids(page) == _expected_ids(acme)


async def test_filter_by_statuses(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """The statuses filter matches any of the given statuses"""
    applied = await ApplicationFactory.create_async(
        user_id=user_id, status=ApplicationStatus.APPLIED
    )
    interviewing = await ApplicationFactory.create_async(
        user_id=user_id, status=ApplicationStatus.INTERVIEWING
    )
    await ApplicationFactory.create_async(user_id=user_id, status=ApplicationStatus.REJECTED)

    page = await _search(
        client,
        filters={"statuses": [ApplicationStatus.APPLIED, ApplicationStatus.INTERVIEWING]},
    )

    assert _ids(page) == _expected_ids(applied, interviewing)


async def test_filter_by_date_range_is_inclusive(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """The date range includes both bounds and skips applications without an applied_on date"""
    on_start = await ApplicationFactory.create_async(user_id=user_id, applied_on=date(2026, 11, 1))
    inside = await ApplicationFactory.create_async(user_id=user_id, applied_on=date(2026, 11, 15))
    on_end = await ApplicationFactory.create_async(user_id=user_id, applied_on=date(2026, 11, 30))
    await ApplicationFactory.create_async(user_id=user_id, applied_on=date(2026, 10, 31))
    await ApplicationFactory.create_async(user_id=user_id, applied_on=date(2026, 12, 1))
    await ApplicationFactory.create_async(
        user_id=user_id, status=ApplicationStatus.WISHLIST, applied_on=None
    )

    page = await _search(client, filters={"applied_between": ["2026-11-01", "2026-11-30"]})

    assert _ids(page) == _expected_ids(on_start, inside, on_end)


async def test_filters_are_combined_with_and(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """Only applications matching every given filter are returned"""
    match = await ApplicationFactory.create_async(
        user_id=user_id,
        company="acme",
        status=ApplicationStatus.INTERVIEWING,
        applied_on=date(2026, 11, 10),
    )
    # Each of these fails exactly one filter.
    await ApplicationFactory.create_async(
        user_id=user_id,
        company="globex",
        status=ApplicationStatus.INTERVIEWING,
        applied_on=date(2026, 11, 10),
    )
    await ApplicationFactory.create_async(
        user_id=user_id,
        company="acme",
        status=ApplicationStatus.REJECTED,
        applied_on=date(2026, 11, 10),
    )
    await ApplicationFactory.create_async(
        user_id=user_id,
        company="acme",
        status=ApplicationStatus.INTERVIEWING,
        applied_on=date(2026, 9, 1),
    )

    page = await _search(
        client,
        filters={
            "company": "acme",
            "statuses": [ApplicationStatus.INTERVIEWING],
            "applied_between": ["2026-11-01", "2026-11-30"],
        },
    )

    assert _ids(page) == _expected_ids(match)


async def test_filters_apply_across_pages(
    client: Client,
    db_session: AsyncSession,
    user_id: uuid.UUID,
) -> None:
    """Following next_cursor keeps the filters applied"""
    # Distinct created_at values: the cursor is keyed on them, and server defaults may tie.
    start = datetime(2026, 11, 1, tzinfo=UTC)
    statuses = [ApplicationStatus.APPLIED] * 3 + [ApplicationStatus.REJECTED] * 2
    created = [
        await ApplicationFactory.create_async(
            user_id=user_id, status=status, created_at=start + timedelta(minutes=minute)
        )
        for minute, status in enumerate(statuses)
    ]
    applied = [a for a in created if a.status == ApplicationStatus.APPLIED]
    filters = {"statuses": [ApplicationStatus.APPLIED]}

    seen: set[str] = set()
    page = await _search(client, filters=filters, limit=2)
    seen |= _ids(page)

    assert page["has_next"] is True

    page = await _search(client, filters=filters, limit=2, cursor=page["next_cursor"])
    seen |= _ids(page)

    assert page["has_next"] is False
    assert seen == _expected_ids(*applied)


@pytest.mark.parametrize(
    "filters",
    [
        {"statuses": []},
        {"company": "   "},
        {"applied_between": ["2026-11-01"]},
    ],
    ids=["empty-statuses", "blank-company", "half-date-range"],
)
async def test_invalid_filters_are_rejected(client: Client, filters: dict[str, Any]) -> None:
    """Malformed filter values fail validation instead of silently matching nothing"""
    result = await client.call_tool("search_applications", {"input": {"filters": filters}})

    assert result.is_error
