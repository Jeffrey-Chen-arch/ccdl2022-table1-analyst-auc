"""Firm-specific analyst forecast windows (paper §4.2.3).

formation_date = fiscal-year-end + 3 calendar months.
Forecasts are taken in the month FOLLOWING formation. The primary rule is a rolling
one-calendar-month window with EXCLUSIVE start (formation+1 day .. formation+1 month).
For December fiscal-year-end firms this reproduces April 1-30; for other FYEs it is
firm-specific (NOT a fixed April window).
"""
from __future__ import annotations

import pandas as pd
from pandas.tseries.offsets import DateOffset, MonthBegin, MonthEnd


def formation_date(base_period_end: pd.Series, months: int = 3) -> pd.Series:
    return base_period_end + DateOffset(months=months)


def window_primary(formation: pd.Series):
    """rolling_one_calendar_month_after_formation_exclusive_start"""
    start = formation + pd.Timedelta(days=1)
    end = formation + DateOffset(months=1)
    return start, end


def window_inclusive_start(formation: pd.Series):
    return formation, formation + DateOffset(months=1)


def window_calendar_month_after(formation: pd.Series):
    start = formation + MonthBegin(1)
    return start, start + MonthEnd(0)


def window_rolling_30d(formation: pd.Series):
    return formation + pd.Timedelta(days=1), formation + pd.Timedelta(days=30)


WINDOW_RULES = {
    "rolling_one_calendar_month_after_formation_exclusive_start": window_primary,
    "rolling_one_calendar_month_after_formation_inclusive_start": window_inclusive_start,
    "calendar_month_after_formation": window_calendar_month_after,
    "rolling_30_days_after_formation": window_rolling_30d,
}
