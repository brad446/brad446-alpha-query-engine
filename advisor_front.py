"""Public front page for AlphaQuery for Advisors (web/for_advisors.html).

advisor.py calls build() on every run. Nothing is written until BOTH gates below are set,
because every research deploy publishes the whole web/ folder.

Preview without publishing:  python advisor_front.py > preview.html
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

# Where "Book a walkthrough" goes: the full https:// address of the booking calendar.
BOOKING_URL = ""
# Set True only after the CCO approves the trading-separation and footer disclosure wording.
DISCLOSURES_APPROVED = False

PAGE = "for_advisors.html"
TEMPLATE = Path(__file__).resolve().parent / "advisor_front.template.html"
DRAFT_BAR = '<div class="draft">Draft for review. Not live. Disclosure wording is pending compliance approval.</div>'


def valid_booking_url(url: str) -> bool:
    p = urlsplit(url.strip())
    return p.scheme == "https" and "." in p.netloc


def render(url: str, draft: bool = False) -> str:
    href = html.escape(url.strip(), quote=True) if url else "#walkthrough"
    note = "<p class=\"note\">Booking link to be added.</p>" if draft and not url else ""
    return (TEMPLATE.read_text(encoding="utf-8")
            .replace("{{DRAFT_BAR}}", DRAFT_BAR if draft else "")
            .replace("{{BOOKING_NOTE}}", note)
            .replace("{{BOOKING_URL}}", href))


def sample_episodes(page: str) -> list[int]:
    """The 12-month returns drawn in the sample study's chart."""
    row = re.search(r"const eps=(\[\[.*?\]\]);", page).group(1)
    return [int(v) for v in re.findall(r",(-?\d+)\]", row)]


def build(web: Path, url: str | None = None, approved: bool | None = None) -> Path | None:
    url = BOOKING_URL if url is None else url
    approved = DISCLOSURES_APPROVED if approved is None else approved
    out = Path(web) / PAGE
    if not (approved and valid_booking_url(url)):
        out.unlink(missing_ok=True)
        return None
    out.write_text(render(url), encoding="utf-8")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(render(BOOKING_URL, draft=True))
