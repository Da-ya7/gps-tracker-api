from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import User


def get_user_by_email(session: Session, email: str) -> User | None:
    normalized_email = email.strip().lower()
    return session.scalar(
        select(User).where(func.lower(User.email) == normalized_email)
    )


def create_user(session: Session, user: User) -> None:
    session.add(user)
    session.flush()
