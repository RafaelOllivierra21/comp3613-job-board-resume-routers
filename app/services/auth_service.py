from app.repositories.user import UserRepository
from app.utilities.security import encrypt_password, verify_password, create_access_token
from app.schemas.user import RegularUserCreate
from typing import Optional

class AuthService:
    def __init__(self, user_repo: UserRepository):
        self.user_repo = user_repo

    def authenticate_user(self, username: str, password: str) -> Optional[str]:
        user = self.user_repo.get_by_username(username)
        if not user or not verify_password(plaintext_password=password, encrypted_password=user.password):
            return None
        access_token = create_access_token(data={"sub": f"{user.id}", "role": user.role})
        return access_token

    # Roles a person may pick for themselves on the register page. Admin is never self-selected.
    SELF_SERVICE_ROLES = {"graduate", "employer"}
    GRADUATE_PROGRAMMES = {"DCIT", "OTHER"}

    def register_user(self, username: str, email: str, password: str,
                      role: str | None = None, programme: str | None = None):
        """Create an account.

        Without a role this behaves exactly like the starter (role "regular_user").
        With role graduate or employer the account can use the job board straight away.
        Graduates must also give a programme, which decides whether they may apply (AC 8).
        """
        fields = {"username": username, "email": email, "password": encrypt_password(password)}
        if role:
            if role not in self.SELF_SERVICE_ROLES:
                raise ValueError("role must be graduate or employer")
            fields["role"] = role
            if role == "graduate":
                if programme not in self.GRADUATE_PROGRAMMES:
                    raise ValueError("graduates must choose a programme")
                fields["programme"] = programme
        new_user = RegularUserCreate(**fields)
        return self.user_repo.create(new_user)
