"""Formatting helpers shared by the three surfaces."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timedelta

SPARK = " ▁▂▃▄▅▆▇█"
HEAT_LEVELS = 5


def fmt_int(value: int) -> str:
    return f"{value:,}"


def fmt_pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def fmt_day(value: date | None) -> str:
    return value.isoformat() if value else "-"


def fmt_stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M %Z").strip()


def heat_level(count: int) -> int:
    if count <= 0:
        return 0
    if count < 3:
        return 1
    if count < 6:
        return 2
    if count < 10:
        return 3
    return 4


def sparkline(days: dict[date, int], today: date, length: int = 30) -> str:
    """A 30 day bar of commit volume, empty days left blank."""
    counts = [days.get(today - timedelta(days=offset), 0) for offset in range(length - 1, -1, -1)]
    peak = max(counts) if counts else 0
    if peak <= 0:
        return " " * length
    bars = []
    for count in counts:
        if count <= 0:
            bars.append(" ")
            continue
        level = 1 + round((count / peak) * (len(SPARK) - 2))
        bars.append(SPARK[min(len(SPARK) - 1, level)])
    return "".join(bars)


def heatmap_weeks(days: dict[date, int], today: date, weeks: int = 53) -> list[list[tuple[date, int]]]:
    """Columns of seven days, Sunday first, ending with the week of *today*."""
    start = today - timedelta(days=(weeks - 1) * 7)
    start -= timedelta(days=(start.weekday() + 1) % 7)
    columns: list[list[tuple[date, int]]] = []
    for week in range(weeks):
        column = []
        for offset in range(7):
            day = start + timedelta(days=week * 7 + offset)
            column.append((day, days.get(day, 0)))
        columns.append(column)
    return columns


def month_labels(columns: Sequence[Sequence[tuple[date, int]]]) -> list[tuple[int, str]]:
    labels: list[tuple[int, str]] = []
    seen = None
    for index, column in enumerate(columns):
        month = column[0][0].strftime("%b")
        if month != seen:
            labels.append((index, month))
            seen = month
    return labels
