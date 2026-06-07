"""Identifier-linking helpers: chunked IN queries and date-validity selection.

Main route: SEC cik (10-digit) -> Compustat gvkey -> CRSP permno (CCM, valid at formation)
            -> IBES ticker (IBES-CRSP link, valid at formation, lowest score).
"""
from __future__ import annotations

import pandas as pd

from . import wrds_utils as w


def in_literal(values, is_str: bool) -> str:
    """Build a SQL IN-list literal from validated values (ints or digit-strings)."""
    out = []
    for v in values:
        if v is None or (isinstance(v, float) and pd.isna(v)):
            continue
        if is_str:
            s = str(v).strip()
            if not s.isdigit():
                continue
            out.append(f"'{s}'")
        else:
            out.append(str(int(v)))
    return ",".join(out)


def fetch_in_chunks(sql_template: str, values, is_str: bool, chunk: int = 2000) -> pd.DataFrame:
    """Run `sql_template` (must contain '{vals}') over chunked IN-lists; concat results."""
    vals = list(dict.fromkeys(values))  # de-dupe, keep order
    frames = []
    for i in range(0, len(vals), chunk):
        lit = in_literal(vals[i:i + chunk], is_str)
        if not lit:
            continue
        frames.append(w.read_sql(sql_template.format(vals=lit)))
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def valid_on(date_series_lo, date_series_hi, when) -> pd.Series:
    """True where lo <= when <= hi, treating missing hi as open-ended (still valid)."""
    lo_ok = date_series_lo.isna() | (date_series_lo <= when)
    hi_ok = date_series_hi.isna() | (date_series_hi >= when)
    return lo_ok & hi_ok
