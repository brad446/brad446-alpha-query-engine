"""
cds_add.py — append a REPORTED CDS level to the Hyperscaler Credit Lens ledger (web/data/cds_levels.json).
Quoted single-name CDS isn't in any feed we have, so desk-note / Bloomberg levels come in by hand:

  python cds_add.py ORCL 118                         # 5y, today, no source
  python cds_add.py ORCL 118 --tenor 5y --date 2026-09-16 --src "GS desk note"
  python cds_add.py BANKS 40 --src "note: bank spreads flat ~40bp"     # BANKS = the bank reference
  python cds_add.py --list                           # show the ledger

Names: MSFT AMZN GOOGL META ORCL (hyperscalers) · BANKS (reference basket) · anything else is kept as typed.
Re-run hyperscaler_credit.py + advisor.py (or wait for the nightly) to publish.
"""
import json, sys, argparse
from datetime import date
from pathlib import Path
F = Path(__file__).resolve().parent / "web" / "data" / "cds_levels.json"
ap = argparse.ArgumentParser()
ap.add_argument("name", nargs="?"); ap.add_argument("bp", nargs="?", type=float)
ap.add_argument("--tenor", default="5y"); ap.add_argument("--date", default=date.today().isoformat()); ap.add_argument("--src", default="")
ap.add_argument("--list", action="store_true")
a = ap.parse_args()
rows = json.loads(F.read_text(encoding="utf-8")) if F.exists() else []
if a.list or not a.name:
    for r in sorted(rows, key=lambda r: (r["date"], r["name"])): print(f"  {r['date']}  {r['name']:6} {r['tenor']:3} {r['bp']:6.0f} bp  {r.get('src','')}")
    print(f"{len(rows)} rows"); sys.exit(0)
name = a.name.upper()
rows = [r for r in rows if not (r["date"] == a.date and r["name"] == name and r["tenor"] == a.tenor)]   # same day/name/tenor → replace
rows.append({"date": a.date, "name": name, "tenor": a.tenor, "bp": float(a.bp), "src": a.src})
rows.sort(key=lambda r: (r["date"], r["name"]))
F.write_text(json.dumps(rows, indent=1), encoding="utf-8")
print(f"added: {a.date} {name} {a.tenor} {a.bp:.0f} bp {('· ' + a.src) if a.src else ''}  ({len(rows)} rows)")
