"""Pure formatters for the advisor pages. No page writes, no network.

The browser copy of the ordinal rule is ORD_JS. advisor.py injects that
function; tests_advisor_format.py checks it against the same cases.
"""
from __future__ import annotations

import re

# Suffix only. 1st, 2nd, 3rd, 4th, 11th, 12th, 13th, 21st, 22nd, 23rd, 111th.
ORD_JS = (
    "function aqOrd(n){n=Math.round(Number(n));if(!isFinite(n))return'';"
    "var a=Math.abs(n)%100;if(a>=11&&a<=13)return'th';"
    "var b=a%10;return b===1?'st':b===2?'nd':b===3?'rd':'th';}"
)

_XAW_NAME = re.compile(r"AQI-RN-(\d{4})-XAW-(\d+)\.pdf$", re.I)
_YEAR = re.compile(r"(?:19|20)\d{2}")


def ordinal_suffix(n) -> str:
    n = int(n)
    a = abs(n) % 100
    if 11 <= a <= 13:
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(a % 10, "th")


def ordinal(n) -> str:
    n = int(n)
    return f"{n}{ordinal_suffix(n)}"


def signed_pct(v, digits: int = 1) -> str:
    """One sign. 3.8 -> '+3.8%', -3.8 -> '-3.8%'. Never '+-3.8%'."""
    return f"{float(v):+.{int(digits)}f}%"


def ma_phrase(v, digits: int = 1) -> str:
    """Distance from a moving average in words: '3.8% below', '1.2% above', 'flat with'."""
    v = float(v)
    if abs(v) < 0.05:
        return "flat with"
    word = "above" if v > 0 else "below"
    return f"{abs(v):.{int(digits)}f}% {word}"


def xaw_year(asof, default=None):
    m = _YEAR.search(asof or "")
    if m:
        return int(m.group(0))
    return default


def xaw_pdf_for_issue(names, issue, year):
    """Filename whose XAW number is this issue, preferring the matching year.

    A file with a different issue number is a different note and is not returned.
    """
    if issue is None or year is None:
        return None
    want = int(issue)
    year = int(year)
    hits = []
    for name in names:
        base = str(name).replace("\\", "/").split("/")[-1]
        m = _XAW_NAME.search(base)
        if not m or int(m.group(2)) != want:
            continue
        hits.append((0 if int(m.group(1)) == year else 1, base))
    if not hits:
        return None
    hits.sort()
    return hits[0][1]


def breadth_phrase(above21, above200, direction: str) -> str:
    """Breadth in one word for a sentence: "weak" only when under half the names hold
    both their 21-day and 200-day averages; otherwise the direction already on the page."""
    if above21 is not None and above200 is not None and above21 < 50 and above200 < 50:
        return "weak"
    return direction
