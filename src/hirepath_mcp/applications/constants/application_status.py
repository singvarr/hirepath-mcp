import enum


class ApplicationStatus(enum.StrEnum):
    WISHLIST = "wishlist"
    APPLIED = "applied"
    INTERVIEWING = "interviewing"
    OFFER = "offer"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


INACTIVE_STATUSES = (ApplicationStatus.REJECTED, ApplicationStatus.WITHDRAWN)
"""Closed applications don't block re-applying to the same role at the same company."""

STATUS_TRANSITIONS: dict[ApplicationStatus, tuple[ApplicationStatus, ...] | None] = {
    ApplicationStatus.WISHLIST: (ApplicationStatus.APPLIED, ApplicationStatus.WITHDRAWN),
    ApplicationStatus.APPLIED: (ApplicationStatus.INTERVIEWING, *INACTIVE_STATUSES),
    ApplicationStatus.INTERVIEWING: (ApplicationStatus.OFFER, *INACTIVE_STATUSES),
    ApplicationStatus.OFFER: (ApplicationStatus.ACCEPTED, *INACTIVE_STATUSES),
    ApplicationStatus.ACCEPTED: None,
    ApplicationStatus.REJECTED: None,
    ApplicationStatus.WITHDRAWN: None,
}
"""Active statuses move one step forward or close out; terminal statuses (None) can't transition.

WISHLIST isn't here: it leaves the wishlist through add_application, not a status update.
"""
