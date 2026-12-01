"""Register with a role and programme, and one deadline rule for the job list and apply."""

from sqlmodel import select

from app.models.listing import Listing
from app.models.user import User
from app.services import listings
from app.utilities.security import encrypt_password


def _register(client, username, **extra):
    data = {"username": username, "email": f"{username}@example.com", "password": "secret-pass"}
    data.update(extra)
    return client.post("/register", data=data, follow_redirects=False)


def _user(session, username):
    session.expire_all()
    return session.exec(select(User).where(User.username == username)).first()


# ---- register ----

def test_register_graduate_with_programme(test_client, test_session):
    res = _register(test_client, "newgrad", role="graduate", programme="DCIT")
    assert res.status_code == 303
    user = _user(test_session, "newgrad")
    assert user.role == "graduate"
    assert user.programme == "DCIT"


def test_register_employer_has_no_programme(test_client, test_session):
    _register(test_client, "newemp", role="employer", programme="DCIT")
    user = _user(test_session, "newemp")
    assert user.role == "employer"
    assert user.programme is None


def test_register_cannot_pick_admin(test_client, test_session):
    res = _register(test_client, "sneaky", role="admin")
    assert res.status_code == 303
    assert _user(test_session, "sneaky") is None


def test_register_graduate_needs_programme(test_client, test_session):
    _register(test_client, "noprog", role="graduate")
    assert _user(test_session, "noprog") is None


def test_register_without_role_keeps_starter_behaviour(test_client, test_session):
    _register(test_client, "plain")
    user = _user(test_session, "plain")
    assert user is not None
    assert user.role == "regular_user"


# ---- one deadline rule ----

def _graduate(session):
    grad = User(username="g1", email="g1@example.com", password=encrypt_password("test-password"),
                role="graduate", programme="DCIT")
    session.add(grad)
    session.commit()
    session.refresh(grad)
    return grad


def _listing(session, deadline):
    listing = Listing(employer_id=99, title=f"Role {deadline}", company="Nexora", description="x",
                      apply_mode="collect", deadline=deadline, status="published")
    session.add(listing)
    session.commit()
    session.refresh(listing)
    return listing


def test_job_list_and_apply_use_the_same_today(test_client, test_session, authenticate, monkeypatch):
    monkeypatch.setattr(listings, "today_iso", lambda: "2030-01-10")
    grad = _graduate(test_session)
    last_day = _listing(test_session, "2030-01-10")
    closed = _listing(test_session, "2030-01-09")
    authenticate(grad)

    visible = {job["id"] for job in test_client.get("/api/jobs").json()["jobs"]}
    assert last_day.id in visible
    assert closed.id not in visible

    body = {"cover_letter": "https://example.com/cl.pdf", "resume_text": "https://example.com/cv.pdf"}
    ok = test_client.post("/api/graduates/applications", json={"listing_id": last_day.id, **body})
    refused = test_client.post("/api/graduates/applications", json={"listing_id": closed.id, **body})
    assert ok.status_code == 200
    assert refused.status_code == 400
    assert "deadline" in refused.json()["detail"]
