"""
Promote a trade to PRODUCTION (the live money book) — or retire it.

    python promote.py meta --size 50%          # put META live (50% of NAV committed)
    python promote.py mu --size 8% --note "starter"
    python promote.py --remove cat             # pull CAT from Production
    python promote.py --list                   # show what's live
    python promote.py --rebuild                # just rebuild + deploy (no change)

IDs are the trade codes from the Model Book (live_protocol.html) — e.g. meta, mu,
brkb, nemgld, xlispy, cat, mtum65, nvda65, pltr, eem, intc, iwfiwd, aaplnvda, soybean, rvxiwm, stretchbeta.

Writes production_list.json, then rebuilds the site (runs live_protocol.py so the
Production page re-marks) and deploys. Add --no-deploy to stage only.
"""
import sys, json, subprocess
from pathlib import Path
import pandas as pd
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).parent
CFG = ROOT / "production_list.json"
PY = sys.executable
WRANGLER = r"C:\Users\bsul\AppData\Roaming\npm\wrangler.cmd"
WEB = ROOT / "web"


def load():
    if CFG.exists():
        try:
            return json.loads(CFG.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"positions": {}, "updated": ""}


def save(d):
    d["updated"] = pd.Timestamp.now().isoformat(timespec="minutes")
    CFG.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")


def rebuild_and_deploy(do_deploy):
    print("Rebuilding Production book (live_protocol.py)…")
    r = subprocess.run(f'"{PY}" live_protocol.py', shell=True, cwd=str(ROOT),
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    for line in (r.stdout or "").splitlines():
        if "PRODUCTION" in line or "Saved: " in line and "production" in line:
            print("  " + line)
    if r.returncode != 0:
        print("  ⚠ build error:\n", (r.stderr or "")[-600:]); return False
    if not do_deploy:
        print("Staged (not deployed)."); return True
    print("Deploying…")
    d = subprocess.run(f'"{WRANGLER}" pages deploy "{WEB}" --project-name=alphaquery-research '
                       f'--branch=main --commit-dirty=true', shell=True, cwd=str(ROOT),
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    ok = d.returncode == 0
    print("✅ Production is live." if ok else "⚠ Deploy failed — run wrangler manually.")
    return ok


def main():
    args = sys.argv[1:]
    do_deploy = "--no-deploy" not in args
    args = [a for a in args if a != "--no-deploy"]
    d = load()

    if "--list" in args:
        pos = d.get("positions", {})
        if not pos:
            print("Production is empty. Promote one: python promote.py <id> --size 8%"); return
        print(f"PRODUCTION — {len(pos)} live position(s):")
        for k, v in pos.items():
            print(f"  {k:12s} size {v.get('size','—'):>5s}  since {v.get('since','')}  {v.get('note','')}")
        return
    if "--rebuild" in args:
        rebuild_and_deploy(do_deploy); return
    if "--remove" in args:
        i = args.index("--remove"); tid = args[i + 1] if i + 1 < len(args) else None
        if tid and tid in d["positions"]:
            del d["positions"][tid]; save(d); print(f"Retired {tid} from Production.")
            rebuild_and_deploy(do_deploy)
        else:
            print(f"{tid} is not in Production.")
        return

    size, note = None, ""
    if "--size" in args:
        i = args.index("--size"); size = args[i + 1] if i + 1 < len(args) else None; del args[i:i + 2]
    if "--note" in args:
        i = args.index("--note"); note = args[i + 1] if i + 1 < len(args) else ""; del args[i:i + 2]
    tid = (args[0] if args else "").strip()
    if not tid:
        print(__doc__); return
    d.setdefault("positions", {})[tid] = {
        "size": (size or "").strip(),
        "since": pd.Timestamp.now().strftime("%Y-%m-%d"),
        "note": note}
    save(d)
    print(f"Promoted {tid} to PRODUCTION (size {size or '—'}).")
    rebuild_and_deploy(do_deploy)


if __name__ == "__main__":
    main()
