"""Timezone and date window helpers."""

from __future__ import annotations

import calendar
import re
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
_MONTH_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


def utc_now() -> datetime:
    return datetime.now(UTC)


def shanghai_now() -> datetime:
    return datetime.now(SHANGHAI_TZ)


def month_window(month: str) -> tuple[date, date]:
    """Convert 'YYYY-MM' into inclusive (window_start, window_end) dates."""
    match = _MONTH_RE.match(month.strip())
    if not match:
        raise ValueError(f"Invalid month format {month!r}; expected YYYY-MM.")
    year = int(match.group(1))
    mon = int(match.group(2))
    last_day = calendar.monthrange(year, mon)[1]
    return date(year, mon, 1), date(year, mon, last_day)
