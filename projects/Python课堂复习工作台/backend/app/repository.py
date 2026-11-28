from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.config import OWNER
from app.errors import AppError

CHINA_TIME = timezone(timedelta(hours=8))


def local_now() -> datetime:
    return datetime.now(CHINA_TIME)


def timestamp() -> str:
    return local_now().isoformat(timespec="seconds")


def owned(model):
    return select(model).where(model.owner_id == OWNER)


def required(session, model, row_id):
    result = session.scalar(owned(model).where(model.id == row_id))
    if result is None:
        raise AppError(404, "not_found")
    return result
