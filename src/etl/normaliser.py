"""Field normalisation utilities for the Nifty 100 ETL pipeline.

Handles two recurring messy fields across the raw Excel sources:
  * year / period labels (profitandloss, balancesheet, cashflow, documents)
  * company ticker ids (all tables, FK to companies.id)

Both functions are pure and side-effect free so they can be unit tested
in isolation from any file I/O.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Optional, Union

import pandas as pd

_MONTHS = {
    "jan": "01",
    "january": "01",
    "feb": "02",
    "february": "02",
    "mar": "03",
    "march": "03",
    "apr": "04",
    "april": "04",
    "may": "05",
    "jun": "06",
    "june": "06",
    "jul": "07",
    "july": "07",
    "aug": "08",
    "august": "08",
    "sep": "09",
    "sept": "09",
    "september": "09",
    "oct": "10",
    "october": "10",
    "nov": "11",
    "november": "11",
    "dec": "12",
    "december": "12",
}

# Special non-date labels seen in the raw `year` column that are not
# parse errors, but are not a single fiscal year either. We keep them as
# a recognisable sentinel string rather than silently dropping the row,
# so downstream code can decide whether to exclude them from CAGR/annual
# calculations without treating them as a hard load failure.
_SENTINEL_LABELS = {"TTM"}

YEAR_RE = re.compile(r"^(\d{4})-(\d{2})$")
FY_RE = re.compile(r"^FY\s?(\d{2,4})$", re.IGNORECASE)
MONTH_YEAR_RE = re.compile(r"^([A-Za-z]{3,9})[\s\-]?(\d{2,4})\b")
BARE_YEAR_RE = re.compile(r"(19|20)\d{2}")


def _year_to_2digit_or_4digit(token: str) -> Optional[int]:
    """Convert a 2- or 4-digit year token to a 4-digit int, or None."""
    if len(token) == 2:
        # NSE/Screener.in convention: 00-79 -> 2000-2079, 80-99 -> 1980-1999
        n = int(token)
        return 2000 + n if n < 80 else 1900 + n
    if len(token) == 4:
        return int(token)
    return None


def normalize_year(
    raw: Union[str, int, float, dt.date, dt.datetime, pd.Timestamp, None],
) -> Optional[str]:
    """Normalise a raw year/period value to 'YYYY-MM' format.

    Handles, in order:
      - null / NaN                                   -> None
      - datetime / date / pandas.Timestamp objects    -> 'YYYY-MM' from the value
      - plain int/float year (e.g. 2023, 2024.5)      -> 'YYYY-03' (assume Mar FY close)
      - already-normalised 'YYYY-MM' strings          -> passthrough
      - 'Mar-23', 'Mar 23', 'March-2023', 'Dec-22'     -> 'YYYY-MM'
      - 'FY23' / 'FY2023'                              -> 'YYYY-03'
      - 'Mar 2023 15', 'Mar 2016 9m' (trailing junk)   -> month + first 4-digit year found
      - 'TTM' (trailing twelve months)                 -> 'TTM' sentinel (not a parse error)
      - anything else unparseable                      -> None (caller logs as PARSE_ERROR)

    Returns:
        str: 'YYYY-MM', or the literal sentinel 'TTM', or None if unparseable.
    """
    if raw is None:
        return None
    if isinstance(raw, float) and pd.isna(raw):
        return None

    # datetime-like objects (pandas reads many Excel date cells this way)
    if isinstance(raw, (pd.Timestamp, dt.datetime, dt.date)):
        return f"{raw.year:04d}-{raw.month:02d}"

    # plain numeric year, e.g. 2023 or a stray 2024.5
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        year_int = int(raw)
        if 1990 <= year_int <= 2035:
            return f"{year_int:04d}-03"
        return None

    s = str(raw).strip()
    if not s:
        return None

    # sentinel labels (TTM etc.) - not an error, just not a single FY
    if s.upper() in _SENTINEL_LABELS:
        return s.upper()

    # already normalised
    m = YEAR_RE.match(s)
    if m:
        return s

    # FY23 / FY 2023
    m = FY_RE.match(s)
    if m:
        year = _year_to_2digit_or_4digit(m.group(1))
        if year:
            return f"{year:04d}-03"

    # Mon-YY / Mon YY / Month-YYYY / Mon-YYYY  (also matches the leading
    # part of 'Mar 2023 15' and 'Mar 2016 9m', which is intentional -
    # we take the month + year and ignore the trailing junk token)
    m = MONTH_YEAR_RE.match(s)
    if m:
        month_token = m.group(1).lower()
        year_token = m.group(2)
        month = _MONTHS.get(month_token)
        if month:
            year = _year_to_2digit_or_4digit(year_token)
            if year:
                return f"{year:04d}-{month}"

    # last resort: any bare 4-digit 19xx/20xx year anywhere in the string
    m = BARE_YEAR_RE.search(s)
    if m:
        return f"{int(m.group(0)):04d}-03"

    return None  # PARSE_ERROR - caller is responsible for logging raw value


def normalize_ticker(raw: Union[str, None]) -> Optional[str]:
    """Normalise a company ticker to the canonical form used as FK/PK.

    Rules:
      - strip whitespace on both sides
      - upper-case
      - preserve hyphens and ampersands (valid in real NSE tickers, e.g.
        'BAJAJ-AUTO', 'M&M')
      - reject (return None) if null, empty after stripping, or outside
        the 2-12 character length band expected for NSE tickers

    Returns:
        str: normalised ticker, or None if the value should be rejected.
    """
    if raw is None:
        return None
    if isinstance(raw, float) and pd.isna(raw):
        return None

    s = str(raw).strip().upper()
    if not s or s == "NAN":
        return None
    if not (2 <= len(s) <= 12):
        return None
    return s
