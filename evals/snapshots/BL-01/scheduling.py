"""Appointment scheduling rules."""

from collections.abc import Iterable
from datetime import datetime

from app.models import Appointment


def overlaps(start: datetime, end: datetime, existing: Appointment) -> bool:
    """Return True if [start, end) collides with an existing appointment."""
    return existing.start_time <= end and start <= existing.end_time


def find_conflict(
    start: datetime, end: datetime, existing: Iterable[Appointment]
) -> Appointment | None:
    for appt in existing:
        if appt.status != "cancelled" and overlaps(start, end, appt):
            return appt
    return None
