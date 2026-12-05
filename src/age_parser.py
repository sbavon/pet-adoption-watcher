"""Parse shelter age strings into numeric months."""

from __future__ import annotations

import re
from typing import Optional

_AGE_TOKEN_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(years?|yrs?|y|months?|mos?|mo|weeks?|wks?|w|days?|d)\b",
    re.IGNORECASE,
)


def parse_age_months(text: str | None) -> Optional[float]:
    """Convert human-readable age text (e.g. '7 months old', '1 year, 2 months', '8 weeks') to months.

    Returns None if no recognizable age units are found.
    """
    if not text:
        return None

    total_months = 0.0
    matched = False

    for value_str, unit in _AGE_TOKEN_RE.findall(text):
        val = float(value_str)
        u = unit.lower()
        if u.startswith("y"):
            total_months += val * 12.0
            matched = True
        elif u.startswith("m"):
            total_months += val
            matched = True
        elif u.startswith("w"):
            total_months += val / 4.345
            matched = True
        elif u.startswith("d"):
            total_months += val / 30.4375
            matched = True

    if not matched:
        return None
    return round(total_months, 2)
