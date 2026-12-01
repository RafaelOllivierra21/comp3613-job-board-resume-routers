"""Graduate notifications view: GET /api/graduates/notifications (AC 7, FR-04).

Read only. A graduate sees their own job alerts newest first, without the internal
"(listing #id)" tag, plus whether they are subscribed.
"""

from datetime import datetime, timedelta, timezone

import pytest

from app.models.notification import Notification
from app.models.subscription import Subscription
from app.models.user import User
from app.utilities.security import encrypt_password

FUTURE = (datetime.now(timezone.utc).date() + timedelta(days=7)).isoformat()
URL = "/api/graduates/notifications"


def _make_user(session, username: str, role: str, programme: str | None = None) -> User:
    user = User(
        username=username,
        email=f"{username}@example.com",
        password=encrypt_password("test-password"),
        role=role,
        programme=programme,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _notify(session, user_id: int, message: str) -> Notification:
    row = Notification(user_id=user_id, message=message)
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def _subscribe(session, graduate_id: int) -> None:
    session.add(Subscription(graduate_id=graduate_id))
    session.commit()


def test_notifications_require_login(test_client):
    assert test_client.get(URL).status_code == 401


@pytest.mark.parametrize("role", ["employer", "admin"])
def test_notifications_are_for_graduates_only(test_client, test_session, authenticate, role):
    user = _make_user(test_session, f"some.{role}", role)
    authenticate(user)
    res = test_client.get(URL)
    assert res.status_code == 403
    assert res.json()["detail"] == "graduates only"


def test_graduate_sees_only_own_notifications(test_client, test_session, authenticate):
    me = _make_user(test_session, "grad.me", "graduate", "DCIT")
    other = _make_user(test_session, "grad.other", "graduate", "DCIT")
    _notify(test_session, me.id, "New job published: Mine at Nexora (listing #1)")
    _notify(test_session, other.id, "New job published: Theirs at Nexora (listing #1)")

    authenticate(me)
    res = test_client.get(URL)
    assert res.status_code == 200
    messages = [n["message"] for n in res.json()["notifications"]]
    assert messages == ["New job published: Mine at Nexora"]


def test_notifications_newest_first(test_client, test_session, authenticate):
    grad = _make_user(test_session, "grad.order", "graduate", "DCIT")
    first = _notify(test_session, grad.id, "New job published: First at Nexora (listing #1)")
    second = _notify(test_session, grad.id, "New job published: Second at Nexora (listing #2)")
    third = _notify(test_session, grad.id, "New job published: Third at Nexora (listing #3)")

    authenticate(grad)
    body = test_client.get(URL).json()
    assert [n["id"] for n in body["notifications"]] == [third.id, second.id, first.id]


def test_internal_listing_tag_is_stripped(test_client, test_session, authenticate):
    grad = _make_user(test_session, "grad.tag", "graduate", "DCIT")
    _notify(test_session, grad.id, "New job published: QA Intern at Acme Soft (listing #12)")
    _notify(test_session, grad.id, "Plain message with no tag")

    authenticate(grad)
    messages = [n["message"] for n in test_client.get(URL).json()["notifications"]]
    assert messages == ["Plain message with no tag", "New job published: QA Intern at Acme Soft"]
    assert all("listing #" not in m for m in messages)


def test_subscribed_flag_false_then_true(test_client, test_session, authenticate):
    grad = _make_user(test_session, "grad.flag", "graduate", "DCIT")
    authenticate(grad)

    before = test_client.get(URL).json()
    assert before == {"ok": True, "subscribed": False, "notifications": []}

    assert test_client.post("/api/graduates/subscribe").status_code == 200
    after = test_client.get(URL).json()
    assert after["subscribed"] is True
    assert after["notifications"] == []


def test_non_dcit_graduate_sees_empty_unsubscribed_view(test_client, test_session, authenticate):
    """Not eligible to subscribe (AC 8), but the view itself still answers."""
    grad = _make_user(test_session, "grad.notdcit", "graduate", "Other")
    authenticate(grad)
    res = test_client.get(URL)
    assert res.status_code == 200
    assert res.json() == {"ok": True, "subscribed": False, "notifications": []}


def test_notification_appears_after_admin_publishes(test_client, test_session, authenticate):
    grad = _make_user(test_session, "grad.alert", "graduate", "DCIT")
    unsubscribed = _make_user(test_session, "grad.quiet", "graduate", "DCIT")
    employer = _make_user(test_session, "emp.alert", "employer")
    admin = _make_user(test_session, "admin.alert", "admin")
    _subscribe(test_session, grad.id)

    authenticate(employer)
    listing_id = test_client.post(
        "/api/employer/listings",
        json={
            "title": "Junior Dev",
            "company": "Nexora",
            "description": "Build things",
            "apply_mode": "collect",
            "deadline": FUTURE,
        },
    ).json()["listing_id"]

    # Still pending, so no alert yet.
    authenticate(grad)
    assert test_client.get(URL).json()["notifications"] == []

    authenticate(admin)
    assert test_client.post(f"/api/admin/listings/{listing_id}/publish").status_code == 200

    authenticate(grad)
    body = test_client.get(URL).json()
    assert body["subscribed"] is True
    assert [n["message"] for n in body["notifications"]] == [
        "New job published: Junior Dev at Nexora"
    ]

    authenticate(unsubscribed)
    assert test_client.get(URL).json()["notifications"] == []
