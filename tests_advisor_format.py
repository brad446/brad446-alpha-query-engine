"""Ordinals, signed percents, and the Factor Weekly PDF issue must agree.

    python tests_advisor_format.py
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from advisor_format import (
    ORD_JS, ma_phrase, ordinal, ordinal_suffix, signed_pct, xaw_pdf_for_issue, xaw_year,
)

ROOT = Path(__file__).resolve().parent


def test_ordinals():
    expect = {
        1: "1st", 2: "2nd", 3: "3rd", 4: "4th",
        11: "11th", 12: "12th", 13: "13th",
        21: "21st", 22: "22nd", 23: "23rd",
        101: "101st", 111: "111th", 112: "112th", 113: "113th",
    }
    for n, word in expect.items():
        assert ordinal(n) == word, (n, ordinal(n), word)
        assert ordinal_suffix(n) == word[len(str(n)):]


def test_signed_pct_has_one_sign():
    assert signed_pct(-3.8) == "-3.8%"
    assert signed_pct(3.8) == "+3.8%"
    assert signed_pct(0) == "+0.0%"
    assert "+-" not in signed_pct(-3.8)
    assert ma_phrase(-3.8) == "3.8% below"
    assert ma_phrase(3.8) == "3.8% above"
    assert ma_phrase(0.0) == "flat with"
    # The sentence reads "sits 3.8% below its 200-day", not "-3.8% its 200-day".
    sentence = f"The S&P sits {ma_phrase(-3.8)} its 200-day"
    assert sentence == "The S&P sits 3.8% below its 200-day"


def test_xaw_pdf_matches_the_header_issue():
    names = [
        "AQI-RN-2026-XAW-37.pdf",
        "AQI-RN-2025-XAW-50.pdf",
        "AQI-RN-2026-XAW-50.pdf",
        "notes/AQI-RN-2026-XAW-50-draft.pdf",
    ]
    # Issue 50 must not link the older Issue 37 file.
    assert xaw_pdf_for_issue(names, 50, 2026) == "AQI-RN-2026-XAW-50.pdf"
    assert xaw_pdf_for_issue(["AQI-RN-2026-XAW-37.pdf"], 50, 2026) is None
    assert xaw_pdf_for_issue(names, 37, 2026) == "AQI-RN-2026-XAW-37.pdf"
    assert xaw_year("12 December 2026") == 2026
    assert xaw_year("December 12, 2026 · 4:15 PM ET") == 2026
    assert xaw_year("") is None


def test_js_ordinal_matches_python():
    cases = [1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 101, 111, 112, 113]
    body = ORD_JS + "\nconst cases=" + str(cases) + ";\n" + r"""
for (const n of cases) {
  const got = String(n) + aqOrd(n);
  console.log(n + ' ' + got);
}
"""
    ran = subprocess.run(["node", "-e", body], capture_output=True, text=True, check=True)
    got = {}
    for line in ran.stdout.splitlines():
        n, word = line.split()
        got[int(n)] = word
    for n in cases:
        assert got[n] == ordinal(n), (n, got[n], ordinal(n))


def test_advisor_pages_do_not_ship_the_old_glitches():
    src = (ROOT / "advisor.py").read_text(encoding="utf-8")
    assert "illustrative of the product format" not in src
    assert "<span>th</span>" not in src
    assert "+'th percentile'" not in src
    assert "+'th-pctile'" not in src
    assert '"+%.1f%%" % d200' not in src
    assert "'+%.1f%%' % d200" not in src
    assert "aqOrd" in src
    assert 'class="asof"' in src
    assert 'class="navbtn"' in src
    # The recorder is not linked from the public daily note.
    daily = src.split("#  THE DAILY NOTE", 1)[1].split("# ── Factors", 1)[0]
    assert "advisor_record.html" not in daily.split("record_body", 1)[0]
    pairs = (ROOT / "pairs_study.py").read_text(encoding="utf-8")
    assert "pctile+'th" not in pairs and 'pctile+"th' not in pairs


if __name__ == "__main__":
    test_ordinals()
    test_signed_pct_has_one_sign()
    test_xaw_pdf_matches_the_header_issue()
    test_js_ordinal_matches_python()
    test_advisor_pages_do_not_ship_the_old_glitches()
    print("tests_advisor_format: ok")
