"""Helpers for resolving local wall-clock timestamps."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from zoneinfo import ZoneInfo


def resolve_local_datetime(
    local_datetime: datetime, timezone: ZoneInfo
) -> tuple[datetime | None, bool]:
    """Resolve a naive local datetime, marking ambiguity without guessing a fold."""
    if local_datetime.tzinfo is not None:
        raise ValueError("Expected a naive local datetime")

    fold_zero = local_datetime.replace(tzinfo=timezone, fold=0)
    fold_one = local_datetime.replace(tzinfo=timezone, fold=1)
    is_nonexistent = all(
        candidate.astimezone(UTC).astimezone(timezone).replace(tzinfo=None)
        != local_datetime
        for candidate in (fold_zero, fold_one)
    )
    if is_nonexistent:
        return None, False
    if fold_zero.utcoffset() != fold_one.utcoffset():
        return None, True
    return fold_zero, False


def resolve_interval_start_from_end_label(
    interval_date: date, raw_time: str, timezone: ZoneInfo
) -> tuple[datetime | None, bool]:
    """Resolve the start of an hourly interval labelled by its local end."""
    if raw_time == "24:00":
        local_end = datetime.combine(interval_date + timedelta(days=1), time.min)
    else:
        try:
            parsed_time = time.fromisoformat(raw_time)
        except ValueError:
            raise ValueError("Invalid local interval-end time") from None
        if (
            parsed_time.tzinfo is not None
            or parsed_time.minute != 0
            or parsed_time.second != 0
            or parsed_time.microsecond != 0
        ):
            raise ValueError("Invalid local interval-end time")
        if parsed_time.hour == 0:
            local_end = datetime.combine(
                interval_date + timedelta(days=1), time.min
            )
        elif 1 <= parsed_time.hour <= 23:
            local_end = datetime.combine(interval_date, parsed_time)
        else:
            raise ValueError("Invalid local interval-end time")

    end_timestamp, is_ambiguous = resolve_local_datetime(local_end, timezone)
    if end_timestamp is None:
        return None, is_ambiguous
    start_utc = end_timestamp.astimezone(UTC) - timedelta(hours=1)
    return start_utc.astimezone(timezone), False
