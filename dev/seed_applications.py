"""Reset the applications table and fill it with 30 sample applications for USER_ID from .env.

Usage (from the project root, so `.env` is picked up):

    uv run python dev/seed_applications.py

WARNING: deletes every row in `applications` (all users) before seeding.

The data set covers:
- every status, spread over the last ~8 months;
- one company with several different roles (stripe, google, grammarly);
- the same company + role applied to more than once, where the earlier attempts are closed
  (rejected / withdrawn) and the latest is active (google, shopify, spotify, datadog, revolut).
  At most one active application per (user, company, role) exists, as the partial unique
  index requires.
"""

import asyncio
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine

from hirepath_mcp.config import get_settings
from hirepath_mcp.db.bootstrap import create_engine, create_sessionmaker
from hirepath_mcp.applications.models import Application, ApplicationStatus

S = ApplicationStatus


@dataclass(frozen=True)
class Seed:
    company: str  # lowercase, like CreateApplicationPayload normalizes it
    role: str
    status: ApplicationStatus
    days_ago: int  # when the application was created / submitted
    notes: str | None = None


SEEDS: list[Seed] = [
    # Same company, different roles.
    Seed(
        "stripe",
        "Backend Engineer",
        S.INTERVIEWING,
        21,
        "Passed recruiter screen, system design next.",
    ),
    Seed("stripe", "Platform Engineer", S.APPLIED, 9),
    Seed("stripe", "Staff Software Engineer", S.WISHLIST, 2, "Need a referral first."),
    # Same company + role: rejected earlier, re-applied and now interviewing.
    Seed("google", "Senior Software Engineer", S.REJECTED, 240, "Rejected after onsite."),
    Seed("google", "Senior Software Engineer", S.INTERVIEWING, 30, "Re-applied after cooldown."),
    Seed("google", "Site Reliability Engineer", S.APPLIED, 12),
    # Same company + role: withdrawn earlier, applied again.
    Seed(
        "shopify", "Backend Developer", S.WITHDRAWN, 150, "Withdrew: relocation was required then."
    ),
    Seed("shopify", "Backend Developer", S.APPLIED, 6, "Role is remote now."),
    # Same company + role: rejected twice, third attempt got an offer.
    Seed("spotify", "Data Engineer", S.REJECTED, 220),
    Seed("spotify", "Data Engineer", S.REJECTED, 120, "Rejected after take-home."),
    Seed("spotify", "Data Engineer", S.OFFER, 40, "Offer received, deadline in 2 weeks."),
    # Same company + role: active first, an older duplicate withdrawn.
    Seed("datadog", "Python Developer", S.WITHDRAWN, 90, "Withdrew to focus on other processes."),
    Seed("datadog", "Python Developer", S.INTERVIEWING, 18),
    # Same company + role: rejected recently, a newer opening applied to.
    Seed("revolut", "Python Developer", S.REJECTED, 75),
    Seed("revolut", "Python Developer", S.APPLIED, 4),
    # Same company, different roles, mixed outcome.
    Seed("grammarly", "Senior Python Engineer", S.INTERVIEWING, 25),
    Seed("grammarly", "ML Engineer", S.REJECTED, 60),
    # Single applications across all statuses.
    Seed("netflix", "Senior Backend Engineer", S.OFFER, 50, "Compensation discussion scheduled."),
    Seed("monobank", "Backend Developer", S.OFFER, 35),
    Seed("airbnb", "Software Engineer", S.REJECTED, 100),
    Seed("wise", "Backend Engineer", S.REJECTED, 80, "No feedback provided."),
    Seed("mongodb", "Backend Engineer", S.WITHDRAWN, 55, "Withdrew: salary range too low."),
    Seed("gitlab", "Backend Engineer (Python)", S.APPLIED, 14),
    Seed("cloudflare", "Systems Engineer", S.APPLIED, 10),
    Seed("n26", "Platform Engineer", S.APPLIED, 7),
    Seed(
        "booking.com", "Senior Backend Developer", S.INTERVIEWING, 28, "Tech interview on Friday."
    ),
    Seed("macpaw", "Senior Python Engineer", S.INTERVIEWING, 16),
    Seed("canonical", "Python Engineer", S.WISHLIST, 3),
    Seed("elastic", "Software Engineer", S.WISHLIST, 1),
    Seed("jetbrains", "Python Developer Advocate", S.WISHLIST, 5, "Check team and stack."),
]

# How long after creation each status was last touched.
STATUS_AGE_DAYS = {
    S.WISHLIST: 0,
    S.APPLIED: 1,
    S.INTERVIEWING: 7,
    S.OFFER: 21,
    S.REJECTED: 14,
    S.WITHDRAWN: 10,
}


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def build_applications(user_id: UUID, now: datetime) -> list[Application]:
    applications = []
    for seed in SEEDS:
        created_at = now - timedelta(days=seed.days_ago)
        updated_at = min(created_at + timedelta(days=STATUS_AGE_DAYS[seed.status]), now)
        applications.append(
            Application(
                user_id=user_id,
                company=seed.company,
                role=seed.role,
                status=seed.status,
                url=f"https://jobs.example.com/{_slug(seed.company)}/{_slug(seed.role)}",
                notes=seed.notes,
                applied_on=None if seed.status == S.WISHLIST else created_at.date(),
                created_at=created_at,
                updated_at=updated_at,
            )
        )
    return applications


async def seed(engine: AsyncEngine, user_id: UUID) -> list[Application]:
    applications = build_applications(user_id, datetime.now(UTC))
    async with create_sessionmaker(engine)() as session, session.begin():
        # One transaction: if any insert fails, the old data stays.
        await session.execute(delete(Application))
        session.add_all(applications)
    return applications


async def main() -> None:
    settings = get_settings()
    engine = create_engine(settings)
    try:
        applications = await seed(engine, settings.user_id)
    finally:
        await engine.dispose()

    counts = Counter(a.status for a in applications)
    print(f"Seeded {len(applications)} applications for user {settings.user_id}:")
    for status in ApplicationStatus:
        print(f"  {status.value:<13} {counts[status]}")


if __name__ == "__main__":
    asyncio.run(main())
