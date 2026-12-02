from datetime import date, timedelta

from app.models.listing import Listing
from app.models.user import User
from app.utilities.security import encrypt_password


def _make_user(session, username: str, email: str, role: str) -> User:
    user = User(
        username=username,
        email=email,
        password=encrypt_password("test-password"),
        role=role,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def test_employer_listings_returns_own_pending_and_published(test_client, test_session, authenticate):
    employer = _make_user(test_session, "emp1", "emp1@example.com", "employer")
    other_employer = _make_user(test_session, "emp2", "emp2@example.com", "employer")
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    pending_job = Listing(
        employer_id=employer.id,
        title="Pending Role",
        company="Nexora",
        description="Draft listing",
        apply_mode="collect",
        deadline=tomorrow,
        status="pending",
    )
    published_job = Listing(
        employer_id=employer.id,
        title="Published Role",
        company="Nexora",
        description="Live listing",
        apply_mode="collect",
        deadline=tomorrow,
        status="published",
    )
    other_job = Listing(
        employer_id=other_employer.id,
        title="Other Employer Role",
        company="OtherCo",
        description="Not yours",
        apply_mode="collect",
        deadline=tomorrow,
        status="published",
    )
    test_session.add_all([pending_job, published_job, other_job])
    test_session.commit()

    authenticate(employer)
    res = test_client.get("/api/employer/listings")
    assert res.status_code == 200
    titles = [item["title"] for item in res.json()["listings"]]
    assert "Pending Role" in titles
    assert "Published Role" in titles
    assert "Other Employer Role" not in titles


def test_employer_listings_rejects_graduate(test_client, test_session, authenticate):
    grad = _make_user(test_session, "grad1", "grad1@example.com", "graduate")
    authenticate(grad)
    res = test_client.get("/api/employer/listings")
    assert res.status_code == 403


def test_employer_home_scrolls_applicants_panel_into_view(test_client, test_session, authenticate):
    employer = _make_user(test_session, "emp-scroll", "emp-scroll@example.com", "employer")
    authenticate(employer)

    res = test_client.get("/app")

    assert res.status_code == 200
    assert 'id="applicantsPanel"' in res.text
    # The click handler must call the scroll helper right after loading applicants
    # (matching the call, not just the function definition).
    assert "button.dataset.listingTitle);\n    scrollToApplicants();" in res.text
    assert "function scrollToApplicants()" in res.text
    assert "window.scrollTo(" in res.text


def test_app_route_renders_role_specific_home(test_client, test_session, authenticate):
    grad = _make_user(test_session, "grad_view", "grad_view@example.com", "graduate")
    employer = _make_user(test_session, "emp_view", "emp_view@example.com", "employer")

    authenticate(grad)
    grad_res = test_client.get("/app")
    assert grad_res.status_code == 200
    assert "Graduate Home" in grad_res.text

    authenticate(employer)
    emp_res = test_client.get("/app")
    assert emp_res.status_code == 200
    assert "Employer Home" in emp_res.text