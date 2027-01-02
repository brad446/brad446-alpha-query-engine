"""The public front page must not ship without a booking link and approved disclosures.

    python tests_advisor_front.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import advisor_front as F
from advisor_format import breadth_phrase

URL = "https://cal.example.com/alphaquery/walkthrough?month=1&len=30"


def test_build_is_held_until_both_gates_are_open():
    with tempfile.TemporaryDirectory() as d:
        web = Path(d)
        for url, ok in (("", True), (URL, False), ("http://cal.example.com/x", True), ("javascript:alert(1)", True)):
            page = web / F.PAGE
            page.write_text("stale", encoding="utf-8")
            assert F.build(web, url, ok) is None, (url, ok)
            assert not page.exists(), "a held build must also remove an earlier copy"
        out = F.build(web, URL, True)
        assert out == web / F.PAGE and out.exists()


def test_live_page_has_the_link_and_no_draft_marks():
    page = F.render(URL)
    assert page.count('href="https://cal.example.com/alphaquery/walkthrough?month=1&amp;len=30"') == 3
    assert "{{" not in page and "Draft for review" not in page and "claude" not in page.lower()
    assert "<form" not in page
    assert "trades for its own account" in page


def test_draft_says_it_is_a_draft():
    page = F.render("", draft=True)
    assert "Draft for review" in page and "{{" not in page


def test_sample_study_counts_match_its_bars():
    page = F.render(URL)
    eps = F.sample_episodes(page)
    assert len(eps) == 15
    assert sum(v > 0 for v in eps) == 10 and sum(v < 0 for v in eps) == 5
    assert max(eps) == 27 and min(eps) == -12


def test_breadth_is_weak_only_when_it_is():
    assert breadth_phrase(57, 64, "thinning") == "thinning"
    assert breadth_phrase(31, 38, "thinning") == "weak"
    assert breadth_phrase(55, 42, "broadening") == "broadening"
    assert breadth_phrase(None, None, "mixed") == "mixed"
    src = (Path(__file__).resolve().parent / "advisor.py").read_text(encoding="utf-8")
    assert "breadth is weak (<b>{_hb21s}" not in src


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
