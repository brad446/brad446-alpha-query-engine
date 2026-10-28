"""ibkr_compare.py - the go / no-go for running the nightly on IBKR bars (Brad 2026-10-27). Run by ibkr_bars.ps1 after the close:

    1. ibkr_bars.py builds the store, ibkr_bars.py --check compares it with Yahoo symbol by symbol;
    2. the primary feeds are built twice - Yahoo (flag off) and IBKR (flag on) - and copied to cache/compare/<date>/{yahoo,ibkr}/;
    3. this script compares the two builds and decides:
         KEEP IBKR  when the store holds >= 85% of the universe and <= 5% of checked symbols disagree with Yahoo (return corr < 0.98 or
                    > 2% of days more than 0.5% apart - a Yahoo bad print or an IBKR adjustment both count, so they get looked at);
         REVERT     otherwise: the IBKR_PRIMARY flag is removed and the nightly runs on Yahoo as before.
    The idea-level differences (ideas only one source produced, stats that moved) are reported either way - they are expected, because
    Yahoo's roll jumps and bad prints are gone on IBKR; the report says which.
-> cache/compare/<date>/report.json + a short print for the log.
"""
import json, sys
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parent
STORE = BASE / "cache" / "ibkr_bars"
CMP = BASE / "cache" / "compare" / date.today().isoformat()
FLAG = BASE / "IBKR_PRIMARY"
FEEDS = {"dt_ideas.json": "Daily Testing", "dt_ideas_commodities.json": "Daily Testing - commodities", "cand_rangeclose.json": "Range-Close"}


def jl(p, d=None):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception: return d


def ideas(j):
    rows = j if isinstance(j, list) else (j or {}).get("ideas") or (j or {}).get("rows") or (j or {}).get("candidates") or []
    out = {}
    for r in rows:
        if not isinstance(r, dict): continue
        sym = r.get("sym") or r.get("inst") or r.get("t") or r.get("ticker"); d = r.get("dir") or r.get("trade") or r.get("side")
        if sym: out[(str(sym), str(d))] = r
    return out


def main():
    import ibkr_bars as B
    uni = B.universe(); idx = jl(STORE / "_index.json", {}) or {}; chk = jl(STORE / "_check.json", {}) or {}
    stored = sum(1 for s in uni if s in idx); cover = stored / len(uni) * 100 if uni else 0
    flagged = chk.get("flagged") or {}; n_chk = chk.get("n") or 0
    import ibkr_yf
    if not ibkr_yf.SERVE_FX:                                         # FX is served from Yahoo (date convention, ibkr_yf.SERVE_FX) - not in the gate
        n_chk -= sum(1 for s in (chk.get("all") or {}) if s.endswith("=X")); flagged = {s: r for s, r in flagged.items() if not s.endswith("=X")}
    bad_pct = len(flagged) / n_chk * 100 if n_chk else 100
    feeds = {}
    for f, name in FEEDS.items():
        y, k = ideas(jl(CMP / "yahoo" / f)), ideas(jl(CMP / "ibkr" / f))
        both = set(y) & set(k)
        moved = []
        for key in sorted(both):
            a, b = y[key], k[key]
            for fld in ("win", "w21", "med", "m21", "n", "edge"):
                if isinstance(a.get(fld), (int, float)) and isinstance(b.get(fld), (int, float)) and abs(a[fld] - b[fld]) > (2 if fld in ("win", "w21", "edge", "n") else 0.5):
                    moved.append(f"{key[0]} {key[1]} {fld} {a[fld]} -> {b[fld]}")
        feeds[name] = {"yahoo": len(y), "ibkr": len(k), "both": len(both), "only_yahoo": sorted(f"{s} {d}" for s, d in set(y) - set(k)),
                       "only_ibkr": sorted(f"{s} {d}" for s, d in set(k) - set(y)), "moved": moved[:40]}
    # an INCOMPLETE comparison never keeps IBKR (2026-10-27: the builds hit their time limits, the pass died, nothing was compared)
    missing = [f"{src}/{f}" for f in FEEDS for src in ("yahoo", "ibkr") if not (CMP / src / f).exists()]
    stale_check = not str(chk.get("asof") or "").startswith(date.today().isoformat())
    keep = cover >= 85 and bad_pct <= 5 and not missing and not stale_check
    why = [] if keep else ([f"store coverage {cover:.1f}% < 85%"] if cover < 85 else []) + ([f"Yahoo check flagged {bad_pct:.1f}% > 5%"] if bad_pct > 5 else []) + \
        ([f"incomplete comparison - missing {', '.join(missing)}"] if missing else []) + (["Yahoo check not run today"] if stale_check else [])
    rep = {"date": date.today().isoformat(), "universe": len(uni), "stored": stored, "coverage_pct": round(cover, 1), "checked": n_chk,
           "flagged": len(flagged), "flagged_pct": round(bad_pct, 1), "flagged_symbols": flagged, "feeds": feeds,
           "decision": "KEEP IBKR" if keep else "REVERT to Yahoo", "why": why, "missing": missing}
    CMP.mkdir(parents=True, exist_ok=True)
    (CMP / "report.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    if not keep and FLAG.exists(): FLAG.unlink()
    if keep: FLAG.write_text(f"IBKR primary since {date.today().isoformat()} (ibkr_compare.py: coverage {cover:.1f}%, flagged {bad_pct:.1f}%)\n", encoding="utf-8")
    # put the winning source's feeds back in web/data (the IBKR comparison build runs last, so web/data would otherwise hold IBKR's)
    import shutil
    src = CMP / ("ibkr" if keep else "yahoo")
    for f in FEEDS:
        if (src / f).exists(): shutil.copy2(src / f, BASE / "web" / "data" / f)
    print(f"ibkr_compare: {rep['decision']}" + (f" ({'; '.join(why)})" if why else "") + f" | store {stored}/{len(uni)} ({cover:.1f}%) | Yahoo check {len(flagged)}/{n_chk} flagged ({bad_pct:.1f}%)")
    for name, v in feeds.items():
        print(f"  {name}: Yahoo {v['yahoo']} / IBKR {v['ibkr']} ideas, {v['both']} in both; only Yahoo {v['only_yahoo'][:8]}; only IBKR {v['only_ibkr'][:8]}; {len(v['moved'])} stats moved")


if __name__ == "__main__":
    main()
