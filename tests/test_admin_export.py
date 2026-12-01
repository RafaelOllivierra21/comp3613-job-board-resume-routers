"""Admin export keeps the starter JSON response and offers CSV on request (AC 16)."""

import csv
import io
from datetime import date, timedelta

from app.models.application import Application
from app.models.listing import Listing
from app.models.user import User
from app.utilities.security import encrypt_password


def _make_user(session, username: str, role: str) -> User:
    user = User(
        username=username,
        email=f"{username}@example.com",
        password=encrypt_password("test-password"),
        role=role,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _listing_with_application(session):
    admin = _make_user(session, "admin1", "admin")
    employer = _make_user(session, "emp1", "employer")
    graduate = _make_user(session, "grad1", "graduate")
    listing = Listing(
        employer_id=employer.id,
        title="Junior Role",
        company="Nexora",
        description="Live listing",
        apply_mode="collect",
        deadline=(date.today() + timedelta(days=5)).isoformat(),
        status="published",
    )
    session.add(listing)
    session.commit()
    session.refresh(listing)
    application = Application(
        listing_id=listing.id,
        graduate_id=graduate.id,
        cover_letter="https://example.com/cover-letter.pdf",
        resume_text="https://example.com/resume.pdf",
        state_name="shortlisted",
    )
    session.add(application)
    session.commit()
    return admin, employer, listing


def test_export_defaults_to_starter_json(test_client, test_session, authenticate):
    admin, _, listing = _listing_with_application(test_session)
    authenticate(admin)

    res = test_client.get(f"/api/admin/listings/{listing.id}/export")

    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["format"] == "json"
    assert len(body["package"]) == 1
    assert body["package"][0]["status"] == "shortlisted"
    assert body["package"][0]["resume_text"] == "https://example.com/resume.pdf"


def test_export_csv_when_asked(test_client, test_session, authenticate):
    admin, _, listing = _listing_with_application(test_session)
    authenticate(admin)

    res = test_client.get(f"/api/admin/listings/{listing.id}/export?format=csv")

    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/csv")
    assert f'applicants-{listing.id}.csv' in res.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(res.text)))
    assert len(rows) == 1
    assert rows[0]["state_name"] == "shortlisted"
    assert rows[0]["status"] == "shortlisted"
    assert rows[0]["cover_letter"] == "https://example.com/cover-letter.pdf"


def test_export_refused_for_employer(test_client, test_session, authenticate):
    _, employer, listing = _listing_with_application(test_session)
    authenticate(employer)

    res = test_client.get(f"/api/admin/listings/{listing.id}/export?format=csv")

    assert res.status_code == 403
