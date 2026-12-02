from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password, verify_password
from app.models import User
from app.repositories.user_repository import create_user, get_user_by_email

_DUMMY_PASSWORD_HASH = hash_password("invalid-login-timing-sentinel")


class InvalidCredentialsError(Exception):
    pass


class InactiveUserError(Exception):
    pass


class EmailAlreadyRegisteredError(Exception):
    pass


def authenticate_user(
    session: Session,
    email: str,
    password: str,
) -> tuple[User, str]:
    user = get_user_by_email(session, email.strip().lower())
    if user is None:
        verify_password(password, _DUMMY_PASSWORD_HASH)
        raise InvalidCredentialsError
    if not verify_password(password, user.password_hash):
        raise InvalidCredentialsError
    if not user.is_active:
        raise InactiveUserError

    return user, create_access_token(user.id)


def register_user(
    session: Session,
    name: str,
    email: str,
    password: str,
) -> str:
    normalized_email = email.strip().lower()
    if get_user_by_email(session, normalized_email) is not None:
        raise EmailAlreadyRegisteredError

    user = User(
        name=name.strip(),
        email=normalized_email,
        password_hash=hash_password(password),
        is_active=True,
    )
    try:
        create_user(session, user)
        session.commit()
    except IntegrityError:
        session.rollback()
        if get_user_by_email(session, normalized_email) is not None:
            raise EmailAlreadyRegisteredError from None
        raise
    return create_access_token(user.id)
