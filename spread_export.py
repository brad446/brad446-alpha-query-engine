"""spread_export.py -> web/data/ibkr_spd/<KEY>.json - futures CALENDAR SPREAD history for the Query Machine (Brad 2026-10-21: "provide spread
trading data (calendar spreads) to our Query portal ... such as CLZ2026-H2027").

KEY = root + month code + 2-digit year - month code + 2-digit year (CLZ26-H27 = Dec26 minus Mar27, i.e. BUY near / SELL far = 'long the spread').
Source = IBKR's own calendar-spread combo (BAG) daily bars, whatToShow=TRADES (real spread trades - deeper than MIDPOINT: CLZ26-H27 back to
Nov 2017), MIDPOINT fallback. Bars after the near leg's last trade date are dropped. Values are SCALED to the market's usual spread quote
(HO/RB/NG/SI/HG x100 -> cents) so 2-decimal stats keep their precision; each file carries unit, scale and usd_per_unit (per 1 spread).

Pairs per root: consecutive months over the first 12 listed, +2 and +3 months over the first 6, December vs the next December, plus
spread_watch.txt (one per line, e.g. CLZ26-H27 or CLZ25-H26 for an expired one). First build pulls 5 years (active windows start ~1-4 years before expiry); later nights refresh 3 months, 3 requests at a time.
Needs TWS (7496/7497). Nightly after ibkr_hist_export; on demand:  python spread_export.py [CLZ26-H27 ...] | --roots LE,HE | --reindex
"""
import json, sys, re, asyncio
from datetime import datetime, date
from types import SimpleNamespace
from pathlib import Path
BASE = Path(__file__).resolve().parent; sys.path.insert(0, str(BASE))
import ib_fetch                                                   # sets up the asyncio loop ib_async needs on 3.12+
import pandas as pd
from ib_async import IB, Future, Contract, ComboLeg, util

OUT = BASE / "web" / "data" / "ibkr_spd"; WATCH = BASE / "spread_watch.txt"
# root: (exchange, unit after scaling, scale, USD per 1.00 of the IBKR quote per contract)
ROOTS = {"CL": ("NYMEX", "$/bbl", 1, 1000), "HO": ("NYMEX", "¢/gal", 100, 42000), "RB": ("NYMEX", "¢/gal", 100, 42000), "NG": ("NYMEX", "¢/mmBtu", 100, 10000),
         "ZC": ("CBOT", "¢/bu", 1, 50), "ZW": ("CBOT", "¢/bu", 1, 50), "KE": ("CBOT", "¢/bu", 1, 50), "ZS": ("CBOT", "¢/bu", 1, 50),
         "ZL": ("CBOT", "¢/lb", 1, 600), "ZM": ("CBOT", "$/t", 1, 100),
         "GC": ("COMEX", "$/oz", 1, 100), "SI": ("COMEX", "¢/oz", 100, 5000), "HG": ("COMEX", "¢/lb", 100, 25000),
         "LE": ("CME", "¢/lb", 1, 400), "HE": ("CME", "¢/lb", 1, 400)}
MC = "FGHJKMNQUVXZ"
def key_of(root, ym_near, ym_far):
    k = lambda ym: MC[int(ym[4:6]) - 1] + ym[2:4]
    return f"{root}{k(ym_near)}-{k(ym_far)}"
def parse_key(s):
    m = re.match(r"^([A-Z]{2})([FGHJKMNQUVXZ])(?:20)?(\d{1,2})\s*[-/]\s*(?:\1)?([FGHJKMNQUVXZ])(?:20)?(\d{1,2})$", s.strip().upper())
    if not m: return None
    yy = lambda y: 2020 + int(y) if len(y) == 1 else 2000 + int(y)
    return m[1], f"{yy(m[3])}{MC.index(m[2]) + 1:02d}", f"{yy(m[5])}{MC.index(m[4]) + 1:02d}"
LBL = lambda ym: datetime.strptime(ym, "%Y%m").strftime("%b%y")

def activity(c, d, win=60, cap=0.30):
    """ACTIVE window: the first date after which the trailing 60-session share of UNCHANGED closes stays <= 30% to the end. Before that the far
    leg barely traded (CLZ26-H27 was unchanged on 79-95% of 2019-2021 sessions) - testing on it would dilute every statistic."""
    z = [0] + [1 if c[i] == c[i - 1] else 0 for i in range(1, len(c))]; k0 = 0; run = 0
    for i in range(len(c)):
        run += z[i] - (z[i - win] if i >= win else 0)
        if i >= win - 1 and run / win > cap: k0 = i + 1
    k0 = min(k0, len(c) - 1); act = z[k0 + 1:]
    return d[k0], (round(sum(act) / len(act) * 100, 1) if act else None)

def contract(ib, root, exch, ym, cache):
    if (root, ym) in cache: return cache[(root, ym)]
    c = None
    for exp in (False, True):
        try:
            det = ib.reqContractDetails(Future(root, lastTradeDateOrContractMonth=ym, exchange=exch, currency="USD", includeExpired=exp))
        except Exception: det = []
        det = [d for d in det if (d.contractMonth or "")[:6] == ym] or det
        if det: c = det[0].contract; break
    cache[(root, ym)] = c; return c

def combo_hist(ib, root, exch, a, b, dur):
    bag = Contract(symbol=root, secType="BAG", currency="USD", exchange=exch)
    bag.comboLegs = [ComboLeg(conId=a.conId, ratio=1, action="BUY", exchange=exch), ComboLeg(conId=b.conId, ratio=1, action="SELL", exchange=exch)]
    for what in ("TRADES", "MIDPOINT"):
        try:
            bars = ib.reqHistoricalData(bag, endDateTime="", durationStr=dur, barSizeSetting="1 day", whatToShow=what, useRTH=False, formatDate=1)
        except Exception: bars = None
        if bars:
            df = util.df(bars); df.index = pd.to_datetime(df["date"]).dt.tz_localize(None).dt.normalize(); return df, what
        ib.sleep(0.5)
    return None, None

def pairs_for(ib, root, exch, today, cache):
    L = ib_fetch.list_futures(ib, root, exch, today)              # [(conId, lastTrade, localSymbol, YYYYMM)], future-dated, by expiry
    for cid, lt, _ls, ym in L: cache[(root, ym)] = SimpleNamespace(conId=cid, lastTradeDateOrContractMonth=lt)   # no per-month lookups
    yms = [x[3] for x in L]; P = []
    for i in range(min(12, len(yms) - 1)): P.append((yms[i], yms[i + 1]))
    for i in range(min(6, len(yms))):
        for s in (2, 3):
            if i + s < len(yms): P.append((yms[i], yms[i + s]))
    decs = [y for y in yms[:30] if y.endswith("12")]
    for a, b in zip(decs, decs[1:]): P.append((a, b))
    return list(dict.fromkeys(P))

def main():
    if "--reindex" in sys.argv: return reindex()
    ib = IB(); port = ib_fetch.port_open()
    if not port: sys.exit("spread_export: TWS is not running - nothing built.")
    ib.connect("127.0.0.1", port, clientId=34, timeout=20, readonly=True); ib.RequestTimeout = 420   # queued requests wait at IBKR - 90 s timed out HG/SI
    OUT.mkdir(parents=True, exist_ok=True)
    today = date.today().strftime("%Y%m%d"); cache = {}; jobs = []
    only = set(sys.argv[sys.argv.index("--roots") + 1].upper().split(",")) if "--roots" in sys.argv else None
    args = [a for a in sys.argv[1:] if not a.startswith("-") and not (only and a.upper() == ",".join(sorted(only)) or (only and set(a.upper().split(",")) == only))]
    watch = args or ([l.strip() for l in WATCH.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")] if WATCH.exists() else [])
    for w in watch:
        p = parse_key(w)
        if p and p[0] in ROOTS: jobs.append(p)
        else: print(f"  watch line not understood: {w!r}")
    if only: jobs = []
    if not args:
        for root, (exch, *_r) in ROOTS.items():
            if only and root not in only: continue
            try: jobs += [(root, a, b) for a, b in pairs_for(ib, root, exch, today, cache)]
            except Exception as e: print(f"  {root}: listing failed {str(e)[:80]}")
    jobs = list(dict.fromkeys(jobs)); ok = miss = 0
    print(f"spread_export: {len(jobs)} spreads")
    # resolve every leg first (listed months are already cached; watch-list / expired months need a lookup), then fetch CONCURRENTLY:
    # one 10-year combo request takes ~25 s, so 3 at a time (more just queue at IBKR and time out) (IBKR allows up to 50 open historical requests)
    work = []
    for root, ya, yb in jobs:
        exch = ROOTS[root][0]; k = key_of(root, ya, yb)
        a, b = contract(ib, root, exch, ya, cache), contract(ib, root, exch, yb, cache)
        if not (a and b): miss += 1; print(f"  {k}: contract not found"); continue
        f = OUT / f"{k}.json"; old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
        if old and old.get("last_trade", "99") < today: continue                     # expired spread on file: no new bars can exist
        work.append((root, ya, yb, k, a, b, old, "3 M" if old and old.get("what") and old.get("active_from") else "5 Y"))
    async def one(w):
        root, ya, yb, k, a, b, old, dur = w; exch = ROOTS[root][0]
        bag = Contract(symbol=root, secType="BAG", currency="USD", exchange=exch)
        bag.comboLegs = [ComboLeg(conId=a.conId, ratio=1, action="BUY", exchange=exch), ComboLeg(conId=b.conId, ratio=1, action="SELL", exchange=exch)]
        for what in ("TRADES", "MIDPOINT"):
            try: bars = await asyncio.wait_for(ib.reqHistoricalDataAsync(bag, endDateTime="", durationStr=dur, barSizeSetting="1 day", whatToShow=what, useRTH=False, formatDate=1), 400)
            except Exception: bars = None
            if bars: return w, util.df(bars), what
        return w, None, None
    for s0 in range(0, len(work), 3):
        for w, df, what in ib.run(asyncio.gather(*[one(w) for w in work[s0:s0 + 3]])):
            root, ya, yb, k, a, b, old, dur = w; exch, unit, scale, usd = ROOTS[root]; f = OUT / f"{k}.json"
            try:
                if df is None: miss += 1; print(f"  {k}: no bars"); continue
                df.index = pd.to_datetime(df["date"]).dt.tz_localize(None).dt.normalize()
                lt = pd.Timestamp((a.lastTradeDateOrContractMonth or "")[:8]) if len(a.lastTradeDateOrContractMonth or "") >= 8 else None
                if lt is not None: df = df[df.index <= lt]
                if not len(df): miss += 1; print(f"  {k}: no bars before the near leg's expiry"); continue
                new = {str(i.date()): (r.open * scale, r.high * scale, r.low * scale, r.close * scale, float(r.volume)) for i, r in df.iterrows()}
                rows = {}
                if old and old.get("what") == what:
                    for i, d in enumerate(old["d"]): rows[d] = (old["o"][i], old["h"][i], old["l"][i], old["c"][i], old["v"][i])
                rows.update(new); ds = sorted(rows)
                R = lambda j: [round(rows[d][j], 4) for d in ds]
                rec = {"t": k, "root": root, "exch": exch, "near": ya, "far": yb, "label": f"{root} {LBL(ya)}/{LBL(yb)}", "unit": unit, "scale": scale,
                       "usd_per_unit": usd / scale, "last_trade": (a.lastTradeDateOrContractMonth or "")[:8], "what": what,
                       "src": f"IBKR calendar-spread combo ({what}), buy {LBL(ya)} / sell {LBL(yb)}", "built": datetime.now().strftime("%Y-%m-%d %H:%M"),
                       "first": ds[0], "last": ds[-1], "d": ds, "o": R(0), "h": R(1), "l": R(2), "c": R(3), "v": R(4)}
                rec["active_from"], rec["zero_share"] = activity(rec["c"], rec["d"])
                f.write_text(json.dumps(rec, separators=(",", ":")), encoding="utf-8"); ok += 1
            except Exception as e:
                miss += 1; print(f"  {k}: {str(e)[:100]}")
        print(f"  {min(s0 + 3, len(work))}/{len(work)}", flush=True)
    ib.disconnect()
    print(f"spread_export: {ok} built/refreshed, {miss} missed"); reindex()

def reindex():
    today = date.today().strftime("%Y%m%d"); idx = []
    for f in sorted(OUT.glob("*.json")):
        if f.name.startswith("_"): continue
        try: j = json.loads(f.read_text(encoding="utf-8"))
        except Exception: continue
        if "active_from" not in j:
            j["active_from"], j["zero_share"] = activity(j["c"], j["d"]); f.write_text(json.dumps(j, separators=(",", ":")), encoding="utf-8")
        idx.append({"t": j["t"], "label": j["label"], "root": j["root"], "unit": j["unit"], "first": j["first"], "last": j["last"], "n": len(j["d"]),
                    "active_from": j["active_from"], "n_active": len([x for x in j["d"] if x >= j["active_from"]]), "zero_share": j["zero_share"],
                    "close": j["c"][-1], "what": j["what"], "expired": j["last_trade"] < today})
    (OUT / "_index.json").write_text(json.dumps({"built": datetime.now().strftime("%Y-%m-%d %H:%M"), "spreads": idx}, separators=(",", ":")), encoding="utf-8")
    print(f"spread_export: {len(idx)} spreads in the index")

if __name__ == "__main__":
    main()
