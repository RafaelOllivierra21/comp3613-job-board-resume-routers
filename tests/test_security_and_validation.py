"""Security and validation fixes: admin-only user list, listing input validation,
XSS-safe templates, CSV formula injection, duplicate applications, and
notification de-duplication."""

import csv
import io
from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlmodel import select

from app.models.application import Application
from app.models.listing import Listing
from app.models.notification import Notification
from app.models.subscription import Subscription
from app.models.user import User
from app.routers.board import csv_safe
from app.utilities.security import encrypt_password

TEMPLATES = Path(__file__).resolve().parent.parent / "app" / "templates"
FUTURE = (date.today() + timedelta(days=7)).isoformat()


# ---------------------------------------------------------------- helpers


def _make_user(session, username: str, role: str, programme: str | None = None) -> User:
    user = User(
        username=username,
        email=f"{username}@example.com",
        password=encrypt_password("test-password"),
        role=role,
        programme=programme,
        resume_text="My resume" if role == "graduate" else None,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _make_listing(session, employer_id: int, title="Role", status="published", **kw) -> Listing:
    listing = Listing(
        employer_id=employer_id,
        title=title,
        company=kw.get("company", "Nexora"),
        description="desc",
        apply_mode=kw.get("apply_mode", "collect"),
        external_url=kw.get("external_url"),
        deadline=FUTURE,
        status=status,
    )
    session.add(listing)
    session.commit()
    session.refresh(listing)
    return listing


def _listing_body(**overrides):
    body = {
        "title": "Junior Dev",
        "company": "Nexora",
        "description": "Build things",
        "apply_mode": "collect",
        "deadline": FUTURE,
    }
    body.update(overrides)
    return body


# ------------------------------------------------- 1. GET /api/users access


def test_users_list_requires_login(test_client):
    assert test_client.get("/api/users").status_code == 401


@pytest.mark.parametrize("role", ["graduate", "employer"])
def test_users_list_forbidden_for_non_admin(test_client, test_session, authenticate, role):
    authenticate(_make_user(test_session, f"u_{role}", role))
    assert test_client.get("/api/users").status_code == 403


def test_users_list_allowed_for_admin(test_client, test_session, authenticate):
    authenticate(_make_user(test_session, "admin1", "admin"))
    res = test_client.get("/api/users")
    assert res.status_code == 200
    assert [u["username"] for u in res.json()] == ["admin1"]
    assert "password" not in res.json()[0]


# --------------------------------------------- 2. submit_listing validation


@pytest.mark.parametrize("field", ["title", "company", "description"])
@pytest.mark.parametrize("blank", ["", "   ", "\t\n"])
def test_submit_listing_rejects_blank_fields(test_client, test_session, authenticate, field, blank):
    authenticate(_make_user(test_session, "emp1", "employer"))
    res = test_client.post("/api/employer/listings", json=_listing_body(**{field: blank}))
    assert res.status_code == 400
    assert test_session.exec(select(Listing)).all() == []


def test_submit_listing_strips_whitespace(test_client, test_session, authenticate):
    authenticate(_make_user(test_session, "emp1", "employer"))
    res = test_client.post(
        "/api/employer/listings",
        json=_listing_body(title="  Junior Dev  ", company=" Nexora ", description="\nBuild\n"),
    )
    assert res.status_code == 200
    listing = test_session.get(Listing, res.json()["listing_id"])
    assert (listing.title, listing.company, listing.description) == ("Junior Dev", "Nexora", "Build")


@pytest.mark.parametrize(
    "deadline",
    ["2026-13-01", "2026-02-30", "26-01-01", "2026/01/01", "20260101", "2026-01-01T00:00", "tomorrow", ""],
)
def test_submit_listing_rejects_bad_deadline(test_client, test_session, authenticate, deadline):
    authenticate(_make_user(test_session, "emp1", "employer"))
    res = test_client.post("/api/employer/listings", json=_listing_body(deadline=deadline))
    assert res.status_code == 400
    assert "deadline" in res.json()["detail"]


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "ftp://example.com/job",
        "https://",
        "example.com/job",
        "//example.com/job",
    ],
)
def test_submit_listing_rejects_unsafe_external_url(test_client, test_session, authenticate, url):
    authenticate(_make_user(test_session, "emp1", "employer"))
    res = test_client.post(
        "/api/employer/listings", json=_listing_body(apply_mode="external", external_url=url)
    )
    assert res.status_code == 400
    assert "external_url" in res.json()["detail"]


@pytest.mark.parametrize("url", ["https://example.com/apply", "http://jobs.example.org/1?x=y"])
def test_submit_listing_accepts_http_external_url(test_client, test_session, authenticate, url):
    authenticate(_make_user(test_session, "emp1", "employer"))
    res = test_client.post(
        "/api/employer/listings", json=_listing_body(apply_mode="external", external_url=url)
    )
    assert res.status_code == 200, res.text


def test_external_url_validated_even_for_collect_mode(test_client, test_session, authenticate):
    authenticate(_make_user(test_session, "emp1", "employer"))
    res = test_client.post(
        "/api/employer/listings", json=_listing_body(external_url="javascript:alert(1)")
    )
    assert res.status_code == 400


# ------------------------------------------------------ 3 & 4. templates


def test_employer_template_has_no_inline_load_applicants_handler():
    html = (TEMPLATES / "employer_home.html").read_text()
    assert 'onclick="loadApplicants' not in html
    assert "data-view-applicants=" in html
    assert "data-listing-title=" in html
    assert 'getElementById("myListings").addEventListener("click"' in html


def test_graduate_template_guards_external_link():
    html = (TEMPLATES / "graduate_home.html").read_text()
    assert "/^https?:\\/\\//i.test(" in html
    assert 'rel="noopener noreferrer"' in html
    assert "External link unavailable" in html
    # The old fallback rendered an Apply link for any value, including javascript: URLs.
    assert 'job.external_url || "#"' not in html


# ------------------------------------------------- 5. CSV formula injection


@pytest.mark.parametrize("value", ["=1+1", "+cmd", "-2", "@SUM(A1)", "\tx", "\rx"])
def test_csv_safe_prefixes_formula_triggers(value):
    assert csv_safe(value) == "'" + value


@pytest.mark.parametrize("value", ["hello", "", "https://x.com/a=b", 5, None])
def test_csv_safe_leaves_other_values(value):
    assert csv_safe(value) == value


def _listing_with_malicious_application(session):
    admin = _make_user(session, "admin1", "admin")
    employer = _make_user(session, "emp1", "employer")
    graduate = _make_user(session, "grad1", "graduate", "DCIT")
    listing = _make_listing(session, employer.id)
    session.add(
        Application(
            listing_id=listing.id,
            graduate_id=graduate.id,
            cover_letter='=HYPERLINK("http://evil.example","click")',
            resume_text="@SUM(1+1)",
        )
    )
    session.commit()
    return admin, listing


def test_csv_export_neutralises_formulas(test_client, test_session, authenticate):
    admin, listing = _listing_with_malicious_application(test_session)
    authenticate(admin)

    res = test_client.get(f"/api/admin/listings/{listing.id}/export?format=csv")

    assert res.status_code == 200
    row = next(csv.DictReader(io.StringIO(res.text)))
    assert row["cover_letter"] == '\'=HYPERLINK("http://evil.example","click")'
    assert row["resume_text"] == "'@SUM(1+1)"


def test_json_export_is_unchanged(test_client, test_session, authenticate):
    admin, listing = _listing_with_malicious_application(test_session)
    authenticate(admin)

    res = test_client.get(f"/api/admin/listings/{listing.id}/export")

    assert res.status_code == 200
    app_row = res.json()["package"][0]
    assert app_row["cover_letter"] == '=HYPERLINK("http://evil.example","click")'
    assert app_row["resume_text"] == "@SUM(1+1)"


# --------------------------------------------- 6. duplicate applications


def test_duplicate_application_returns_409(test_client, test_session, authenticate):
    employer = _make_user(test_session, "emp1", "employer")
    graduate = _make_user(test_session, "grad1", "graduate", "DCIT")
    listing = _make_listing(test_session, employer.id)
    authenticate(graduate)
    body = {"listing_id": listing.id, "cover_letter": "Hire me"}

    first = test_client.post("/api/graduates/applications", json=body)
    second = test_client.post("/api/graduates/applications", json=body)

    assert first.status_code == 200
    assert second.status_code == 409
    assert second.json()["detail"] == "you have already applied to this listing"
    assert len(test_session.exec(select(Application)).all()) == 1


def test_same_graduate_can_apply_to_different_listings(test_client, test_session, authenticate):
    employer = _make_user(test_session, "emp1", "employer")
    graduate = _make_user(test_session, "grad1", "graduate", "DCIT")
    a = _make_listing(test_session, employer.id, title="A")
    b = _make_listing(test_session, employer.id, title="B")
    authenticate(graduate)

    for listing in (a, b):
        res = test_client.post(
            "/api/graduates/applications", json={"listing_id": listing.id, "cover_letter": "Hi"}
        )
        assert res.status_code == 200


# ------------------------------------------------------ 7. notifications


def _subscribed_graduates(session, n=2):
    grads = [_make_user(session, f"grad{i}", "graduate", "DCIT") for i in range(n)]
    session.add_all(Subscription(graduate_id=g.id) for g in grads)
    session.commit()
    return grads


def _notifications(session):
    session.expire_all()
    return session.exec(select(Notification)).all()


def test_notify_refuses_unpublished_listing(test_client, test_session, authenticate):
    admin = _make_user(test_session, "admin1", "admin")
    employer = _make_user(test_session, "emp1", "employer")
    _subscribed_graduates(test_session)
    listing = _make_listing(test_session, employer.id, status="pending")
    authenticate(admin)

    res = test_client.post(f"/api/admin/listings/{listing.id}/notify")

    assert res.status_code == 400
    assert _notifications(test_session) == []


def test_notify_after_publish_does_not_duplicate(test_client, test_session, authenticate):
    admin = _make_user(test_session, "admin1", "admin")
    employer = _make_user(test_session, "emp1", "employer")
    _subscribed_graduates(test_session, n=2)
    listing = _make_listing(test_session, employer.id, status="pending")
    authenticate(admin)

    publish = test_client.post(f"/api/admin/listings/{listing.id}/publish")
    notify = test_client.post(f"/api/admin/listings/{listing.id}/notify")

    assert publish.json()["count"] == 2
    assert notify.status_code == 200
    assert notify.json()["count"] == 0
    notes = _notifications(test_session)
    assert len(notes) == 2
    assert all(n.message.endswith(f"(listing #{listing.id})") for n in notes)


def test_notify_reaches_only_new_subscribers(test_client, test_session, authenticate):
    admin = _make_user(test_session, "admin1", "admin")
    employer = _make_user(test_session, "emp1", "employer")
    _subscribed_graduates(test_session, n=1)
    listing = _make_listing(test_session, employer.id, status="pending")
    authenticate(admin)
    test_client.post(f"/api/admin/listings/{listing.id}/publish")

    late = _make_user(test_session, "late", "graduate", "DCIT")
    test_session.add(Subscription(graduate_id=late.id))
    test_session.commit()
    res = test_client.post(f"/api/admin/listings/{listing.id}/notify")

    assert res.json()["count"] == 1
    late_notes = [n for n in _notifications(test_session) if n.user_id == late.id]
    assert len(late_notes) == 1


def test_same_title_listings_are_notified_separately(test_client, test_session, authenticate):
    admin = _make_user(test_session, "admin1", "admin")
    employer = _make_user(test_session, "emp1", "employer")
    _subscribed_graduates(test_session, n=1)
    # ids 1 and 11 would collide under a naive "contains '#1'" check
    listings = [
        _make_listing(test_session, employer.id, title="Same Title", status="pending")
        for _ in range(11)
    ]
    first, eleventh = listings[0], listings[10]
    authenticate(admin)

    test_client.post(f"/api/admin/listings/{first.id}/publish")
    res = test_client.post(f"/api/admin/listings/{eleventh.id}/publish")

    assert res.json()["count"] == 1
    messages = sorted(n.message for n in _notifications(test_session))
    assert messages == sorted(
        [
            f"New job published: Same Title at Nexora (listing #{first.id})",
            f"New job published: Same Title at Nexora (listing #{eleventh.id})",
        ]
    )
