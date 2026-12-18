from __future__ import annotations
from datetime import datetime
from app.config import settings


def to_local(ts: str | datetime) -> datetime:
    d = datetime.fromisoformat(ts) if isinstance(ts, str) else ts
    return d.astimezone(settings.tz)


def hhmm(ts: str | datetime) -> str:
    return to_local(ts).strftime("%H:%M")
