"""range_reversal50.py - Range-Close Completed Reversals with a 50-day extreme (Brad 2026-11-17).

Brad: "any stock that reversed to finish in the top/bottom 90 or 10% of its daily range, corresponding must be positive close if top of range
and negative close if bottom of range; and traded to a new 50 day high or low intraday in that same session ... deliver a CSV with best trade ideas".

TRIGGER (my reading: a REVERSAL, so the extreme is on the opposite side of the close)
  bull: low < every low of the prior 50 sessions AND close in the top 10% of the day's range AND close > prior close
  bear: high > every high of the prior 50 sessions AND close in the bottom 10% of the range AND close < prior close
Universe = the Range-Close universe (web/data/rangeclose_universe.json, 250 stocks + 75 ETFs), OHLC from cache/scan_rangeclose.pkl
(the same bars range_close.py uses). Episodes: same name + side within 10 sessions counts once. Horizons 5 / 10 / 21 sessions.

PRE-REGISTERED (written before any result was seen)
  K1 pooled hit-rate edge over each name's own base at 10 sessions, one observation per calendar week per side, t-test
  K2 random-date placebo (same names, same counts, 200 draws) -> percentile of K1
  K3 the wrinkle vs the plain Completed Reversal (no 50-day condition) - does the 50-day extreme add anything?
  K4 control: a 50-day extreme that did NOT reverse (closed in the far 10% of the range the same way)
  K5 recent (since Oct 30 2023) vs older
  KILL: K1 edge < +3 pts or p >= 0.10, or the wrinkle does not beat the plain reversal by >= 2 pts at 10 sessions.
  TRADE: the name's own house test (tw_model: time-weighted, edge >= 5 pts and p < 0.10 on effective n, best of 5/10/21, median > 0)
         + Brier size > 0 + no earnings in the hold + not against the book. Fails = no size, no levels (house rule).
Outputs (PRIVATE - live NLV sizes): reports/Range_Reversal50_<asof>.csv (ideas), reports/Range_Reversal50_<asof>_test.json (kill tests).
"""
import json, math, sys, random
from datetime import date, timedelta
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import tw_model as TWM

LOOK, GAP, HS, PRIMARY, FRESH = 50, 10, (5, 10, 21), 10, 3
FOCUS = "2023-10-30"
U = json.loads((ROOT / "web/data/rangeclose_universe.json").read_text(encoding="utf-8"))
CLS = {**{s: "Stock" for s, _ in U["stocks"]}, **{s: "ETF" for s, _ in U["etfs"]}}
X = pd.read_pickle(ROOT / "cache/scan_rangeclose.pkl")
NAMES = [t for t in CLS if ("Close", t) in X.columns]
print(f"universe {len(CLS)} (cap-ranked {U['asof']}), with bars {len(NAMES)}; bars {X.index[0].date()} .. {X.index[-1].date()}")


def series(t):
    d = X[[("Open", t), ("High", t), ("Low", t), ("Close", t)]].dropna()
    d.columns = ["o", "h", "l", "c"]
    return d[(d.h >= d.l) & (d.c > 0)]


def signals(d):
    h, l, c = d.h.values, d.l.values, d.c.values; n = len(c)
    rng = h - l; clr = np.where(rng > 0, (c - l) / np.where(rng > 0, rng, 1), np.nan)
    pc = np.r_[np.nan, c[:-1]]
    lo50 = pd.Series(l).shift(1).rolling(LOOK, min_periods=LOOK).min().values
    hi50 = pd.Series(h).shift(1).rolling(LOOK, min_periods=LOOK).max().values
    mv = np.abs(c / pc - 1)
    sus = pd.Series(mv > .5).rolling(63, min_periods=1).max().values.astype(bool)     # data suspect: a >50% day in the last 63 sessions
    ok = (rng > 0) & ~sus & ~np.isnan(pc)
    S = {
        "bull": ok & (l < lo50) & (clr >= .9) & (c > pc),
        "bear": ok & (h > hi50) & (clr <= .1) & (c < pc),
        "bull_plain": ok & (l < pc) & (clr >= .9) & (c > pc),            # the existing Completed Reversal (range_close._strict_dir)
        "bear_plain": ok & (h > pc) & (clr <= .1) & (c < pc),
        "bull_noreverse": ok & (l < lo50) & (clr <= .1),                  # control: new 50d low that closed near the low
        "bear_noreverse": ok & (h > hi50) & (clr >= .9),
    }
    return S, c


def episodes(mask):
    out, last = [], -10 ** 9
    for i in np.flatnonzero(mask):
        if i - last > GAP: out.append(i)
        last = i if i - last > GAP else last
    return out


def fwd(c, i, h):
    return (c[i + h] / c[i] - 1) * 100 if i + h < len(c) else None


DATA = {}
for t in NAMES:
    d = series(t)
    if len(d) < LOOK + 260: continue
    S, c = signals(d)
    dates = [x.strftime("%Y-%m-%d") for x in d.index]
    base = {h: (c[h:] / c[:-h] - 1) * 100 for h in HS}
    DATA[t] = dict(d=d, S=S, c=c, dates=dates, base=base)
print(f"names tested {len(DATA)}")
SIDE = {"bull": 1, "bear": -1}


_BC = {}
def _base(t, h, sg, since, until):
    k = (t, h, sg, since, until)
    if k not in _BC:
        D = DATA[t]; b = D["base"][h]; ds = D["dates"][:len(b)]
        m = np.array([(not since or x >= since) and (not until or x < until) for x in ds])
        bb = b[m] if m.any() else b
        _BC[k] = (float(np.mean(bb * sg > 0)) * 100, float(np.mean(bb)) * sg)
    return _BC[k]


def pooled(kind, h=PRIMARY, since=None, until=None, cls=None, ev_override=None):
    """pooled hit-rate edge vs each name's own base (unweighted), one obs per calendar week per side."""
    rows = []
    for t, D in DATA.items():
        if cls and CLS[t] != cls: continue
        for side in ("bull", "bear"):
            key = side + ("" if kind == "wrinkle" else "_" + kind)
            idx = ev_override[(t, side)] if ev_override else episodes(D["S"][key])
            sg = SIDE[side]; b = D["base"][h]
            for i in idx:
                dt = D["dates"][i]
                if (since and dt < since) or (until and dt >= until): continue
                f = fwd(D["c"], i, h)
                if f is None: continue
                bw, bm = _base(t, h, sg, since, until)     # the name's own base over the SAME period (each period vs its own normal)
                wk = pd.Timestamp(dt).strftime("%G-%V")
                rows.append((wk, side, (100.0 if f * sg > 0 else 0.0) - bw, f * sg - bm))
    if not rows: return dict(n=0)
    df = pd.DataFrame(rows, columns=["wk", "side", "hit_x", "ret_x"])
    g = df.groupby(["wk", "side"])[["hit_x", "ret_x"]].mean()
    m, s, k = g.hit_x.mean(), g.hit_x.std(ddof=1), len(g)
    tstat = m / (s / math.sqrt(k)) if k > 1 and s > 0 else 0.0
    p = math.erfc(abs(tstat) / math.sqrt(2))
    return dict(n=len(df), weeks=k, hit_edge=round(m, 1), ret_edge=round(g.ret_x.mean(), 2), t=round(tstat, 2), p=round(p, 4))


# ---- kill tests --------------------------------------------------------------------------------------------------------------
TEST = {"primary_h": PRIMARY, "spec": __doc__.split("PRE-REGISTERED")[0].strip()}
for h in HS:
    TEST[f"K1_h{h}"] = pooled("wrinkle", h)
    TEST[f"K3_plain_h{h}"] = pooled("plain", h)
    TEST[f"K4_noreverse_h{h}"] = pooled("noreverse", h)
    for side in ("bull", "bear"):
        pass
for cls in ("Stock", "ETF"):
    TEST[f"K1_{cls}_h{PRIMARY}"] = pooled("wrinkle", PRIMARY, cls=cls)
TEST["K5_recent"] = pooled("wrinkle", PRIMARY, since=FOCUS)
TEST["K5_older"] = pooled("wrinkle", PRIMARY, until=FOCUS)
# by side (bull / bear separately) at the primary horizon
for side in ("bull", "bear"):
    ev = {(t, s): (episodes(D["S"][side]) if s == side else []) for t, D in DATA.items() for s in ("bull", "bear")}
    TEST[f"K1_{side}_h{PRIMARY}"] = pooled("wrinkle", PRIMARY, ev_override=ev)
    for since, lab in ((FOCUS, "recent"), (None, "all")):
        TEST[f"K1_{side}_{lab}_h{PRIMARY}"] = pooled("wrinkle", PRIMARY, since=since, ev_override=ev)
# K2 placebo: same names, same episode counts, random dates (eligible sessions: 50 warm-up, room for the horizon)
random.seed(17)
real = TEST[f"K1_h{PRIMARY}"]["hit_edge"]; draws = []
for _ in range(200):
    ev = {}
    for t, D in DATA.items():
        N = len(D["c"])
        for side in ("bull", "bear"):
            k = len(episodes(D["S"][side]))
            ev[(t, side)] = sorted(random.sample(range(LOOK + 1, N - PRIMARY), k)) if k else []
    draws.append(pooled("wrinkle", PRIMARY, ev_override=ev)["hit_edge"])
draws.sort()
TEST["K2_placebo"] = dict(real=real, placebo_median=draws[100], placebo_p95=draws[189], pctile=round(sum(x < real for x in draws) / len(draws) * 100))
k1, k3 = TEST[f"K1_h{PRIMARY}"], TEST[f"K3_plain_h{PRIMARY}"]
TEST["verdict"] = ("KILLED" if (k1["hit_edge"] < 3 or k1["p"] >= .10 or k1["hit_edge"] - k3["hit_edge"] < 2) else "SURVIVES") + \
    f" at {PRIMARY} sessions: edge {k1['hit_edge']:+.1f} pts (p {k1['p']}), plain reversal {k3['hit_edge']:+.1f}, placebo pctile {TEST['K2_placebo']['pctile']}"
print(json.dumps(TEST, indent=1)[:6000])

# ---- today's triggers -> ideas -----------------------------------------------------------------------------------------------
asof = X.index[-1].strftime("%Y-%m-%d")
try: NAV = float(json.loads((ROOT / "live/account.json").read_text(encoding="utf-8")).get("nlv") or 0)
except Exception: NAV = 0.0
try: POS = json.loads((ROOT / "live/positions.json").read_text(encoding="utf-8")).get("positions", [])
except Exception: POS = []
try: EC = json.loads((ROOT / "web/data/earnings_calendar.json").read_text(encoding="utf-8")).get("names", {})
except Exception: EC = {}


HOL = {"2026-11-26", "2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05"}   # NYSE (QC 2026-11-17: Thanksgiving was counted)


def bdays(d0, n):
    d = date.fromisoformat(d0); k = 0
    while k < n:
        d += timedelta(days=1)
        if d.weekday() < 5 and d.isoformat() not in HOL: k += 1
    return d.isoformat()


def name_test(t, side):
    D = DATA[t]; sg = SIDE[side]; idx = episodes(D["S"][side]); best = first = None
    for h in HS:
        ev = [(D["dates"][i], fwd(D["c"], i, h)) for i in idx]; ev = [e for e in ev if e[1] is not None]
        if len(ev) < 8: continue
        vals = [v for _, v in ev]; wts = [TWM.tw(dt) for dt, _ in ev]
        favm, favw, p25, p75, neff = TWM.wstats(vals, wts, sg)
        b = D["base"][h]; bd = D["dates"][:len(b)]
        _, bfw, _, _, _ = TWM.wstats(list(b), [TWM.tw(x) for x in bd], sg)
        ok, edge, pv = TWM.truth(favw, bfw, neff)
        uw = sum(1 for v in vals if v * sg > 0) / len(vals) * 100
        rec = dict(h=h, n=len(ev), neff=round(neff, 1), win=round(favw, 1), win_unweighted=round(uw, 1), base=round(bfw, 1), edge=edge, p=round(pv, 3), med=round(favm, 2),
                   p25=round(p25, 2), p75=round(p75, 2), passed=bool(ok and favm > 0),
                   focus=TWM.focus_txt(TWM.focus(ev, list(zip(bd, b)), sg)))
        if first is None or h == PRIMARY: first = rec
        if rec["passed"] and (best is None or abs(favm) * edge > abs(best["med"]) * best["edge"]): best = rec
    return best or first or dict(n=len(idx), passed=False)


def held(t):
    return "; ".join(f"{p['symbol']} {'long' if p['qty'] > 0 else 'short'} {abs(p['qty']):g} {p['sec_type']}" for p in POS if p.get("symbol") == t and p.get("qty"))


rows = []
KILLED = TEST["verdict"].startswith("KILLED")
for t, D in DATA.items():
    N = len(D["c"])
    if D["dates"][-1] != asof: continue                    # stale series (QC: EA ends Aug 4, KVUE Oct 30) never reads as fresh
    for side in ("bull", "bear"):
        hits = [i for i in np.flatnonzero(D["S"][side]) if i >= N - FRESH]
        if not hits: continue
        i = hits[-1]; ago = N - 1 - i; sg = SIDE[side]
        r = D["d"].iloc[i]; rng = r.h - r.l
        T = name_test(t, side)
        px = float(D["c"][-1])
        h = T.get("h", PRIMARY); exit_d = bdays(D["dates"][i], h)   # the study's returns run from the TRIGGER close
        nx = ((EC.get(t) or {}).get("next") or {}).get("date")
        earn = bool(nx and asof < nx <= exit_d)
        ret = np.diff(np.log(D["c"][-253:])); vol = float(np.std(ret) * math.sqrt(252) * 100)
        sz = TWM.blend_size(T["win"], T["base"], T["neff"], T["med"]) if T.get("passed") else dict(blend=0.0, tier="skip", brier=0, kelly=0)
        hb = held(t)
        against = bool(hb) and ((side == "bull" and " short " in f" {hb} ") or (side == "bear" and " long " in f" {hb} " and "STK" in hb))
        why = [w for w, bad in (("pattern KILLED in the pooled test - ledger only", KILLED), ("fails the house test", not T.get("passed")), ("Brier size 0", T.get("passed") and sz["blend"] <= 0),
                                ("earnings in the hold", earn), ("against the book", against), ("trigger was %d sessions ago" % ago, ago > 0)) if bad]
        tier = "TRADE" if not why else ("WATCH" if T.get("passed") else "NO TRADE")
        if KILLED: sz = dict(blend=0.0, tier="none (killed)")        # QC 2026-11-17: a killed pattern carries no size (house rule)
        if ago > 0 and tier == "TRADE": tier = "WATCH"
        row = dict(tier=tier, symbol=t, cls=CLS[t], side=side, trigger_date=D["dates"][i], sessions_ago=ago,
                   trigger=f"{'new 50d low' if side == 'bull' else 'new 50d high'} {r.l if side == 'bull' else r.h:.2f}, closed {((r.c - r.l) / rng * 100):.0f}% of range, "
                           f"{(r.c / D['c'][i - 1] - 1) * 100:+.2f}% on the day",
                   ref_close=round(px, 2), hold_sessions=h, exit_date=exit_d, episodes=T.get("n"), eff_n=T.get("neff"), win_pct=T.get("win"), win_unweighted=T.get("win_unweighted"),
                   base_pct=T.get("base"), edge_pts=T.get("edge"), p=T.get("p"), median_pct=T.get("med"), p25=T.get("p25"), p75=T.get("p75"),
                   recent=T.get("focus", ""), vol_1y=round(vol), earnings_next=nx or "", size_pct_nav=round(sz["blend"] * 100, 1), size_tier=sz["tier"],
                   held=hb, why_not=", ".join(why))
        if tier == "TRADE":
            sh = int(sz["blend"] * NAV / px) if NAV else 0
            m = (1.04, 1.08, 1.12, 1.16) if sg > 0 else (.96, .92, .88, .84); s_ = (.97, .94) if sg > 0 else (1.03, 1.06)
            row.update(shares=sh, t1=round(px * m[0], 2), t2=round(px * m[1], 2), t3=round(px * m[2], 2), t4=round(px * m[3], 2),
                       l1=round(px * s_[0], 2), l2=round(px * s_[1], 2), loss_both_stops_usd=round(sh * px * (.03 * .2 + .06 * .8)))
            try:
                import option_picker as OP
                kind = "debit" if vol >= 30 else "credit"
                s, w = OP.pick(t, "long" if sg > 0 else "short", kind, exit_d, NAV, sz["blend"])
                row["option"] = (f"{s['label']} {s['expiry']} - {s['note']} {s['contracts']} contracts, max loss ${s['max_loss_usd']:,}" if s else f"no liquid spread ({w}) - trade the stock")
            except Exception as e:
                row["option"] = f"option chain not read ({e})"
        rows.append(row)
order = {"TRADE": 0, "WATCH": 1, "NO TRADE": 2}
rows.sort(key=lambda r: (order[r["tier"]], r["sessions_ago"], -((r["edge_pts"] or -99) * abs(r["median_pct"] or 0))))
cols = ["tier", "symbol", "cls", "side", "trigger_date", "sessions_ago", "trigger", "ref_close", "hold_sessions", "exit_date", "episodes", "eff_n",
        "win_pct", "win_unweighted", "base_pct", "edge_pts", "p", "median_pct", "p25", "p75", "recent", "size_pct_nav", "size_tier", "shares", "option",
        "t1", "t2", "t3", "t4", "l1", "l2", "loss_both_stops_usd", "vol_1y", "earnings_next", "held", "why_not"]
out = ROOT / "reports" / f"Range_Reversal50_{asof}.csv"
df = pd.DataFrame(rows, columns=cols)
try: df.to_csv(out, index=False)
except PermissionError:
    out = out.with_name(out.stem + "_new.csv"); df.to_csv(out, index=False)
TEST["caveats"] = ["survivorship: the Aug 27 2026 cap-ranked universe applied back to 2010 (flatters longs, hurts shorts)",
                   "placebo draws dates uniformly; real events cluster by week, so its spread understates the real null",
                   "10-session returns overlap across consecutive weeks: pooled t-stats are inflated (conservative for a kill)",
                   "per-name test = best of 5/10/21 over ~650 name-sides, no multiplicity correction: passes are leads"]
TEST["asof"] = asof; TEST["ideas"] = {k: int((df.tier == k).sum()) for k in order}
(ROOT / "reports" / f"Range_Reversal50_{asof}_test.json").write_text(json.dumps(TEST, indent=1), encoding="utf-8")
print(f"\n{asof}: {len(df)} triggers in the last {FRESH} sessions -> " + ", ".join(f"{k} {v}" for k, v in TEST["ideas"].items()))
print(df[["tier", "symbol", "side", "trigger_date", "episodes", "win_pct", "base_pct", "edge_pts", "p", "median_pct", "hold_sessions", "size_pct_nav", "why_not"]].to_string())
print("saved", out)
