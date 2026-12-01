from fastapi import HTTPException, status
from app.dependencies import AuthDep, SessionDep
from . import api_router
from app.services.user_service import UserService
from app.repositories.user import UserRepository
from app.schemas import UserResponse


# API endpoint for listing users (admin only).
# AuthDep raises 401 when there is no valid login; a non-admin gets 403.
@api_router.get("/users", response_model=list[UserResponse])
async def list_users(user: AuthDep, db: SessionDep):
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="admin only")
    user_repo = UserRepository(db)
    user_service = UserService(user_repo)
    return user_service.get_all_users()
