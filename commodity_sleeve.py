"""commodity_sleeve.py - trade-level REPLAY of the commodity momentum sleeve design (research_ride/prereg_commodity_sleeve_2026-12-04.json;
Brad 2026-12-04: 'start design now'). T2 fresh triggers on 15 commodity ETFs -> LONG the ETF / SHORT as 'X vs DBC'; exits E0 fixed (21/63),
E1 trail-21 (max 126), E2 trail-63 (max 252); next-close fills; random-entry placebo per exit; $1M shadow book with caps.
DESIGN + REPLAY ONLY: no desk, no Auto Zone, no size.
    python commodity_sleeve.py        -> research_ride/commodity_sleeve.json
"""
import hashlib, json, sys, tempfile, warnings
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
yf.set_tz_cache_location(tempfile.mkdtemp())
BASE = Path(__file__).resolve().parent; RD = BASE / "research_ride"
PRE = RD / "prereg_commodity_sleeve_2026-12-04.json"; P = json.loads(PRE.read_text(encoding="utf-8"))
UA = ["USO", "UNG", "UGA", "GLD", "SLV", "PPLT", "PALL", "CPER", "DBB", "DBA", "CORN", "WEAT", "SOYB", "DBC", "URA"]
CPX = {t: k for k, v in P["complexes"].items() for t in v}
EXITS = {"E0_fixed": None, "E1_trail21": (21, 126), "E2_trail63": (63, 252)}
H = {"long": 21, "short": 63}; COST = 0.0005; NOTE = 100_000; MAXPOS = 6; MAXCPX = 2; DRAWS = 300
rng = np.random.default_rng(20261204)


def load():
    for _ in range(5):
        C = yf.download(UA, start="2005-01-01", auto_adjust=True, progress=False, threads=False)["Close"]
        if all(t in C and C[t].notna().sum() > 500 for t in UA): break
    C.index = pd.to_datetime(C.index).tz_localize(None)
    return C.dropna(how="all").where(lambda x: x > 0)


def triggers(C):
    ph = C.shift(1).rolling(126, min_periods=120).max(); pl = C.shift(1).rolling(126, min_periods=120).min()
    r63 = C / C.shift(63) - 1; acc = (C / C.shift(31) - 1) - (C.shift(31) / C.shift(63) - 1)
    L = ((C >= ph) & (r63 > 0) & (acc > 0)).astype(bool); S = ((C <= pl) & (r63 < 0) & (acc < 0)).astype(bool)
    fresh = lambda M: M & ~M.shift(1).rolling(10, min_periods=1).max().fillna(0).astype(bool)
    return fresh(L), fresh(S)


def vehicle(C, t, side):
    """(thesis series T that rises when the trade works, return fn(i_entry, i_exit) net of costs, legs)"""
    x = C[t].values; d = C["DBC"].values
    if side == "long":
        return x, (lambda i, j: x[j] / x[i] - 1 - 2 * COST), 1
    if t == "DBC":
        return 1 / d, (lambda i, j: -(d[j] / d[i] - 1) - 2 * COST), 1
    return d / x, (lambda i, j: (d[j] / d[i] - 1) - (x[j] / x[i] - 1) - 4 * COST), 2


def exit_index(T, side, rule):
    """exit index for EVERY entry index i (-1 = no exit inside the data)"""
    n = len(T); out = np.full(n, -1)
    if EXITS[rule] is None:
        j = np.arange(n) + H[side]; out[j < n] = j[j < n]; return out
    N, mx = EXITS[rule]; s = pd.Series(T)
    brk = (s < s.shift(1).rolling(N, min_periods=N).min()).values
    nb = np.full(n + 1, n * 10); k = n * 10
    for j in range(n - 1, -1, -1):
        if brk[j]: k = j
        nb[j] = k
    for i in range(n - 1):
        e = min(nb[i + 1] + 1, i + mx)
        out[i] = e if e < n else -1
    return out


def stats(r):
    r = np.asarray(r, float)
    return {"n": int(len(r)), "win": round(float((r > 0).mean() * 100), 1) if len(r) else None, "mean": round(float(r.mean() * 100), 2) if len(r) else None,
            "med": round(float(np.median(r) * 100), 2) if len(r) else None}


def main():
    C = load(); idx = C.index; n = len(idx); L, S = triggers(C)
    yrs = idx.year.values; since = np.where(idx >= "2020-01-01")[0][0]
    TBL = {}   # (t, side, rule) -> (exit idx array, ret array)
    for t in UA:
        for side in ("long", "short"):
            T, fn, _ = vehicle(C, t, side)
            for rule in EXITS:
                ex = exit_index(T, side, rule); ret = np.full(n, np.nan)
                for i in np.where(ex > 0)[0]:
                    v = fn(i, ex[i])
                    if np.isfinite(v) and np.isfinite(T[i]): ret[i] = v
                TBL[(t, side, rule)] = (ex, ret)
    sig = []   # all fresh triggers, entry = next index
    for side, M in (("long", L), ("short", S)):
        for t in UA:
            for k in np.where(M[t].values)[0]:
                if k + 1 < n: sig.append((k + 1, t, side, k))
    sig.sort()
    res = {"trades": {}, "book": {}, "now": {}}
    for side in ("long", "short"):
        for rule in EXITS:
            for wname, lo in (("since 2020", since), ("full history", 0)):
                S_ = [(i, t) for i, t, sd, k in sig if sd == side and k >= lo]
                r = [TBL[(t, side, rule)][1][i] for i, t in S_]; r = [v for v in r if np.isfinite(v)]
                hold = [TBL[(t, side, rule)][0][i] - i for i, t in S_ if TBL[(t, side, rule)][0][i] > 0]
                # placebo: same count per calendar year, random (ETF, date) with a valid trade, same side / vehicle / exit
                per_year = pd.Series([yrs[i] for i, t in S_ if np.isfinite(TBL[(t, side, rule)][1][i])]).value_counts().to_dict()
                pools = {}
                for y in per_year:
                    m = (yrs == y); m[:lo] = False
                    pools[y] = np.concatenate([TBL[(t, side, rule)][1][np.where(m & np.isfinite(TBL[(t, side, rule)][1]))[0]] for t in UA])
                pm = np.array([np.mean(np.concatenate([rng.choice(pools[y], c) for y, c in per_year.items() if len(pools[y])])) for _ in range(DRAWS)]) if per_year else np.array([np.nan])
                st = stats(r); st.update(hold=round(float(np.mean(hold)), 1) if hold else None, placebo=round(float(pm.mean() * 100), 2),
                                         edge=round(st["mean"] - float(pm.mean() * 100), 2) if st["mean"] is not None else None,
                                         p=round(float((pm >= np.mean(r)).mean()), 3) if r else None)
                res["trades"][f"{side}|{rule}|{wname}"] = st
    # $1M book with caps, per exit rule, from 2007 and from 2020; daily mark-to-market
    for rule in EXITS:
        for wname, lo in (("since 2020", since), ("full history", 0)):
            openp, closed, skipped = [], [], 0; eq = np.zeros(n)
            for i, t, side, k in sig:
                if k < lo: continue
                ex, ret = TBL[(t, side, rule)]
                openp = [p for p in openp if p["x"] > i]
                if len(openp) >= MAXPOS or sum(CPX[p["t"]] == CPX[t] for p in openp) >= MAXCPX or any(p["t"] == t for p in openp):
                    skipped += 1; continue
                T, fn, legs = vehicle(C, t, side); x = ex[i] if ex[i] > 0 else n - 1
                path = np.array([fn(i, j) + (2 * COST * legs if j == i else 0) for j in range(i, x + 1)]) * NOTE
                path = np.nan_to_num(path, nan=0.0)
                eq[i:x + 1] += path; eq[x + 1:] += path[-1]
                p = {"t": t, "side": side, "i": i, "x": x if ex[i] > 0 else 10 ** 9, "pnl": float(path[-1]), "open": ex[i] <= 0}
                openp.append(p); closed.append(p)
            e = eq[lo:]; dd = float((e - np.maximum.accumulate(np.maximum(e, 0))).min())
            dly = np.diff(e) / 1_000_000; shp = float(dly.mean() / dly.std() * np.sqrt(252)) if dly.std() > 0 else None
            byside = {s: round(sum(p["pnl"] for p in closed if p["side"] == s)) for s in ("long", "short")}
            res["book"][f"{rule}|{wname}"] = {"trades": len(closed), "skipped_caps": skipped, "pnl": round(float(e[-1])), "by_side": byside,
                                             "max_dd": round(dd), "sharpe": round(shp, 2) if shp else None, "years": round((n - lo) / 252, 1),
                                             "curve": [[str(idx[lo + j].date()), round(float(e[j]))] for j in range(0, len(e), 5)] + [[str(idx[-1].date()), round(float(e[-1]))]]}
            if wname == "since 2020":
                res["now"][rule] = [{"t": (p["t"] if p["side"] == "long" or p["t"] == "DBC" else f"{p['t']} vs DBC"), "side": p["side"],
                                     "entry": str(idx[p["i"]].date()), "mark_pnl": round(p["pnl"])} for p in closed if p["open"] or p["x"] >= n - 1]
    dbc = {w: round(float(C["DBC"].iloc[-1] / C["DBC"].iloc[lo] - 1) * 100, 1) for w, lo in (("since 2020", since), ("full history", 0))}
    # registered decision
    dec = {}
    for side in ("long", "short"):
        g = lambda r, w: res["trades"][f"{side}|{r}|{w}"]
        best = "E0_fixed"
        for r in ("E1_trail21", "E2_trail63"):
            a, b, af, bf = g(r, "since 2020"), g("E0_fixed", "since 2020"), g(r, "full history"), g("E0_fixed", "full history")
            if a["mean"] - b["mean"] >= 1.0 and a["edge"] > b["edge"] and (af["mean"] - bf["mean"]) > 0 and (best == "E0_fixed" or a["edge"] > g(best, "since 2020")["edge"]):
                best = r
        c = g(best, "since 2020")
        dec[side] = {"exit": best, "viable": bool(c["edge"] > 0 and c["p"] < 0.10), "edge": c["edge"], "p": c["p"]}
    out = {"prereg": str(PRE.relative_to(BASE)), "sha": hashlib.sha256(PRE.read_bytes()).hexdigest(), "built": datetime.now().strftime("%Y-%m-%d %H:%M"),
           "asof": str(idx[-1].date()), "first": str(idx[0].date()), "dbc_bh_pct": dbc, "decision": dec, **res}
    (RD / "commodity_sleeve.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    for k, v in res["trades"].items(): print(f"{k:38s} {v}")
    for k, v in res["book"].items(): print(f"{k:28s} " + str({a: b for a, b in v.items() if a != 'curve'}))
    print("DBC buy-hold %:", dbc); print("DECISION:", dec); print("NOW:", res["now"])


if __name__ == "__main__":
    main()
