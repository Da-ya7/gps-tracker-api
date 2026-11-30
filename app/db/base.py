from datetime import datetime, timezone

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def utc_now() -> datetime:
    """Return naive UTC for MySQL DATETIME columns, which do not store time zones."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
