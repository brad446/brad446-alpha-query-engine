"""Marketing-readiness checks for the Advisors generators.

    python tests_advisor_marketing.py
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_landing_is_the_public_entry_and_uses_the_owner_contact():
    src = _src("advisor.py")
    assert "Institutional-grade market research, in language you can take into a client meeting." in src
    assert "Request a demo" in src
    assert "See sample research" in src
    assert "Daily Note" in src and "Sector Compass" in src and "Factor Weekly" in src
    assert "founding" in src.lower()
    assert "advisor.html" in src
    assert "TODO_CONTACT_EMAIL" not in src
    assert "TODO_FOUNDING_FIRM_PRICE" not in src
    landing = src.split("def landing_body", 1)[-1][:12000] if "def landing_body" in src else src
    assert "TODO" not in landing
    assert 'CONTACT_EMAIL = "info@alphaquery.net"' in src
    assert "mailto:{CONTACT_EMAIL}" in landing
    assert "Contact us for founding-firm terms" in landing
    assert 'href="#request"' in landing or "href='#request'" in landing
    # No published price.
    assert "$" not in landing.split("Founding firm", 1)[-1][:600]


def test_chrome_nav_logo_login_and_a11y():
    src = _src("advisor.py")
    chrome = src.split("def chrome(", 1)[1].split("# ── HOME", 1)[0]
    assert 'href="advisor.html"' in chrome
    assert "advisor_sectors.html" not in chrome.split("class=\"brand\"", 1)[1][:200]
    for label in ("Today", "Markets", "Research", "Tools", "Method"):
        assert label in chrome, label
    assert "Advisor login" in chrome
    assert "Request access" in chrome
    assert 'aria-label=' in chrome
    assert "<nav" in chrome
    assert "favicon" in chrome
    assert "og:image" in chrome
    assert "twitter:card" in chrome
    # Product pages stay noindexed in the generator; the landing opts in.
    assert "noindex" in chrome or "robots" in chrome


def test_recorder_is_not_written_into_the_public_web_folder():
    src = _src("advisor.py")
    assert '(WEB / "advisor_record.html")' not in src
    gate = _src("web/desk_gate.js")
    assert "advisor_record" in gate


def test_visible_bugs_stay_fixed_in_the_generators():
    src = _src("advisor.py")
    assert "signed_pct" in src and "ma_phrase" in src
    assert "ordinal(" in src
    assert "xaw_pdf_for_issue" in src
    assert "illustrative of the product format" not in src
    idea = _src("advisor_idea_lab.py")
    intake = _src("advisor_intake_page.py")
    assert "/__gate" in idea
    assert "Sign in" in idea
    assert "/__gate" in intake


def test_contrast_type_focus_tables_and_mobile_hints():
    src = _src("advisor.py")
    assert "#B8935A" not in src.split("CSS = f", 1)[1].split("TENANT_JS", 1)[0] or "LABEL" in src
    # Label gold on cream must be the darker token, not the brand gold.
    css = src.split("CSS = f", 1)[1].split("TENANT_JS", 1)[0]
    assert "LABEL" in src
    assert "MUTED" in src
    assert ":focus-visible" in css
    assert "font-size:9.5px" not in src
    assert "font-size:10.5px" not in src
    assert 'scope="col"' in src or "scope=\\\"col\\\"" in src or "scope='col'" in src
    factors = src.split("factors_body = f", 1)[1][:800]
    assert "<h1" in factors
    assert "scroll" in src.lower()
    assert "position:sticky" in src.replace(" ", "")
    board = src.split("BOARD_CSS", 1)[1][:4000]
    assert "min-width:560px" not in board or "max-width:100%" in board


def test_worker_indexes_only_the_marketing_pages():
    worker = _src("web/_worker.js")
    gate = _src("web/desk_gate.js")
    assert "isMarketingPath" in gate or "isMarketingPath" in worker
    assert "Allow:" in worker
    assert 'Disallow: /\\n' not in worker or "Allow:" in worker
    assert 'request.method === "GET" && url.pathname === "/__gate"' in worker or \
           'url.pathname === "/__gate"' in worker and "GET" in worker


def test_demo_form_mailto_keeps_firm_name_and_question_spacing():
    """GET mailto drops firm/name and turns spaces into plus signs. The landing
    script must build one encoded body that survives a decode."""
    import subprocess

    src = _src("advisor.py")
    landing = src.split("def landing_body", 1)[-1][:12000]
    assert "advisor_demo_form.js" in src
    assert '<script src="advisor_demo_form.js"></script>' in landing
    assert "write_bytes" in src and "advisor_demo_form.js" in src
    assert 'id="rq-firm"' in landing and 'id="rq-name"' in landing and 'id="rq-note"' in landing
    js = ROOT / "advisor_demo_form.js"
    assert js.is_file(), "advisor_demo_form.js missing"
    firm = "North Peak Advisors"
    name = "Alex Chen"
    note = "Example demo\nCover the Sector Compass and Factor Weekly."
    runner = r"""
const fs = require("fs");
const vm = require("vm");
const src = fs.readFileSync("advisor_demo_form.js", "utf8");
const sandbox = {
  window: {},
  document: { querySelectorAll: function () { return []; } },
  encodeURIComponent: encodeURIComponent,
  decodeURIComponent: decodeURIComponent,
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(src, sandbox);
const build = sandbox.window.aqDemoMailto || sandbox.aqDemoMailto;
if (typeof build !== "function") {
  console.error("aqDemoMailto is not exported");
  process.exit(2);
}
const href = build(
  "mailto:info@alphaquery.net",
  process.argv[1],
  process.argv[2],
  process.argv[3]
);
process.stdout.write(href);
"""
    ran = subprocess.run(
        ["node", "-e", runner, firm, name, note],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert ran.returncode == 0, ran.stderr or ran.stdout
    href = ran.stdout
    assert href.startswith("mailto:info@alphaquery.net?"), href
    assert "+" not in href.split("?", 1)[1], href
    from urllib.parse import parse_qs, urlparse, unquote
    parsed = urlparse(href)
    qs = parse_qs(parsed.query, keep_blank_values=True)
    assert "firm" not in qs and "name" not in qs, qs
    subject = unquote(qs["subject"][0])
    body = unquote(qs["body"][0])
    assert subject == "AlphaQuery for Advisors demo request", subject
    assert firm in body, body
    assert name in body, body
    assert "Example demo" in body, body
    assert "Example+demo" not in body, body
    assert "Cover the Sector Compass and Factor Weekly." in body, body
    assert "\n" in body.replace("\r\n", "\n"), repr(body)
    # Recipient stays the owner contact.
    assert "mailto:{CONTACT_EMAIL}" in landing or "mailto:info@alphaquery.net" in landing

if __name__ == "__main__":
    test_landing_is_the_public_entry_and_uses_the_owner_contact()
    test_chrome_nav_logo_login_and_a11y()
    test_recorder_is_not_written_into_the_public_web_folder()
    test_visible_bugs_stay_fixed_in_the_generators()
    test_contrast_type_focus_tables_and_mobile_hints()
    test_worker_indexes_only_the_marketing_pages()
    test_demo_form_mailto_keeps_firm_name_and_question_spacing()
    print("tests_advisor_marketing: ok")
