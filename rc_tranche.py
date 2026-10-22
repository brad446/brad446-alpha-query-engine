"""
rc_tranche.py — timed accumulation tranches for the Completed-Reversal trio (Brad, 2026-09-17):
PLTR / EW / MRK bought 30% at the Sep 16 close, +10% at 9:58 / 10:58 / 11:58 / 12:58, final 30% at 3:59.
  python rc_tranche.py --pct 10 --tag "9:58"        # one tranche for all three names
  python rc_tranche.py --pct 30 --tag "3:59" --final
Each name fills through scale_tranche.py at the live print (blends the average, logs a `buy`). IDEMPOTENT:
a tranche whose tag already appears in today's blotter for that id is skipped, so a scheduled task and a
manual run can't double-fill. --final also lifts `ladder_exempt` (ladders arm once the position is complete).
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, subprocess, argparse
from datetime import date
from pathlib import Path
D = Path(r"C:/Users/bsul/Documents/weighted_ad")
PY = r"C:\Python314\python.exe"
PLANS = {"rc":  {"pltr_rc": ("PLTR", 358), "ew_rc": ("EW", 700), "mrk_rc": ("MRK", 431)},   # id -> (ticker, FULL target shares = 5% NAV @ Sep-16 close)
         "gap": {"iwm_gap": ("IWM", 217), "xsd_gap": ("XSD", 126)},                          # Sep-17 mirror up-gap standouts (IWM 69%/+1.9 · XSD 56%/+4.5), 5% NAV @ the open
         "refiners": {"psx_rent": ("PSX", 227), "vlo_rent": ("VLO", 151)}}                   # Sep-18 refiner "rent": combined 10% NAV (5% each) on the Mar-26 regime-blended edge
ap = argparse.ArgumentParser(); ap.add_argument("--pct", type=float, required=True); ap.add_argument("--tag", required=True); ap.add_argument("--final", action="store_true")
ap.add_argument("--plan", default="rc", choices=list(PLANS) + ["all"])
a = ap.parse_args()
# --plan all runs every program SEQUENTIALLY in one process — never two tranche tasks in the same minute
# (2026-09-17: two concurrent tasks collided on option_positions.json / order_log.json and wiped the blotter)
PLAN = {k: v for p in (PLANS.values() if a.plan == "all" else [PLANS[a.plan]]) for k, v in p.items()}
TODAY = date.today().isoformat(); LOG = D / "rc_tranche.log"
def log(s):
    print(s); LOG.open("a", encoding="utf-8").write(f"{TODAY} {s}\n")
ol = json.loads((D / "web/data/order_log.json").read_text(encoding="utf-8"))
for pid, (tk, full) in PLAN.items():
    tag = f"RC tranche {a.tag}"
    if any(o.get("id") == pid and o.get("date") == TODAY and tag in str(o.get("detail", "")) for o in ol):
        log(f"{pid}: {tag} already booked — skip"); continue
    pos = json.loads((D / "web/data/option_positions.json").read_text(encoding="utf-8"))
    cur = next((p for p in pos if p["id"] == pid), None)
    if not cur or cur.get("closed"):
        log(f"{pid}: not open — skip"); continue
    have = int(cur.get("shares") or 0); want = int(round(full * a.pct / 100))
    if a.final: want = max(0, full - have)                       # the last tranche completes the position exactly
    if want <= 0:
        log(f"{pid}: nothing to add"); continue
    r = subprocess.run([PY, str(D / "scale_tranche.py"), "--id", pid, "--ticker", tk, "--shares", str(want), "--side", "long", "--tag", tag],
                       cwd=str(D), capture_output=True, text=True)
    log(f"{pid}: {r.stdout.strip() or r.stderr.strip()[-200:]}")
    if a.final and r.returncode == 0:
        pos = json.loads((D / "web/data/option_positions.json").read_text(encoding="utf-8"))
        for p in pos:
            if p["id"] == pid:
                p["ladder_exempt"] = False; p["note"] = (p.get("note", "") or "") + f" | accumulation complete {TODAY} 15:59 — ladders armed."
        (D / "web/data/option_positions.json").write_text(json.dumps(pos, ensure_ascii=False, indent=1), encoding="utf-8")
log(f"tranche {a.tag} ({a.pct:.0f}%) done")
