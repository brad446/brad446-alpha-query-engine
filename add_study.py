#!/usr/bin/env python3
"""
add_study.py -- drop a new (optionally highlighted) study into the Research Library.

Copies a PDF into web/studies/, writes/updates its _manifest.json entry (title,
category, blurb, date, featured), so it shows up in the advisor "Research Library".
A recent date makes it float into the "Latest research" band with a green NEW badge
(auto-expires after ~6 weeks). --featured pins it there with a gold star, forever.

USAGE
  py add_study.py "C:\\path\\to\\Study.pdf" ^
     --title "NVDA -- Exhaustion at the Highs" ^
     --category "Single-Name & Sector" ^
     --blurb "One-line, client-ready summary of what the study shows." ^
     [--date 2026-08-17]   (default: today) ^
     [--featured]          (pin to the top of Latest research) ^
     [--deploy]            (rebuild advisor.py + push the site live)

Without --deploy it just stages the file + manifest; then run your normal
advisor build/deploy. With --deploy it rebuilds and publishes for you.
"""
import argparse, json, shutil, subprocess, sys, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
STUDIES = WEB / "studies"
MANIFEST = STUDIES / "_manifest.json"
NPX = r"C:\Program Files\nodejs\npx.cmd"


def main():
    ap = argparse.ArgumentParser(description="Add a study to the advisor Research Library.")
    ap.add_argument("pdf", help="Path to the source PDF.")
    ap.add_argument("--title", required=True, help="Display title.")
    ap.add_argument("--category", required=True, help="Category (matches a library filter chip).")
    ap.add_argument("--blurb", required=True, help="One-line client-ready summary.")
    ap.add_argument("--date", default=datetime.date.today().isoformat(),
                    help="YYYY-MM-DD (default: today). Drives recency / the NEW badge.")
    ap.add_argument("--featured", action="store_true", help="Pin to the top of Latest research.")
    ap.add_argument("--tags", default="", help="Optional comma-separated tags.")
    ap.add_argument("--deploy", action="store_true", help="Rebuild advisor.py and publish the site.")
    a = ap.parse_args()

    src = Path(a.pdf).expanduser()
    if not src.is_file():
        sys.exit(f"! PDF not found: {src}")
    STUDIES.mkdir(parents=True, exist_ok=True)

    dest = STUDIES / src.name
    shutil.copyfile(src, dest)
    print(f"  copied  {src.name}  ->  web/studies/")

    man = {}
    if MANIFEST.is_file():
        man = json.loads(MANIFEST.read_text(encoding="utf-8"))
    man[src.name] = {
        "title": a.title,
        "category": a.category,
        "date": a.date,
        "blurb": a.blurb,
        "featured": bool(a.featured),
        "tags": [t.strip() for t in a.tags.split(",") if t.strip()],
    }
    # keep the manifest sorted by filename (matches how the library lists PDFs)
    man = {k: man[k] for k in sorted(man)}
    MANIFEST.write_text(json.dumps(man, indent=1, ensure_ascii=False), encoding="utf-8")
    flag = " [FEATURED]" if a.featured else ""
    print(f"  manifest updated: \"{a.title}\"  ({a.category} - {a.date}){flag}")

    if not a.deploy:
        print("\n  Staged. To publish, run your advisor build/deploy (or re-run with --deploy).")
        return

    # rebuild the advisor pages
    print("\n  rebuilding advisor.py ...")
    r = subprocess.run([sys.executable, str(ROOT / "advisor.py")], cwd=ROOT)
    if r.returncode != 0:
        sys.exit("! advisor.py failed -- not deploying.")

    # deploy: the advisor D1 binding lives in wrangler.advisor.toml -- activate it
    # as wrangler.toml for the deploy so the CLIENTS_DB login binding is wired, then
    # rename it back so it can't poison the aqi-trading terminal deploy.
    adv = ROOT / "wrangler.advisor.toml"
    live = ROOT / "wrangler.toml"
    moved = False
    if adv.is_file() and not live.is_file():
        adv.rename(live); moved = True
    try:
        print("  deploying alphaquery-research ...")
        subprocess.run([NPX, "wrangler", "pages", "deploy", "web",
                        "--project-name=alphaquery-research",
                        "--branch=main", "--commit-dirty=true"], cwd=ROOT)
    finally:
        if moved and live.is_file():
            live.rename(adv)
    print("\n  Done. New study is live in the Research Library.")


if __name__ == "__main__":
    main()
