"""
Range-Close history builder (for the click-to-analog modal)
===========================================================
For every name in rangeclose_universe.json, precompute its FULL daily
close-in-range signature series + close, and write a compact per-name JSON to
web/data/rc_hist/<TICKER>.json. The Range-Close page lazy-loads one of these
when you click a ticker, then runs the analog query + forward-return study
entirely client-side.

Reuses the shared scan_rangeclose OHLC cache (no re-download). Run WEEKLY
alongside build_rangeclose_universe.py — the historical analog set barely moves
day to day, and the newest (incomplete-forward) bars aren't events yet anyway.

    python build_rc_history.py
"""
import os, sys, json, time
from pathlib import Path
import numpy as np
import pandas as pd

os.environ.setdefault("AQ_INTRADAY", "1")            # load the cached history + short tail, don't re-pull 15y
sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import _scan_fetch

WEB = Path(__file__).parent / "web"
OUT = WEB / "data" / "rc_hist"; OUT.mkdir(parents=True, exist_ok=True)
START_YEAR = 2011                                     # ~15y of analog history is plenty; caps file size
MAX_AGE_DAYS = 6                                      # refresh weekly; self-skip so the nightly can call it cheaply

def _only_symbols():
    """python build_rc_history.py --symbols MTUM SPYV  downloads just those names."""
    if "--symbols" not in sys.argv:
        return []
    i = sys.argv.index("--symbols")
    return [a.strip().upper() for a in sys.argv[i + 1:] if a.strip() and not a.startswith("-")]


ONLY = _only_symbols()

# freshness guard: the analog SET barely moves day to day, and re-emitting 323 files
# would churn 60MB into every nightly deploy. Skip unless stale, --force, or an explicit backfill.
_idx = OUT / "_index.json"
if not ONLY and "--force" not in sys.argv and _idx.exists() and (time.time() - _idx.stat().st_mtime) < MAX_AGE_DAYS * 86400:
    age = (time.time() - _idx.stat().st_mtime) / 86400
    print(f"rc_hist is {age:.1f}d old (< {MAX_AGE_DAYS}d) — skipping. Use --force to rebuild now.")
    sys.exit(0)

def r(x, dp):
    return None if not np.isfinite(x) else round(float(x), dp)

def build_rec(t, df):
    """df has o/h/l/c columns indexed by date → the compact rc_hist record, or None if too short."""
    df = df.dropna()
    df = df[df.index.year >= START_YEAR]
    df = df[df["h"] > df["l"]]
    if len(df) < 60:
        return None
    cprev = df["c"].shift(1)
    rng = df["h"] - df["l"]
    clr = (df["c"] - df["l"]) / rng * 100
    ocl = (df["o"] - df["l"]) / rng * 100
    rngp = rng / cprev * 100
    net = (df["c"] - cprev) / cprev * 100
    hexc = (df["h"] - cprev) / cprev * 100
    lexc = (df["l"] - cprev) / cprev * 100
    m = pd.DataFrame({"clr": clr, "rng": rngp, "net": net, "hexc": hexc,
                      "lexc": lexc, "ocl": ocl, "c": df["c"]}).dropna()
    if len(m) < 60:
        return None
    return {
        "t": t,
        "dates": [d.strftime("%Y-%m-%d") for d in m.index],
        "clr":  [r(v, 1) for v in m["clr"]],
        "rng":  [r(v, 2) for v in m["rng"]],
        "net":  [r(v, 2) for v in m["net"]],
        "hexc": [r(v, 2) for v in m["hexc"]],
        "lexc": [r(v, 2) for v in m["lexc"]],
        "ocl":  [r(v, 1) for v in m["ocl"]],
        "c":    [r(v, 2) for v in m["c"]],
    }

def backfill(symbols):
    """Write rc_hist for names the OHLC cache does not have yet. Yahoo adjusted daily, from 2010.

    ibkr_hist is futures only. An ETF such as MTUM belongs here.
    """
    import yfinance as yf
    symbols = [s.strip().upper() for s in symbols if s.strip()]
    print(f"Backfilling rc_hist for {', '.join(symbols)} (Yahoo adjusted daily, from 2010).")
    wrote = []
    for t in symbols:
        frame = yf.download(t, start="2010-01-01", auto_adjust=True, progress=False)
        if isinstance(getattr(frame, "columns", None), pd.MultiIndex):
            frame.columns = frame.columns.get_level_values(0)
        if frame is None or not len(frame) or "Close" not in getattr(frame, "columns", []):
            print(f"  {t}: no bars returned")
            continue
        df = pd.DataFrame({"o": frame["Open"], "h": frame["High"], "l": frame["Low"], "c": frame["Close"]}).dropna()
        rec = build_rec(t, df)
        if rec is None:
            print(f"  {t}: too short to store")
            continue
        (OUT / f"{t}.json").write_text(json.dumps(rec, separators=(",", ":")), encoding="utf-8")
        wrote.append(t)
        print(f"  {t}: {rec['dates'][0]} .. {rec['dates'][-1]} ({len(rec['dates'])} sessions)")
    if wrote and _idx.exists():
        try:
            idx = json.loads(_idx.read_text(encoding="utf-8"))
        except Exception:
            idx = []
        if isinstance(idx, dict):
            names = set(idx.get("symbols") or [])
            names.update(wrote)
            idx["symbols"] = sorted(names)
            _idx.write_text(json.dumps(idx), encoding="utf-8")
        elif isinstance(idx, list):
            _idx.write_text(json.dumps(sorted(set(idx) | set(wrote))), encoding="utf-8")
    elif wrote:
        (_idx).write_text(json.dumps(sorted(wrote)), encoding="utf-8")
    print("ibkr_hist is futures only. An equity ETF is stored in rc_hist.")
    return wrote


if ONLY:
    backfill(ONLY)
    sys.exit(0)

uni = json.loads((WEB / "data" / "rangeclose_universe.json").read_text(encoding="utf-8"))
tickers = [s for s, _ in uni["stocks"]] + [s for s, _ in uni["etfs"]]
print(f"Building history for {len(tickers)} names (from {START_YEAR})...")

raw = _scan_fetch(sorted(set(tickers)), "scan_rangeclose", True)
H, L, C, O = raw["High"], raw["Low"], raw["Close"], raw["Open"]

built, empty = 0, []
for t in tickers:
    if t not in C.columns: empty.append(t); continue
    rec = build_rec(t, pd.DataFrame({"o": O[t], "h": H[t], "l": L[t], "c": C[t]}))
    if rec is None: empty.append(t); continue
    (OUT / f"{t}.json").write_text(json.dumps(rec, separators=(",", ":")), encoding="utf-8")
    built += 1

# ── commodities: continuous-futures history via IBKR (only when the gateway is up) ──
try:
    import ib_fetch
    if ib_fetch.port_open():
        roots = list(ib_fetch._CONT_EXCH)
        print(f"Building commodity history for {len(roots)} futures via IBKR (15 Y)...")
        cf = ib_fetch.futures_many(roots, duration="15 Y", verbose=True, req_timeout=300)
        if cf is None:
            try:
                import data_events; data_events.record("fetch_miss", "build_rc_history", "ALL futures", "IBKR futures batch returned nothing - every =F history kept its old data")
            except Exception:
                pass
        if cf is not None:
            cO, cH, cL, cC = cf["Open"], cf["High"], cf["Low"], cf["Close"]
            # drop a FORMING Globex bar (range_close / daily_testing rule): before the ~17:15 ET settle - or any time over a weekend -
            # the newest bar is a session still trading (a Sunday-night run read CL=F's Nov 2 bar as a day, 2026-11-01)
            _now = pd.Timestamp.now(); _settle = _now.normalize()                 # machine clock = ET
            if (_now.hour, _now.minute) < (17, 15): _settle -= pd.Timedelta(days=1)
            while _settle.weekday() >= 5: _settle -= pd.Timedelta(days=1)
            _keep = cC.index.normalize() <= _settle
            if not _keep.all():
                print(f"dropped unsettled globex bar(s): {[str(d.date()) for d, k in zip(cC.index, _keep) if not k]}")
                cO, cH, cL, cC = cO[_keep], cH[_keep], cL[_keep], cC[_keep]
            for t in cC.columns:
                rec = build_rec(t, pd.DataFrame({"o": cO[t], "h": cH[t], "l": cL[t], "c": cC[t]}))
                if rec is None: empty.append(t); continue
                # SHORT FETCH (2026-11-02): IBKR served less than 15 Y for this root -> keep the file's rows before the fresh ones (every derived
                # field is row-local except the change from the prior close, which the fresh series already carries from its 2nd row)
                if t.replace("=F", "") in ib_fetch.LAST_SHORT and (OUT / f"{t}.json").exists():
                    old = json.loads((OUT / f"{t}.json").read_text(encoding="utf-8")); first = rec["dates"][0]
                    k = sum(1 for d in old["dates"] if d < first)
                    if k:
                        for key in ("dates", "clr", "rng", "net", "hexc", "lexc", "ocl", "c"): rec[key] = old[key][:k] + rec[key]
                        print(f"  {t}: IBKR served {ib_fetch.LAST_SHORT[t.replace('=F', '')][1]} only - kept {k} older rows from the existing file")
                (OUT / f"{t}.json").write_text(json.dumps(rec, separators=(",", ":")), encoding="utf-8")
                built += 1
                tickers.append(t)                    # so it lands in the clickable index
    else:
        print("IBKR gateway not up — skipping commodity history (run with Desktop/Gateway logged in).")
        try:
            import data_events; data_events.record("fetch_miss", "build_rc_history", "ALL futures", "TWS API not up - the weekly rebuild skipped every =F history")
        except Exception:
            pass
except Exception as _e:
    print("commodity history skipped:", _e)

# index of available tickers, for the page to know which names are clickable
(OUT / "_index.json").write_text(json.dumps(sorted(set(t for t in tickers if (OUT / f"{t}.json").exists()))),
                                 encoding="utf-8")
print(f"Wrote {built} history files to {OUT}  ({len(empty)} skipped: {', '.join(empty[:10])}{'...' if len(empty)>10 else ''})")
