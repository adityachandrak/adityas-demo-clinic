"""Opening hours and 30-minute slots, in India time."""

from datetime import date, datetime, timedelta

from db import IST

STEP = timedelta(minutes=30)
SESSIONS = ((10, 14), (17, 21))  # Monday to Saturday
DAYS_AHEAD = 60


def openings(day: date, minutes: int) -> list[datetime]:
    """Every start time that fits a treatment inside one session."""
    if day.weekday() == 6:
        return []
    starts = []
    for opens, closes in SESSIONS:
        start = datetime(day.year, day.month, day.day, opens, tzinfo=IST)
        end = start.replace(hour=closes)
        while start + timedelta(minutes=minutes) <= end:
            starts.append(start)
            start += STEP
    return starts


def lock_keys(doctor_id: str, start: datetime, minutes: int) -> list[tuple[str, str]]:
    local = start.astimezone(IST)
    times = [local + STEP * i for i in range(minutes // 30)]
    return [(f"DOCTOR#{doctor_id}#{t.date()}", f"SLOT#{t:%H:%M}") for t in times]
