"""Job-board scenario JSON API (OpenAPI /docs).

Log in with POST /api/auth/login first. It sets the access_token cookie,
and every other route except /api/jobs takes the acting user from it.
"""

from __future__ import annotations

import csv
import io

from typing import Any

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from app.dependencies.auth import AuthDep
from app.services import applications, listings
from app.services import board_auth as auth
from app.utilities.security import access_token_cookie_kwargs, create_access_token

router = APIRouter(tags=["job-board"])

# Characters that make Excel/Sheets treat a cell as a formula (CSV injection).
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value: Any) -> Any:
    """Neutralise spreadsheet formulas by prefixing risky strings with a quote."""
    if isinstance(value, str) and value.startswith(_CSV_FORMULA_PREFIXES):
        return "'" + value
    return value


class LoginBody(BaseModel):
    email: str
    password: str


class ListingBody(BaseModel):
    title: str
    company: str
    description: str
    apply_mode: str = Field(description="collect | external")
    deadline: str = Field(description="ISO date YYYY-MM-DD")
    external_url: str | None = None


class ApplyBody(BaseModel):
    listing_id: int
    cover_letter: str
    resume_text: str | None = None


class TransitionBody(BaseModel):
    action: str = Field(
        description="mark_reviewed | shortlist | reject | hire"
    )


@router.post("/auth/login")
def login(body: LoginBody, response: Response) -> dict[str, Any]:
    user = auth.login(body.email, body.password)
    if not user:
        raise HTTPException(status_code=401, detail="invalid credentials")
    token = create_access_token(data={"sub": str(user["id"]), "role": user["role"]})
    response.set_cookie(key="access_token", value=token, **access_token_cookie_kwargs())
    return {"user": user}


@router.post("/graduates/subscribe")
def subscribe(user: AuthDep) -> dict[str, Any]:
    result = listings.subscribe(user.id)
    if not result.get("ok"):
        raise HTTPException(
            status_code=result.get("status_code", 400), detail=result.get("error")
        )
    return result


@router.get("/graduates/notifications")
def my_notifications(user: AuthDep) -> dict[str, Any]:
    result = listings.list_notifications(user.id)
    if not result.get("ok"):
        raise HTTPException(
            status_code=result.get("status_code", 400), detail=result.get("error")
        )
    return result


@router.get("/jobs")
def jobs() -> dict[str, Any]:
    return {"jobs": listings.list_jobs_for_graduates()}


@router.get("/admin/listings/pending")
def pending(user: AuthDep) -> dict[str, Any]:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="admin only")
    return {"listings": listings.list_pending_for_admin()}


@router.get("/employer/listings")
def my_employer_listings(user: AuthDep) -> dict[str, Any]:
    if user.role != "employer":
        raise HTTPException(status_code=403, detail="employers only")
    return {"listings": listings.list_listings_for_employer(user.id)}


@router.post("/employer/listings")
def submit_listing(body: ListingBody, user: AuthDep) -> dict[str, Any]:
    result = listings.submit_listing(
        user.id,
        body.title,
        body.company,
        body.description,
        body.apply_mode,
        body.deadline,
        body.external_url,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


@router.post("/admin/listings/{listing_id}/publish")
def publish(listing_id: int, user: AuthDep) -> dict[str, Any]:
    result = listings.publish_listing(user.id, listing_id)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


@router.post("/admin/listings/{listing_id}/notify")
def notify(listing_id: int, user: AuthDep) -> dict[str, Any]:
    result = listings.notify_subscribers(user.id, listing_id)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


@router.post("/graduates/applications")
def apply(body: ApplyBody, user: AuthDep) -> dict[str, Any]:
    result = applications.apply(
        user.id, body.listing_id, body.cover_letter, body.resume_text
    )
    if not result.get("ok"):
        raise HTTPException(
            status_code=result.get("status_code", 400), detail=result.get("error")
        )
    return result


@router.get("/graduates/applications")
def my_apps(user: AuthDep) -> dict[str, Any]:
    return {"applications": applications.my_applications(user.id)}


@router.get("/listings/{listing_id}/applicants")
def applicants(listing_id: int, user: AuthDep) -> dict[str, Any]:
    result = applications.listing_applicants(user.id, listing_id)
    if not result.get("ok"):
        raise HTTPException(
            status_code=result.get("status_code", 403), detail=result.get("error")
        )
    return result


@router.get("/admin/listings/{listing_id}/export", response_model=None)
def export(listing_id: int, user: AuthDep, format: str = "json") -> dict[str, Any] | Response:
    """Applicant package for a listing.

    JSON by default (the starter's response shape, kept for the regression tests).
    ?format=csv returns the same rows as a CSV download for the admin dashboard.
    """
    result = applications.export_applicants(user.id, listing_id)
    if not result.get("ok"):
        raise HTTPException(
            status_code=result.get("status_code", 403), detail=result.get("error")
        )

    if format != "csv":
        return result

    output = io.StringIO(newline="")
    fieldnames = [
        "id",
        "listing_id",
        "graduate_id",
        "cover_letter",
        "resume_text",
        "state_name",
        "status",
    ]

    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(
        {key: csv_safe(value) for key, value in row.items()}
        for row in result["package"]
    )

    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="applicants-{listing_id}.csv"'
        },
    )


@router.post("/applications/{application_id}/transition")
def transition(application_id: int, body: TransitionBody, user: AuthDep) -> dict[str, Any]:
    result = applications.transition_application(
        user.id, application_id, body.action
    )
    if not result.get("ok"):
        raise HTTPException(
            status_code=result.get("status_code", 400), detail=result.get("error")
        )
    return result
