from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, verify_password
from app.models import User


class InvalidCredentialsError(Exception):
    pass


class InactiveUserError(Exception):
    pass


def authenticate_user(
    session: Session,
    email: str,
    password: str,
) -> tuple[User, str]:
    user = session.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(password, user.password_hash):
        raise InvalidCredentialsError
    if not user.is_active:
        raise InactiveUserError

    return user, create_access_token(user.id)
