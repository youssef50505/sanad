"""Rendering: one report, three surfaces (terminal, JSON and the HTML dashboard).

The surfaces live in their own modules so a change to the dashboard styles cannot
break the terminal table, and so each one can be tested on its own.
"""

from __future__ import annotations

from .format import (
    HEAT_LEVELS,
    SPARK,
    fmt_day,
    fmt_int,
    fmt_pct,
    fmt_stamp,
    heat_level,
    heatmap_weeks,
    month_labels,
    sparkline,
)
from .html import page
from .jsonreport import SCHEMA_VERSION, json_report
from .terminal import terminal_report

__all__ = [
    "HEAT_LEVELS",
    "SCHEMA_VERSION",
    "SPARK",
    "fmt_day",
    "fmt_int",
    "fmt_pct",
    "fmt_stamp",
    "heat_level",
    "heatmap_weeks",
    "json_report",
    "month_labels",
    "page",
    "sparkline",
    "terminal_report",
]
