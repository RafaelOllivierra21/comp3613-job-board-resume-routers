"""Listing submit / publish / browse helpers."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import urlparse

from sqlmodel import Session, select

from app.database import engine
from app.models.listing import Listing
from app.models.notification import Notification
from app.models.subscription import Subscription
from app.services.board_auth import get_user

ELIGIBLE_PROGRAMMES = {"DCIT"}

_DEADLINE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _valid_deadline(deadline: str) -> bool:
    """Strict YYYY-MM-DD that is also a real calendar date (no 2026-02-30)."""
    if not isinstance(deadline, str) or not _DEADLINE_RE.fullmatch(deadline):
        return False
    try:
        date.fromisoformat(deadline)
    except ValueError:
        return False
    return True


def _valid_external_url(url: str) -> bool:
    """Only http(s) URLs with a host. Blocks javascript:, data:, etc."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _notification_tag(listing_id: int) -> str:
    return f"(listing #{listing_id})"


def subscribe(graduate_id: int) -> dict[str, Any]:
    user = get_user(graduate_id)
    if not user or user["role"] != "graduate":
        return {"ok": False, "error": "graduates only", "status_code": 403}
    if user.get("programme") not in ELIGIBLE_PROGRAMMES:
        return {
            "ok": False,
            "error": "only eligible programme graduates can subscribe",
            "status_code": 403,
        }
    with Session(engine) as session:
        existing = session.exec(
            select(Subscription).where(Subscription.graduate_id == graduate_id)
        ).one_or_none()
        if existing is None:
            session.add(Subscription(graduate_id=graduate_id))
            session.commit()
    return {"ok": True}


_TAG_RE = re.compile(r"\s*\(listing #\d+\)$")


def list_notifications(graduate_id: int) -> dict[str, Any]:
    """The graduate's own job alerts, newest first, plus whether they are subscribed.

    Read only. There is no timestamp column, so newest first means highest id first.
    The internal "(listing #id)" tag that _notify() uses to avoid repeats is removed
    from the text shown to the graduate.
    """
    user = get_user(graduate_id)
    if not user or user["role"] != "graduate":
        return {"ok": False, "error": "graduates only", "status_code": 403}
    with Session(engine) as session:
        subscribed = (
            session.exec(
                select(Subscription).where(Subscription.graduate_id == graduate_id)
            ).one_or_none()
            is not None
        )
        rows = session.exec(
            select(Notification)
            .where(Notification.user_id == graduate_id)
            .order_by(Notification.id.desc())
        ).all()
        notifications = [
            {"id": n.id, "message": _TAG_RE.sub("", n.message)} for n in rows
        ]
    return {"ok": True, "subscribed": subscribed, "notifications": notifications}


def today_iso() -> str:
    """Today's date (UTC) as YYYY-MM-DD.

    The one deadline rule for the job board. Both the graduate job list and apply use it,
    so a listing is open to apply for exactly the days it shows in the list. The deadline
    day itself is still open.
    """
    return datetime.now(timezone.utc).date().isoformat()


def list_jobs_for_graduates() -> list[dict[str, Any]]:
    """Only published listings whose deadline has not passed."""
    today = today_iso()
    with Session(engine) as session:
        rows = session.exec(
            select(Listing)
            .where(Listing.status == "published")
            .where(Listing.deadline >= today)
            .order_by(Listing.id)
        ).all()
        return [r.model_dump() for r in rows]


def list_pending_for_admin() -> list[dict[str, Any]]:
    with Session(engine) as session:
        rows = session.exec(
            select(Listing).where(Listing.status == "pending").order_by(Listing.id)
        ).all()
        return [r.model_dump() for r in rows]

def list_listings_for_employer(employer_id: int) -> list[dict[str, Any]]:
    """All listings owned by the employer (pending, published, expired)."""
    with Session(engine) as session:
        rows = session.exec(
            select(Listing)
            .where(Listing.employer_id == employer_id)
            .order_by(Listing.id.desc())
        ).all()
        return [r.model_dump() for r in rows]


def submit_listing(
    employer_id: int,
    title: str,
    company: str,
    description: str,
    apply_mode: str,
    deadline: str,
    external_url: str | None = None,
) -> dict[str, Any]:
    user = get_user(employer_id)
    if not user or user["role"] != "employer":
        return {"ok": False, "error": "employers only"}

    title = (title or "").strip()
    company = (company or "").strip()
    description = (description or "").strip()
    if not title or not company or not description:
        return {"ok": False, "error": "title, company and description are required"}
    if apply_mode not in {"collect", "external"}:
        return {"ok": False, "error": "apply_mode must be collect|external"}
    if not _valid_deadline(deadline):
        return {"ok": False, "error": "deadline must be a valid date in YYYY-MM-DD format"}

    external_url = (external_url or "").strip() or None
    if apply_mode == "external" and not external_url:
        return {"ok": False, "error": "external_url required"}
    if external_url is not None and not _valid_external_url(external_url):
        return {"ok": False, "error": "external_url must be an http(s) URL with a host"}

    # An admin must publish it before graduates can see it.
    status = "pending"
    with Session(engine) as session:
        listing = Listing(
            employer_id=employer_id,
            title=title,
            company=company,
            description=description,
            apply_mode=apply_mode,
            external_url=external_url,
            deadline=deadline,
            status=status,
        )
        session.add(listing)
        session.commit()
        session.refresh(listing)
        return {"ok": True, "listing_id": listing.id, "status": status}


def _notify(session: Session, listing: Listing) -> int:
    """Add one notification per subscriber who has not already had one for this
    listing. Returns how many were sent.

    The listing id is embedded in the message so two listings with the same title
    stay distinguishable, and so a repeat notify does not spam subscribers.
    """
    tag = _notification_tag(listing.id)
    already_notified = set(
        session.exec(
            select(Notification.user_id).where(Notification.message.endswith(tag))
        ).all()
    )
    count = 0
    for sub in session.exec(select(Subscription)).all():
        if sub.graduate_id in already_notified:
            continue
        session.add(
            Notification(
                user_id=sub.graduate_id,
                message=f"New job published: {listing.title} at {listing.company} {tag}",
            )
        )
        count += 1
    return count


def publish_listing(admin_id: int, listing_id: int) -> dict[str, Any]:
    """Publish a pending listing and notify subscribers in the same step."""
    admin = get_user(admin_id)
    if not admin or admin["role"] != "admin":
        return {"ok": False, "error": "admin only"}
    with Session(engine) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            return {"ok": False, "error": "listing not found"}
        if listing.status == "published":
            return {"ok": True, "notified": False, "count": 0}
        listing.status = "published"
        session.add(listing)
        count = _notify(session, listing)
        session.commit()
    return {"ok": True, "notified": True, "count": count}


def notify_subscribers(admin_id: int, listing_id: int) -> dict[str, Any]:
    admin = get_user(admin_id)
    if not admin or admin["role"] != "admin":
        return {"ok": False, "error": "admin only"}
    with Session(engine) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            return {"ok": False, "error": "listing not found"}
        if listing.status != "published":
            return {"ok": False, "error": "only published listings can be announced"}
        count = _notify(session, listing)
        session.commit()
        return {"ok": True, "count": count}
