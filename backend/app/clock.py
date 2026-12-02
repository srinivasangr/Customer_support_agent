from datetime import datetime, timezone

from app.settings import settings


def parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


# With a demo clock, time starts at the demo date when the server starts and then moves normally.
_offset = parse(settings.demo_clock) - datetime.now(timezone.utc) if settings.demo_clock else None


def now() -> datetime:
    real = datetime.now(timezone.utc)
    return real + _offset if _offset is not None else real


def iso(moment: datetime | None = None) -> str:
    return (moment or now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def long_date(moment: datetime) -> str:
    return f"{moment:%A, %B} {moment.day}, {moment.year}"
