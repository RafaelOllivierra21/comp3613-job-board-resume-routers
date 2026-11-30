from fastapi import APIRouter, HTTPException, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi import status
from app.dependencies.session import SessionDep
from app.dependencies.auth import AuthDep, IsUserLoggedIn, get_current_user, is_admin
from . import router, templates


@router.get("/app", response_class=HTMLResponse)
async def user_home_view(
    request: Request,
    user: AuthDep,
    db:SessionDep
):
    if user.role == "graduate":
        return templates.TemplateResponse(
            request=request,
            name="graduate_home.html",
            context={"user": user},
        )
    if user.role == "employer":
        return templates.TemplateResponse(
            request=request,
            name="employer_home.html",
            context={"user": user},
        )
    if user.role == "admin":
        return RedirectResponse(url="/admin", status_code=status.HTTP_303_SEE_OTHER)

    return templates.TemplateResponse(
        request=request,
        name="app.html",
        context={
            "user": user
        },
    )