"""weak50.py - new 50-day low + weak close (pre-registered: referee/hypotheses/weak_close_50d_low.md, commit 10f06e5, before any result).

LONG trigger: low < every low of the prior 50 sessions AND close in the bottom 10% of the day's range (close sign not required).
SHORT mirror: high > every high of the prior 50 sessions AND close in the top 10% of the range. Judged separately, never pooled.
FRESH universe (the evidence) = top-400 earnings names outside the Range-Close universe + theme_reversals extras (cache/weak50_fresh.pkl).
SEEN universe (Range-Close, where the idea was found) = comparison only.
Outputs: reports/Weak50_<asof>_test.json, reports/Weak50_<asof>.csv (PRIVATE).
"""
import json, math, random, sys
from datetime import date, timedelta
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import tw_model as TWM

LOOK, GAP, HS, PRIMARY, FOCUS = 50, 10, (5, 10, 21), 5, "2023-10-30"
HOL = {"2026-11-26", "2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26"}
EU = {x["t"]: x for x in json.loads((ROOT / "web/data/earnings_universe.json").read_text(encoding="utf-8"))["stocks"]}
RCU = json.loads((ROOT / "web/data/rangeclose_universe.json").read_text(encoding="utf-8"))
RC = [s for s, _ in RCU["stocks"]] + [s for s, _ in RCU["etfs"]]
FN = json.loads((ROOT / "cache/weak50_fresh_names.json").read_text(encoding="utf-8"))
X_SEEN = pd.read_pickle(ROOT / "cache/scan_rangeclose.pkl")
X_FRESH = pd.read_pickle(ROOT / "cache/weak50_fresh.pkl")
SPY = X_SEEN[("Close", "SPY")].dropna()


def load(X, names):
    out = {}
    for t in names:
        if ("Close", t) not in X.columns: continue
        d = X[[("High", t), ("Low", t), ("Close", t)]].dropna(); d.columns = ["h", "l", "c"]
        d = d[(d.h >= d.l) & (d.c > 0)]
        if len(d) < LOOK + 260: continue
        h, l, c = d.h.values, d.l.values, d.c.values
        rng = h - l; clr = np.where(rng > 0, (c - l) / np.where(rng > 0, rng, 1), np.nan)
        pc = np.r_[np.nan, c[:-1]]
        lo50 = pd.Series(l).shift(1).rolling(LOOK, min_periods=LOOK).min().values
        hi50 = pd.Series(h).shift(1).rolling(LOOK, min_periods=LOOK).max().values
        sus = pd.Series(np.abs(c / pc - 1) > .5).rolling(63, min_periods=1).max().values.astype(bool)
        ok = (rng > 0) & ~sus & ~np.isnan(pc) & ~np.isnan(lo50)
        S = {"long": ok & (l < lo50) & (clr <= .1), "short": ok & (h > hi50) & (clr >= .9),
             "long_any": ok & (l < lo50), "short_any": ok & (h > hi50)}
        dates = [x.strftime("%Y-%m-%d") for x in d.index]
        bases = {}
        for k in HS:
            r = (c[k:] / c[:-k] - 1) * 100
            bases[k] = np.where(rng[:-k] > 0, r, np.nan)                 # QC 2026-11-17: zero-range (stale) days out of the base too
        out[t] = dict(S=S, c=c, dates=dates, pos={x: i for i, x in enumerate(dates)}, ok=ok, base=bases)
    return out


def episodes(mask):
    out, last = [], -10 ** 9
    for i in np.flatnonzero(mask):
        if i - last > GAP: out.append(i); last = i
    return out


_BC = {}
def base(D, t, h, sg, since=None, until=None):
    k = (id(D), t, h, sg, since, until)
    if k not in _BC:
        b = D[t]["base"][h]; ds = D[t]["dates"][:len(b)]
        m = np.array([(not since or x >= since) and (not until or x < until) for x in ds])
        bb = b[m] if m.any() else b
        bb = bb[~np.isnan(bb)]
        _BC[k] = float(np.mean(bb * sg > 0)) * 100
    return _BC[k]


def obs(D, key, sg, h, since=None, until=None, names=None):
    """[(t, i, date, hit_minus_base, fav_return)] for each episode."""
    rows = []
    for t, R in D.items():
        if names is not None and t not in names: continue
        for i in episodes(R["S"][key]):
            dt = R["dates"][i]
            if (since and dt < since) or (until and dt >= until) or i + h >= len(R["c"]): continue
            f = (R["c"][i + h] / R["c"][i] - 1) * 100 * sg
            rows.append((t, i, dt, (100.0 if f > 0 else 0.0) - base(D, t, h, sg, since, until), f))
    return rows


def cluster(rows, col=3):
    if not rows: return dict(n=0)
    df = pd.DataFrame([(pd.Timestamp(r[2]).strftime("%G-%V"), r[col]) for r in rows], columns=["wk", "v"])
    g = df.groupby("wk").v.mean(); m, s, k = g.mean(), g.std(ddof=1), len(g)
    tt = m / (s / math.sqrt(k)) if k > 1 and s > 0 else 0.0
    return dict(n=len(df), weeks=k, edge=round(m, 1), t=round(tt, 2), p=round(math.erfc(abs(tt) / math.sqrt(2)), 4))


def same_week_placebo(D, rows, sg, h, draws=100):
    """for every event a random OTHER name on the SAME date (eligible: a valid bar, room for h) -> hit minus its own base."""
    by_date = {}
    for t, R in D.items():
        n = len(R["c"])
        for dt, i in R["pos"].items():
            if i >= LOOK + 1 and i + h < n and R["ok"][i]: by_date.setdefault(dt, []).append(t)
    random.seed(1117); med = []
    for _ in range(draws):
        vals = []
        for t, i, dt, _, _ in rows:
            pool = [x for x in by_date.get(dt, []) if x != t]
            if not pool: continue
            u = random.choice(pool); R = D[u]; j = R["pos"][dt]
            f = (R["c"][j + h] / R["c"][j] - 1) * sg
            vals.append((u, j, dt, (100.0 if f > 0 else 0.0) - base(D, u, h, sg), f))
        med.append(cluster(vals)["edge"] if vals else 0.0)          # QC 2026-11-17: averaged by WEEK, the same way as K1 (was a plain event mean)
    med.sort()
    return dict(median=round(med[len(med) // 2], 1), p5=round(med[int(.05 * len(med))], 1), p95=round(med[int(.95 * len(med))], 1))


def spy_adj(D, rows, sg, h):
    sp = SPY; ex = []
    for t, i, dt, _, _ in rows:
        R = D[t]; d1 = R["dates"][i + h]
        if dt in sp.index.strftime("%Y-%m-%d") and d1 in sp.index.strftime("%Y-%m-%d"):
            a, b = sp.loc[dt], sp.loc[d1]
            ex.append(((R["c"][i + h] / R["c"][i] - 1) - (b / a - 1)) * 100 * sg)
    if not ex: return dict(n=0)
    return dict(n=len(ex), hit=round(float(np.mean(np.array(ex) > 0)) * 100, 1), median=round(float(np.median(ex)), 2))


SPYD = set(SPY.index.strftime("%Y-%m-%d"))
FRESH = load(X_FRESH, FN["fresh"] + FN["theme_extra"])
CASH = {"BIL", "SGOV", "SHV", "USFR", "TFLO", "MINT", "JPST", "BOXX"}          # near-monotonic T-bill / cash funds (QC 2026-11-17)
SEEN = load(X_SEEN, [t for t in RC if t not in CASH])
print(f"fresh names tested {len(FRESH)}, seen {len(SEEN)}; bars to {X_FRESH.index[-1].date()} / {X_SEEN.index[-1].date()}")
OUT = {"prereg": "referee/hypotheses/weak_close_50d_low.md @ 10f06e5", "primary_h": PRIMARY}
for side, sg in (("long", 1), ("short", -1)):
    R = {}
    rows = obs(FRESH, side, sg, PRIMARY)
    R["K1"] = cluster(rows)
    R["K1_mean_fav_return_pct_weekly"] = cluster(rows, 4)
    R["K1_mean_fav_return_pct_per_event"] = round(float(np.mean([r[4] for r in rows])), 2) if rows else None
    R["K1_per_event_hit_edge"] = round(float(np.mean([r[3] for r in rows])), 2) if rows else None
    for h in (10, 21): R[f"K1_h{h}"] = cluster(obs(FRESH, side, sg, h))
    R["K2_same_week_placebo"] = same_week_placebo(FRESH, rows, sg, PRIMARY)
    R["K3_any_50d_extreme"] = cluster(obs(FRESH, side + "_any", sg, PRIMARY))
    R["K4_vs_SPY"] = spy_adj(FRESH, rows, sg, PRIMARY)
    R["K5_recent"] = cluster(obs(FRESH, side, sg, PRIMARY, since=FOCUS))
    R["K5_older"] = cluster(obs(FRESH, side, sg, PRIMARY, until=FOCUS))
    adr = {t for t in FRESH if (EU.get(t) or {}).get("country", "United States") != "United States"}
    R["K5_US"] = cluster([r for r in rows if r[0] not in adr]); R["K5_nonUS"] = cluster([r for r in rows if r[0] in adr])
    yrs = {}
    for r in rows: yrs.setdefault(r[2][:4], []).append(r[3])
    R["K5_years"] = {y: round(float(np.mean(v)), 1) for y, v in sorted(yrs.items())}
    R["K5_years_positive"] = f"{sum(v > 0 for v in R['K5_years'].values())} of {len(R['K5_years'])}"
    R["SEEN_K1"] = cluster(obs(SEEN, side, sg, PRIMARY)); R["SEEN_K3"] = cluster(obs(SEEN, side + "_any", sg, PRIMARY))
    k1, k2, k3, rec = R["K1"], R["K2_same_week_placebo"], R["K3_any_50d_extreme"], R["K5_recent"]
    fails = [m for m, bad in ((f"edge {k1['edge']:+.1f} < +3 or p {k1['p']} >= 0.10", k1["edge"] < 3 or k1["p"] >= .10),
                              (f"edge over same-week placebo {k1['edge'] - k2['median']:+.1f} < +2", k1["edge"] - k2["median"] < 2),
                              (f"edge over any 50d extreme {k1['edge'] - k3['edge']:+.1f} < +2", k1["edge"] - k3["edge"] < 2),
                              (f"since Oct 30 2023 edge {rec.get('edge', 0):+.1f} <= 0", rec.get("edge", 0) <= 0)) if bad]
    R["verdict"] = ("KILLED: " + "; ".join(fails)) if fails else "SURVIVES every pre-registered test"
    OUT[side] = R
    print(f"\n== {side.upper()} ==\n" + json.dumps(R, indent=1))

# ---- today's triggers --------------------------------------------------------------------------------------------------------
asof = X_SEEN.index[-1].strftime("%Y-%m-%d")
try: NAV = float(json.loads((ROOT / "live/account.json").read_text(encoding="utf-8")).get("nlv") or 0)
except Exception: NAV = 0.0
POS = (json.loads((ROOT / "live/positions.json").read_text(encoding="utf-8")) or {}).get("positions", [])
EC = json.loads((ROOT / "web/data/earnings_calendar.json").read_text(encoding="utf-8")).get("names", {})


def bdays(d0, n):
    d = date.fromisoformat(d0); k = 0
    while k < n:
        d += timedelta(days=1)
        if d.weekday() < 5 and d.isoformat() not in HOL: k += 1
    return d.isoformat()


rows = []
for uni, D in (("fresh", FRESH), ("seen", SEEN)):
    for t, R in D.items():
        if R["dates"][-1] != asof: continue
        for side, sg in (("long", 1), ("short", -1)):
            if not R["S"][side][-1]: continue
            ev = [(R["dates"][i], (R["c"][i + PRIMARY] / R["c"][i] - 1) * 100) for i in episodes(R["S"][side]) if i + PRIMARY < len(R["c"])]
            rec = dict(n=len(ev), passed=False)
            if len(ev) >= 8:
                vals = [v for _, v in ev]; wts = [TWM.tw(d) for d, _ in ev]
                favm, favw, p25, p75, neff = TWM.wstats(vals, wts, sg)
                b = R["base"][PRIMARY]; bd = [x for x, v in zip(R["dates"], b) if not np.isnan(v)]; b = b[~np.isnan(b)]; _, bfw, _, _, _ = TWM.wstats(list(b), [TWM.tw(x) for x in bd], sg)
                ok, edge, pv = TWM.truth(favw, bfw, neff)
                rec = dict(n=len(ev), neff=round(neff, 1), win=round(favw, 1), win_unweighted=round(sum(v * sg > 0 for v in vals) / len(vals) * 100, 1),
                           base=round(bfw, 1), edge=edge, p=round(pv, 3), med=round(favm, 2), passed=bool(ok and favm > 0))
            exit_d = bdays(asof, PRIMARY)
            nx = ((EC.get(t) or {}).get("next") or {}).get("date")
            earn = bool(nx and asof < nx <= exit_d)
            hb = "; ".join(f"{p['symbol']} {'long' if p['qty'] > 0 else 'short'} {abs(p['qty']):g} {p['sec_type']}" for p in POS if p.get("symbol") == t and p.get("qty"))
            killed = OUT[side]["verdict"].startswith("KILLED")
            sz = TWM.blend_size(rec["win"], rec["base"], rec["neff"], rec["med"]) if rec.get("passed") and not killed else dict(blend=0.0, tier="none")
            why = [w for w, bad in ((f"{side} side KILLED in the pre-registered test - ledger only", killed), ("fails the house test", not rec.get("passed")),
                                    ("Brier size 0", rec.get("passed") and not killed and sz["blend"] <= 0), ("earnings in the hold", earn)) if bad]
            px = float(R["c"][-1])
            row = dict(tier="TRADE" if not why else ("WATCH" if rec.get("passed") else "NO TRADE"), symbol=t, universe=uni, side=side, trigger_date=asof,
                       ref_close=round(px, 2), hold_sessions=PRIMARY, exit_date=exit_d, episodes=rec.get("n"), eff_n=rec.get("neff"), win_pct=rec.get("win"),
                       win_unweighted=rec.get("win_unweighted"), base_pct=rec.get("base"), edge_pts=rec.get("edge"), p=rec.get("p"), median_pct=rec.get("med"),
                       size_pct_nav=round(sz["blend"] * 100, 1), earnings_next=nx or "", held=hb, why_not=", ".join(why))
            if row["tier"] == "TRADE":
                sh = int(sz["blend"] * NAV / px) if NAV else 0
                m = (1.04, 1.08, 1.12, 1.16) if sg > 0 else (.96, .92, .88, .84); s_ = (.97, .94) if sg > 0 else (1.03, 1.06)
                row.update(shares=sh, t1=round(px * m[0], 2), t2=round(px * m[1], 2), t3=round(px * m[2], 2), t4=round(px * m[3], 2),
                           l1=round(px * s_[0], 2), l2=round(px * s_[1], 2))
            rows.append(row)
order = {"TRADE": 0, "WATCH": 1, "NO TRADE": 2}
rows.sort(key=lambda r: (order[r["tier"]], -((r["edge_pts"] or -99))))
df = pd.DataFrame(rows)
cp = ROOT / "reports" / f"Weak50_{asof}.csv"
df.to_csv(cp, index=False)
OUT["asof"] = asof; OUT["triggers_today"] = len(df)
(ROOT / "reports" / f"Weak50_{asof}_test.json").write_text(json.dumps(OUT, indent=1), encoding="utf-8")
print(f"\n{asof}: {len(df)} triggers today")
if len(df): print(df[[c for c in ["tier", "symbol", "universe", "side", "episodes", "win_pct", "win_unweighted", "base_pct", "edge_pts", "p", "median_pct", "size_pct_nav", "why_not"] if c in df]].to_string())
print("saved", cp)
