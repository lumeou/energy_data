"""Helpers for resolving local wall-clock timestamps."""

from __future__ import annotations

from datetime import UTC, datetime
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
