"""The Daily Note index is built from editorials/, newest first.

    python tests_advisor_editorial.py
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from advisor_editorial import (
    EditorialError, article_body, daily_page_body, home_card, jump_card,
    load_editorials, publish_articles,
)

ROOT = Path(__file__).resolve().parent
BRAK = "AQI-ED-2026-BRAK-01"


def _write(root: Path, note_id: str, day: str, title: str, deck: str, body: str, fmt="markdown"):
    folder = root / note_id
    folder.mkdir(parents=True)
    (folder / "note.md").write_text(
        f"---\nid: {note_id}\ndate: {day}\ntitle: \"{title}\"\ndeck: \"{deck}\"\nformat: {fmt}\n---\n\n{body}\n",
        encoding="utf-8",
    )


def test_index_builds_newest_first():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        _write(root, "AQI-ED-2026-OLD-01", "2026-01-02", "Older title", "Older deck.", "A **bold** claim.")
        _write(root, "AQI-ED-2026-NEW-01", "2026-12-20", "Newer title", "Newer deck.", "The next note.")
        notes = load_editorials(root)
        assert [n.id for n in notes] == ["AQI-ED-2026-NEW-01", "AQI-ED-2026-OLD-01"]
        assert "<b>bold</b>" in notes[1].body_html
        page = daily_page_body(notes)
        assert page.find("Newer title") < page.find("Older title")
        assert "December 20, 2026" in page
        assert "January 2, 2026" in page
        assert "AQI-ED-2026-NEW-01" in page
        assert "Newer deck." in page
        assert f"{notes[0].minutes} min read" in page
        assert "advisor_ed_aqi-ed-2026-new-01.html" in page
        home = home_card(notes)
        assert "Newer title" in home and "Older title" not in home
        assert "Newer deck." in home and "AQI-ED-2026-NEW-01" in home
        assert jump_card(notes).count("Daily Note") == 1
    assert "Nothing is on file yet" in daily_page_body([])
    assert home_card([]) == ""
    assert jump_card([]) == ""


def test_brake_note_keeps_the_pdf_text():
    notes = load_editorials(ROOT / "editorials")
    assert notes and notes[0].id == BRAK
    note = notes[0]
    assert note.date == "2026-12-13"
    assert note.date_long == "December 13, 2026"
    assert note.title.startswith("Pop Quiz, Hotshot:")
    assert "1929 says he is right about the brake" in note.deck
    assert note.minutes >= 5
    assert note.images == tuple(f"exhibit-{i}.png" for i in range(1, 6))
    assert note.pdf == "AQI-ED-2026-BRAK-01.pdf"
    page = daily_page_body(notes)
    for bit in (note.title, note.deck, note.date_long, note.id, f"{note.minutes} min read"):
        assert bit in page, bit
    art = article_body(note)
    for bit in (
        "4.00–4.25%", "20–23%", "4–5%", "4–4.25%", "2004–06", "1914–1941",
        "2026–27", "1927–29", "3½%", "4½%", "7½%", "8½%", "4.2×", "4.8×",
        "24.9 ÷ 6.0", "22 ÷ 4.625", "Aug-1921", "end-2027",
        "SITUATION", "COMPLICATION", "QUESTION", "ANSWER",
        "Now what?", "the friend's path", "Download PDF",
        "Exhibit 1 · Engine vs. brake, then and now",
        "Exhibit 5 · The 2027 dots lean hawkish",
        "AlphaQuery Intelligence · AQI-ED-2026-BRAK-01 · For informational and educational purposes only; not investment advice.",
        "Excerpt from a private call; the speaker is not identified. All exhibits are AQI's own, built from the sources noted under each.",
        "In <i>Speed</i>, the bus can't slow down",
    ):
        assert bit in art, bit
    assert "4.00-4.25%" not in art
    assert "2004-06" not in art
    assert "1914-1941" not in art
    assert "2026-27" not in art
    for i in range(1, 6):
        assert f'src="editorials/{BRAK}/exhibit-{i}.png"' in art
    assert f'href="editorials/{BRAK}/{note.pdf}"' in art
    assert "advisor_record" not in art
    assert "advisor_record" not in page


def test_a_broken_folder_is_refused():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        folder = root / "AQI-ED-2026-BAD-01"
        folder.mkdir()
        (folder / "note.md").write_text(
            "---\nid: AQI-ED-2026-BAD-01\ndate: 2026-12-01\ntitle: \"T\"\ndeck: \"D\"\n---\n\n"
            '<img src="exhibit-1.png" alt="missing">\n',
            encoding="utf-8",
        )
        try:
            load_editorials(root)
        except EditorialError as e:
            assert "exhibit-1.png" in str(e)
        else:
            raise AssertionError("missing exhibit should fail the build")


def test_publish_copies_the_pdf_and_exhibits():
    notes = load_editorials(ROOT / "editorials")

    def chrome(active, title, body, sub="", asof=None):
        assert active == "daily"
        assert "Pop Quiz, Hotshot" in title
        return f"<!DOCTYPE html><html><head><title>{title}</title></head><body>{body}</body></html>"

    with tempfile.TemporaryDirectory() as d:
        web = Path(d)
        publish_articles(web, chrome, notes)
        page = (web / notes[0].filename).read_text(encoding="utf-8")
        assert "4.00–4.25%" in page
        for i in range(1, 6):
            assert (web / "editorials" / BRAK / f"exhibit-{i}.png").is_file()
        pdf = web / "editorials" / BRAK / notes[0].pdf
        assert pdf.is_file() and pdf.stat().st_size > 1000


def test_articles_stay_public_and_the_recorder_stays_desk_only():
    """Same rule as PR #7: advisor pages are public; advisor_record is the desk page."""
    script = r"""
import { accessFor, isDeskPage, isInternalPage } from "./web/desk_gate.js";
import assert from "node:assert/strict";
const pub = [
  "/advisor_daily.html",
  "/advisor_ed_aqi-ed-2026-brak-01.html",
  "/editorials/AQI-ED-2026-BRAK-01/AQI-ED-2026-BRAK-01.pdf",
  "/editorials/AQI-ED-2026-BRAK-01/exhibit-1.png",
  "/advisor.html",
];
for (const p of pub) {
  assert.equal(accessFor(p), "public", p);
  assert.equal(isDeskPage(p), false, p);
  assert.equal(isInternalPage(p), false, p);
}
assert.equal(accessFor("/advisor_record.html"), "desk");
assert.equal(accessFor("/advisor_record"), "desk");
assert.equal(isInternalPage("/advisor_record.html"), true);
console.log("access ok");
"""
    ran = subprocess.run(
        ["node", "--disable-warning=MODULE_TYPELESS_PACKAGE_JSON", "--input-type=module", "-e", script],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    src = (ROOT / "advisor.py").read_text(encoding="utf-8")
    assert "load_editorials" in src and "publish_articles" in src and "daily_page_body" in src
    assert "home_card" in src
    daily = src.split("#  THE DAILY NOTE", 1)[1].split("# ── Factors", 1)[0]
    assert "advisor_record.html" not in daily.split("record_body", 1)[0]


if __name__ == "__main__":
    test_index_builds_newest_first()
    test_brake_note_keeps_the_pdf_text()
    test_a_broken_folder_is_refused()
    test_publish_copies_the_pdf_and_exhibits()
    test_articles_stay_public_and_the_recorder_stays_desk_only()
    print("tests_advisor_editorial: ok")
