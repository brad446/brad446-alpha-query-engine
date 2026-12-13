"""Idea Lab is the advisor Query Machine, and the desk page stays the desk page.

    python tests_advisor_idea_lab.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _src(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_desk_page_keeps_the_desk_controls():
    src = _src("query_machine.py")
    assert src.count("const ADVISOR = false;") == 1
    assert "const EXAMPLES = ADVISOR ? EX_ADVISOR : EX_DESK;" in src
    # The desk button row is still the one that runs when ADVISOR is false.
    desk = src.split("const _deskBtns = `", 1)[1].split("`;", 1)[0]
    adv = src.split("const _advBtns = `", 1)[1].split("`;", 1)[0]
    assert "Create trading brief" in desk
    assert "Option structures" in desk
    assert "Study Review (client)" in desk
    assert "Create trading brief" not in adv
    assert "Option structures" not in adv
    assert "Client PDF" in adv
    assert "Send to the trading desk" not in adv
    assert "Kelly" not in adv and "Brier" not in adv
    assert "h += ADVISOR ? _advBtns : _deskBtns;" in src
    assert "if(!ADVISOR) wireStructures();" in src
    assert "function makeBrief(){\n  if(ADVISOR) return;" in src
    assert "function makeIntradayBrief(){\n  if(ADVISOR) return;" in src
    assert "Not on Idea Lab" in src


def test_advisor_builder_flips_only_the_flag():
    src = _src("advisor_idea_lab.py")
    assert 'replace(needle, "const ADVISOR = true;", 1)' in src
    assert "Save to your firm" in src
    assert "Ask the analyst" in src
    assert "10 independent episodes" in src
    assert "Moving-average cross" in src
    assert "/api/intake" in src
    # The advisor page must not grow a send-to-desk control of its own.
    assert "Send to the trading desk" not in src
    assert "api/brief" not in src


def test_old_urls_redirect_and_the_nav_points_at_idea_lab():
    advisor = _src("advisor.py")
    assert '("lab", "Idea Lab", "advisor_idea_lab.html")' in advisor
    assert "advisor_intake.html" not in advisor.split("REDIRECT", 1)[0]
    assert "Test an Idea" not in advisor
    assert "Ask the Data" not in advisor
    worker = _src("web/_worker.js")
    for old in ("/advisor_intake.html", "/advisor_intake", "/advisor_query.html", "/advisor_query"):
        assert old in worker
    assert '"/advisor_idea_lab.html"' in worker
    redirects = _src("advisor_idea_lab.py")
    assert "/advisor_intake.html /advisor_idea_lab.html 301" in redirects
    assert "/advisor_query.html /advisor_idea_lab.html 301" in redirects


if __name__ == "__main__":
    test_desk_page_keeps_the_desk_controls()
    test_advisor_builder_flips_only_the_flag()
    test_old_urls_redirect_and_the_nav_points_at_idea_lab()
    print("tests_advisor_idea_lab: ok")
