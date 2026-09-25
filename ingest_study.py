"""
Ingest a research study (PDF) into the platform.
========================================================================
A study is analysis, not a position. This tool does the plumbing so a study
lands in two places on the next build:

  1. STUDIES LIBRARY   — the PDF is copied into web/studies/ and given a
                         manifest entry (title / date / category / blurb / tags).
  2. THE BOARD          — a WATCH card is emitted to web/data/watch_studies.json
                         (the "Research Watch" shelf) carrying the study's own
                         conditional triggers: entry / invalidation / confirm /
                         size / horizon / hedge.

It deliberately does NOT invent quant stats (escore / m21 / win-rate). Studies
carry a human's judgement and, often, AI-generated numbers — mixing those into
the STORM-scored scanner buckets would launder unverified data as signal. The
Research Watch shelf keeps them visibly separate and clearly labelled.

A WATCH is not a live position. When its trigger actually fires, you build the
trade in the Model Book and promote it with  promote.py  — the one gate to
Production stays exactly where it is.

USAGE
    python ingest_study.py <spec.json>            # ingest (rebuild + deploy)
    python ingest_study.py <spec.json> --no-deploy
    python ingest_study.py --list                 # show the Research Watch shelf
    python ingest_study.py --remove <id>          # pull a watch (keeps the PDF)

SPEC (JSON) — required: id, pdf, inst, bias, entry, invalidate
    {
      "id": "copper-hg1-2026-07",
      "pdf": "C:\\\\Users\\\\bsul\\\\Downloads\\\\Copper_Breakout_Tactical_Briefing.pdf",
      "title": "Copper — Record Close Under Intact Resistance",
      "category": "Commodity",
      "date": "2026-07-20",
      "tags": ["copper", "tariff", "HG1"],
      "inst": "HG1 · Copper",
      "proxies": "CPER / COPX",
      "bias": "Long — conditional",
      "state": "WAIT",
      "entry": "Fade the 6.52 breakout; accumulate the structural dip ~7-15% lower",
      "invalidate": "Weekly close < 6.14 shelf -> failed breakout, stand down",
      "confirm": "LME must participate in any take-out of the 6.716 ATH",
      "size": "Small starter - heavy sample discount (n=9)",
      "horizon": "13-26 wks for the +25.5% higher-highs; 4-8 wks a coin flip",
      "hedge": "Short spread leg / avoid unhedged long COMEX into the policy window",
      "thesis": "Close-basis breakout under live resistance; the 2025-26 tariff regime retests 7-15% lower before resolving up.",
      "source_note": "AI-generated briefing (NotebookLM) - stats unverified; re-derive against real HG1 history before sizing real money."
    }
"""
import sys, json, shutil, subprocess
from pathlib import Path
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).parent
WEB = ROOT / "web"
SDIR = WEB / "studies"; SDIR.mkdir(parents=True, exist_ok=True)
DDIR = WEB / "data"; DDIR.mkdir(parents=True, exist_ok=True)
WATCH = DDIR / "watch_studies.json"
MANIFEST = SDIR / "_manifest.json"
PY = sys.executable
WRANGLER = r"C:\Users\bsul\AppData\Roaming\npm\wrangler.cmd"

REQUIRED = ("id", "pdf", "inst", "bias", "entry", "invalidate")


def _load(path, default):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def load_watches():
    d = _load(WATCH, {"watches": []})
    return d if isinstance(d, dict) and "watches" in d else {"watches": []}


def save_watches(d):
    d["updated"] = pd.Timestamp.now().isoformat(timespec="minutes")
    WATCH.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")


def rebuild_and_deploy(do_deploy):
    for script in ("studies.py", "the_board.py"):
        print(f"Rebuilding {script} …")
        r = subprocess.run(f'"{PY}" {script}', shell=True, cwd=str(ROOT),
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        for line in (r.stdout or "").splitlines():
            if "Saved:" in line or "Library:" in line or "Bucket" in line or "Watch" in line:
                print("  " + line)
        if r.returncode != 0:
            print(f"  ⚠ build error in {script}:\n", (r.stderr or "")[-600:]); return False
    if not do_deploy:
        print("Staged (not deployed)."); return True
    print("Deploying …")
    d = subprocess.run(f'"{WRANGLER}" pages deploy "{WEB}" --project-name=alphaquery-research '
                       f'--branch=main --commit-dirty=true', shell=True, cwd=str(ROOT),
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    ok = d.returncode == 0
    print("✅ Live — study on the shelf, watch on The Board." if ok
          else "⚠ Deploy failed — run wrangler manually.")
    return ok


def do_list():
    d = load_watches()
    ws = d.get("watches", [])
    if not ws:
        print("Research Watch is empty. Ingest one: python ingest_study.py <spec.json>"); return
    print(f"RESEARCH WATCH — {len(ws)} conditional setup(s):")
    for w in ws:
        print(f"  {w.get('id',''):24s} {w.get('state','WAIT'):9s} {w.get('inst','')}")
        print(f"       entry: {w.get('entry','')}")
        print(f"       invalidate: {w.get('invalidate','')}")


def do_remove(wid, do_deploy):
    d = load_watches()
    before = len(d["watches"])
    d["watches"] = [w for w in d["watches"] if w.get("id") != wid]
    if len(d["watches"]) == before:
        print(f"{wid} is not on the Research Watch."); return
    save_watches(d)
    print(f"Pulled {wid} from the Research Watch (PDF left in the library).")
    rebuild_and_deploy(do_deploy)


def do_ingest(spec_path, do_deploy):
    spec = _load(Path(spec_path), None)
    if spec is None:
        print(f"⚠ could not read spec: {spec_path}"); return
    missing = [k for k in REQUIRED if not str(spec.get(k, "")).strip()]
    if missing:
        print(f"⚠ spec is missing required field(s): {', '.join(missing)}"); return

    # 1) copy the PDF into the library
    src = Path(spec["pdf"])
    if not src.exists():
        print(f"⚠ PDF not found: {src}"); return
    dst = SDIR / src.name
    if dst.resolve() != src.resolve():
        shutil.copy2(src, dst)
        print(f"Copied PDF -> {dst.relative_to(ROOT)}")
    else:
        print(f"PDF already in library: {dst.name}")

    # 2) manifest entry (enriches the Studies Library card)
    man = _load(MANIFEST, {})
    if not isinstance(man, dict):
        man = {}
    man[src.name] = {
        "title": spec.get("title") or src.stem.replace("_", " "),
        "date": spec.get("date", ""),
        "category": spec.get("category", "Study"),
        "blurb": spec.get("thesis", ""),
        "tags": spec.get("tags", []),
    }
    MANIFEST.write_text(json.dumps(man, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Manifest entry written for {src.name}")

    # 3) WATCH card on The Board (upsert by id)
    d = load_watches()
    watch = {
        "id": spec["id"],
        "inst": spec["inst"],
        "proxies": spec.get("proxies", ""),
        "bias": spec["bias"],
        "state": (spec.get("state") or "WAIT").upper(),
        "entry": spec["entry"],
        "invalidate": spec["invalidate"],
        "confirm": spec.get("confirm", ""),
        "size": spec.get("size", ""),
        "horizon": spec.get("horizon", ""),
        "hedge": spec.get("hedge", ""),
        "thesis": spec.get("thesis", ""),
        "study": "studies/" + src.name,
        "study_page": spec.get("study_page", ""),
        "source_note": spec.get("source_note", ""),
        "since": spec.get("date") or pd.Timestamp.now().strftime("%Y-%m-%d"),
        "tags": spec.get("tags", []),
    }
    d["watches"] = [w for w in d["watches"] if w.get("id") != watch["id"]] + [watch]
    save_watches(d)
    print(f"Research Watch upserted: {watch['id']}  ({watch['state']})")

    rebuild_and_deploy(do_deploy)


def main():
    args = sys.argv[1:]
    do_deploy = "--no-deploy" not in args
    args = [a for a in args if a != "--no-deploy"]
    if not args:
        print(__doc__); return
    if "--list" in args:
        do_list(); return
    if "--remove" in args:
        i = args.index("--remove")
        wid = args[i + 1] if i + 1 < len(args) else None
        if wid:
            do_remove(wid, do_deploy)
        else:
            print("Usage: python ingest_study.py --remove <id>")
        return
    do_ingest(args[0], do_deploy)


if __name__ == "__main__":
    main()
