"""ibkr_compare.py - the go / no-go for running the nightly on IBKR bars (Brad 2026-10-27). Run by ibkr_bars.ps1 after the close:

    1. ibkr_bars.py builds the store, ibkr_bars.py --check compares it with Yahoo symbol by symbol;
    2. the primary feeds are built twice - Yahoo (flag off) and IBKR (flag on) - and copied to cache/compare/<date>/{yahoo,ibkr}/;
    3. this script compares the two builds and decides:
         KEEP IBKR  when the store holds >= 85% of the universe and <= 5% of checked symbols disagree with Yahoo (return corr < 0.98 or
                    > 2% of days more than 0.5% apart - a Yahoo bad print or an IBKR adjustment both count, so they get looked at);
         REVERT     when either of those fails on data measured today: the IBKR_PRIMARY flag is removed and the nightly runs on Yahoo.
         HOLD       (Brad 2026-11-08) when the symbol check did not run today, so nothing was measured: keep the last verified verdict. A pass that
                    runs out of time is not evidence against IBKR. Nov 2, 4 and 5 all reverted for that reason (TWS hang, laptop asleep) with 0.7%
                    of symbols flagged, and research sat on Yahoo with nothing saying so. A symbol whose store is behind still falls back to
                    Yahoo on its own in ibkr_yf. source_status() is what integrity_check and the Flash page show.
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


COVER_MIN, BAD_MAX = 85.0, 5.0


def decide(cover, bad_pct, check_fresh, prior):
    """-> (decision, IBKR on?, why, verified today?). prior = 'KEEP' / 'REVERT' / None, the last verdict that rests on a symbol check that ran."""
    if cover < COVER_MIN: return "REVERT to Yahoo", False, [f"store coverage {cover:.1f}% < {COVER_MIN:.0f}%"], True
    if check_fresh:
        if bad_pct > BAD_MAX: return "REVERT to Yahoo", False, [f"Yahoo check flagged {bad_pct:.1f}% > {BAD_MAX:.0f}%"], True
        return "KEEP IBKR", True, [], True
    if prior == "KEEP": return "HOLD IBKR", True, ["symbol check did not run today - keeping the last verified verdict"], False
    return "HOLD Yahoo", False, ["symbol check did not run today and IBKR has no verified pass to fall back on"], False


def last_verified(root, today):
    """(date, 'KEEP' / 'REVERT') of the newest report before today whose symbol check actually ran, else (None, None). Reports written before the
    'verified' field are judged the same way from their own numbers."""
    for rp in sorted(Path(root).glob("*/report.json"), reverse=True):
        r = jl(rp) or {}
        if not r or r.get("date", "") >= today: continue
        ran = r.get("verified") if "verified" in r else "Yahoo check not run today" not in (r.get("why") or [])
        if not ran: continue
        ok = (r.get("coverage_pct") or 0) >= COVER_MIN and (r.get("flagged_pct") if r.get("flagged_pct") is not None else 100) <= BAD_MAX
        return r.get("date"), "KEEP" if ok else "REVERT"
    return None, None


def source_status(root=None, flag=None, today=None):
    """which prices research is on, in words -> {source, verified, level, text}. level: OK, or WARN when on Yahoo or not checked within two sessions."""
    from datetime import timedelta
    root = Path(root or BASE / "cache" / "compare"); on = Path(flag or FLAG).exists(); today = today or date.today()
    reps = sorted(root.glob("*/report.json")); last = (jl(reps[-1]) or {}) if reps else {}
    vd, verdict = last_verified(root, (today + timedelta(days=1)).isoformat())
    if last.get("verified") and last.get("date"): vd = last["date"]
    sessions = 0; d = today
    if vd:
        while d.isoformat() > vd:
            if d.weekday() < 5: sessions += 1
            d -= timedelta(days=1)
    if not on:
        why = "; ".join(last.get("why") or []) or "IBKR_PRIMARY flag is off"
        return {"source": "Yahoo", "verified": vd, "level": "WARN", "text": f"research is on YAHOO prices ({last.get('decision') or 'no go/no-go on file'}, {last.get('date') or 'n/a'}: {why})"}
    if not vd: return {"source": "IBKR", "verified": None, "level": "WARN", "text": "research is on IBKR prices, but no verified IBKR-vs-Yahoo check is on file"}
    text = f"research is on IBKR prices; last checked against Yahoo {vd}" + (f" ({len(last.get('flagged_symbols') or {})} of {last.get('checked')} symbols flagged)" if last.get("verified") else "")
    if sessions > 2: return {"source": "IBKR", "verified": vd, "level": "WARN", "text": text + f" - {sessions} sessions ago, the nightly check is not completing"}
    return {"source": "IBKR", "verified": vd, "level": "OK", "text": text}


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
    # the feed builds are reported either way (a missing one is noted, it is not a verdict on the bars); the verdict rests on coverage + the symbol check
    missing = [f"{src}/{f}" for f in FEEDS for src in ("yahoo", "ibkr") if not (CMP / src / f).exists()]
    fresh = str(chk.get("asof") or "").startswith(date.today().isoformat())
    pv_date, prior = last_verified(CMP.parent, date.today().isoformat())
    decision, keep, why, verified = decide(cover, bad_pct, fresh, prior)
    if verified is False and pv_date: why = why + [f"last verified {pv_date}"]
    rep = {"date": date.today().isoformat(), "universe": len(uni), "stored": stored, "coverage_pct": round(cover, 1), "checked": n_chk,
           "flagged": len(flagged), "flagged_pct": round(bad_pct, 1), "flagged_symbols": flagged, "feeds": feeds,
           "decision": decision, "verified": verified, "why": why, "missing": missing}
    CMP.mkdir(parents=True, exist_ok=True)
    (CMP / "report.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    if not keep and FLAG.exists(): FLAG.unlink()
    if keep: FLAG.write_text(f"IBKR primary {date.today().isoformat()} (ibkr_compare.py {decision}: coverage {cover:.1f}%, flagged {bad_pct:.1f}%, verified {verified})\n", encoding="utf-8")
    # put the winning source's feeds back in web/data (the IBKR comparison build runs last, so web/data would otherwise hold IBKR's)
    import shutil
    src = CMP / ("ibkr" if keep else "yahoo")
    for f in FEEDS:
        if (src / f).exists(): shutil.copy2(src / f, BASE / "web" / "data" / f)
    if missing: print(f"ibkr_compare: feed comparison incomplete, not part of the verdict - missing {', '.join(missing)}")
    print(f"ibkr_compare: {rep['decision']}" + (f" ({'; '.join(why)})" if why else "") + f" | store {stored}/{len(uni)} ({cover:.1f}%) | Yahoo check {len(flagged)}/{n_chk} flagged ({bad_pct:.1f}%)")
    for name, v in feeds.items():
        print(f"  {name}: Yahoo {v['yahoo']} / IBKR {v['ibkr']} ideas, {v['both']} in both; only Yahoo {v['only_yahoo'][:8]}; only IBKR {v['only_ibkr'][:8]}; {len(v['moved'])} stats moved")


if __name__ == "__main__":
    main()
