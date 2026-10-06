"""ma_stretch_lab.py - the MA STRETCH LAB: total odds for MA-stretch setups, with the honesty gates (Brad 2026-10-06: "I am trying to get
more into the total odds ideas around MA stretch ... how do we create MA stretch modeling for potential trades").

UNIVERSE   web/data/rc_hist (~358 stocks, ETFs, futures; daily closes 2011+).
STRETCH    for the 21 / 65 / 200-day SMA: distance = close / SMA - 1, ranked against the name's OWN trailing 756 sessions (today included, no
           look-ahead) -> a 0-100 percentile per leg. A leg is HOT high at >= 95, hot low at <= 5.
EVENT      LEVEL L2 = >= 2 legs hot on the same side; L3 = all 3. One entry per episode: the first day of the state after >= 10 sessions
           without it (overlapping days are one event, not ten).
TOTAL ODDS for every name x side x level x horizon (5 / 10 / 21 / 63 sessions): P(up), median, 25th / 75th percentile, the median worst
           excursion inside the window (MAE, in the trade's direction), and the name's own BASE P(up) over the same window - plus a
           regime split (events since the War-26 stop point, 2026-03-01).
VERDICT    decided on TRAIN data only (events before 2023-01-01), shrunk toward the universe pool on the same side/level/horizon
           (lambda = n / (n + 10)):  FADE  = the stretch reverses (low -> up, high -> down) by >= 5 pts of P(up) over base with the median
           agreeing;  MOMENTUM = it keeps going by the same margin;  otherwise no verdict. Fade vs momentum is MEASURED, never assumed.
GATES      (1) multiple testing: a one-sided binomial p of the name's train wins vs its base, Benjamini-Hochberg across EVERY cell tested
           -> q <= 0.20;  (2) out of sample: 2023+ events must win in the verdict's direction more often than that window's base
           (>= 3 events, else 'thin');  (3) >= 8 train events.
TRADE      admitted setups only: the horizon with the best shrunk edge -> direction, house Kelly / Brier / Blend (ratio_regime.size), a
           structure (<= 10 sessions: stock / futures; longer: credit spread in the trade's direction on low-vol names, wide 8-16% debit
           spread on higher-vol names - Brad's preferences; options priced at deploy), exits (take profit as the stretch normalises:
           21d leg back inside its 25-75th pct; stop = the name's 90th-pct MAE; time = horizon), Portfolio Margin estimate.
           SHADOW FIRST: the trades feed the Auto Zone book 'stretchlab' only; nothing reaches the desk until it earns it (Protocols tab).

Writes web/data/stretch_lab.json (board, trades, pooled odds), web/data/stretch_lab_lib.json (every name's odds, for the page's lookup)
and web/stretch_lab.html (TESTING nav).   python ma_stretch_lab.py   (nightly, after build_rc_history.py)
"""
import json, math, sys, warnings
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import binom
warnings.filterwarnings("ignore"); sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).resolve().parent
D = BASE / "web" / "data"; H_DIR = D / "rc_hist"
MAS, LOOK, HOT, GAP = (21, 65, 200), 756, 95.0, 10
HS = (5, 10, 21, 63)
SPLIT, REGIME = pd.Timestamp("2023-01-01"), pd.Timestamp("2026-03-01")
EDGE, Q_MAX, N_MIN, N_OOS = 5.0, 0.20, 8, 3
BROAD = {"SPY", "QQQ", "DIA", "IWB", "IWM", "IWF", "IWD", "RSP", "VOO", "IVV", "VTI", "MDY"}
BONDS = {"AGG", "BND", "BSV", "BIV", "BLV", "GOVT", "IEF", "IEI", "TLT", "SHY", "MBB", "MUB", "VCIT", "VCSH", "VGIT", "VGSH", "VGLT", "LQD", "HYG",
         "JNK", "TIP", "SCHO", "SCHR", "SCHZ", "EMB", "IGSB", "IGIB", "VTEB", "JPST", "USHY", "SPSB", "BIL", "SGOV", "SHV", "VMBS", "SPTL", "SPTI"}
MIN_VOL = 0.03          # cash-like instruments (T-bill ETFs) 'stretch' on their distribution drops - not a signal
GROUPS = ("stocks", "equity_etfs", "bond_etfs", "futures")


def group_of(t, etfs):
    if t.endswith("=F"): return "futures"
    if t in BONDS: return "bond_etfs"
    if t in etfs: return "equity_etfs"
    return "stocks"


def group_tests(names, groups):
    """GROUP-LEVEL odds - the honest sample. Events pooled across a group's names, ONE observation per event WEEK (the mean forward return of
    every name that triggered that week: same-week events are one market move, not n independent ones). Base = the same statistic on every
    week (the group's average forward return from each week's last session). Verdict on TRAIN clusters; BH across the group cells; OOS on 2023+."""
    out = {}
    for g in GROUPS:
        members = [t for t in names if groups[t] == g]
        if len(members) < 3: continue
        C = pd.DataFrame({t: names[t]["c"] for t in members})
        for h in HS:
            F = C.shift(-h) / C - 1
            wk = F.resample("W-FRI").last().mean(axis=1, skipna=True).dropna()
            b_tr = float((wk[wk.index < SPLIT] > 0).mean() * 100); b_te = float((wk[wk.index >= SPLIT] > 0).mean() * 100)
            for side in ("high", "low"):
                for lvl in (2, 3):
                    ev = []
                    for t in members:
                        cnt = names[t]["hi"] if side == "high" else names[t]["lo"]
                        for d in episodes(cnt >= lvl):
                            v = F[t].get(d)
                            if v is not None and not pd.isna(v): ev.append((d, float(v)))
                    if not ev: continue
                    e = pd.Series([v for _, v in ev], index=pd.DatetimeIndex([d for d, _ in ev]))
                    cl = e.groupby(e.index.to_period("W-FRI")).mean()
                    cl.index = cl.index.to_timestamp(how="end").normalize()
                    tr, te = cl[cl.index < SPLIT], cl[cl.index >= SPLIT]
                    if len(tr) < 15: continue
                    up_tr = float((tr > 0).mean() * 100); med_tr = float(tr.median() * 100)
                    edge = up_tr - b_tr; v = d_ = None
                    if side == "low":
                        if edge >= EDGE and med_tr > 0: v, d_ = "FADE", "long"
                        elif edge <= -EDGE and med_tr < 0: v, d_ = "MOMENTUM", "short"
                    else:
                        if edge <= -EDGE and med_tr < 0: v, d_ = "FADE", "short"
                        elif edge >= EDGE and med_tr > 0: v, d_ = "MOMENTUM", "long"
                    cell = {"g": g, "side": side, "lvl": lvl, "h": h, "n_events": len(e), "clusters_train": len(tr), "clusters_test": len(te),
                            "up_train": round(up_tr, 1), "med_train": round(med_tr, 2), "base_train": round(b_tr, 1), "edge": round(edge, 1),
                            "up_test": round(float((te > 0).mean() * 100), 1) if len(te) else None, "med_test": round(float(te.median() * 100), 2) if len(te) else None,
                            "base_test": round(b_te, 1), "verdict": v, "dir": d_, "p": None, "q": None, "oos": None}
                    if v:
                        k = int(((tr > 0) if d_ == "long" else (tr < 0)).sum()); bd = (b_tr if d_ == "long" else 100 - b_tr) / 100
                        cell["p"] = float(binom.sf(k - 1, len(tr), bd))
                        if len(te) >= 8:
                            w = float(((te > 0) if d_ == "long" else (te < 0)).mean() * 100); bb = b_te if d_ == "long" else 100 - b_te
                            cell["oos"] = "confirmed" if w > bb else "failed"; cell["oos_win"] = round(w, 1); cell["oos_base"] = round(bb, 1)
                        else:
                            cell["oos"] = "thin"
                    out[(g, side, lvl, h)] = cell
    tested = sorted([c for c in out.values() if c["p"] is not None], key=lambda c: c["p"]); m = len(tested); prev = 1.0
    for k in range(m - 1, -1, -1):
        q = min(prev, tested[k]["p"] * m / (k + 1)); tested[k]["q"] = round(q, 4); prev = q
    for c in out.values():
        c["admitted"] = bool(c["verdict"] and c["q"] is not None and c["q"] <= Q_MAX and c["oos"] == "confirmed")
    return out


def load(p):
    d = json.loads(p.read_text(encoding="utf-8"))
    return d["t"], pd.Series(d["c"], index=pd.to_datetime(d["dates"]), dtype=float).dropna()


def legs(c):
    """0-100 percentile of each leg's distance from its SMA within the trailing LOOK sessions (today included)."""
    out = {}
    for m in MAS:
        dist = c / c.rolling(m).mean() - 1
        out[m] = (dist.rolling(LOOK, min_periods=LOOK).rank(pct=True) * 100, dist)
    return out


def states(L):
    hi = sum((L[m][0] >= HOT).astype(int) for m in MAS); lo = sum((L[m][0] <= 100 - HOT).astype(int) for m in MAS)
    return hi, lo


def episodes(flag):
    """first day of each episode of a boolean state, after >= GAP sessions without it."""
    v = flag.fillna(False).values; idx = flag.index; out, last = [], -10**9
    for i in range(len(v)):
        if v[i]:
            if i - last > GAP: out.append(idx[i])
            last = i
    return out


def fwd_stats(c, days, h, sign):
    """forward returns and worst excursion (in the trade direction `sign`: +1 long, -1 short) for event days."""
    r, mae = [], []
    pos = {d: i for i, d in enumerate(c.index)}; v = c.values
    for d in days:
        i = pos[d]
        if i + h >= len(v): continue
        path = v[i + 1:i + h + 1] / v[i] - 1
        r.append(path[-1]); mae.append(float(np.min(sign * path)))
    return np.array(r), np.array(mae)


def summ(r):
    if len(r) == 0: return None
    return {"n": int(len(r)), "up": round(float((r > 0).mean() * 100), 1), "med": round(float(np.median(r) * 100), 2),
            "p25": round(float(np.percentile(r, 25) * 100), 2), "p75": round(float(np.percentile(r, 75) * 100), 2)}


def base_up(c, h, lo=None, hi=None):
    f = (c.shift(-h) / c - 1).dropna()
    if lo is not None: f = f[f.index >= lo]
    if hi is not None: f = f[f.index < hi]
    return round(float((f > 0).mean() * 100), 1) if len(f) > 50 else None


def run():
    files = sorted(H_DIR.glob("*.json")); cells, board, lib = [], [], {}
    pool = {}                                                      # (side, level, h) -> list of (train up-flag, train ret)
    names = {}
    for p in files:
        try:
            t, c = load(p)
        except Exception:
            continue
        if len(c) < LOOK + 300: continue
        vol = float(c.pct_change().tail(252).std() * math.sqrt(252))
        if vol < MIN_VOL: continue
        L = legs(c); hi, lo = states(L)
        names[t] = {"c": c, "L": L, "hi": hi, "lo": lo, "vol": vol}
        for side, cnt in (("high", hi), ("low", lo)):
            for lvl in (2, 3):
                days = episodes(cnt >= lvl)
                if not days: continue
                for h in HS:
                    r, _ = fwd_stats(c, [d for d in days if d < SPLIT], h, 1)
                    for x in r: pool.setdefault((side, lvl, h), []).append(x)
    pooled = {k: {"n": len(v), "up": float((np.array(v) > 0).mean() * 100), "med": float(np.median(v) * 100)} for k, v in pool.items() if len(v) >= 20}
    try:
        _u = json.loads((D / "rangeclose_universe.json").read_text(encoding="utf-8")); etfs = {x[0] for x in _u.get("etfs", [])}
    except Exception:
        etfs = set()
    groups = {t: group_of(t, etfs) for t in names}
    G = group_tests(names, groups)

    for t, z in names.items():
        c = z["c"]; rec = {"vol": round(z["vol"] * 100, 1), "cells": {}}
        for side, cnt in (("high", z["hi"]), ("low", z["lo"])):
            for lvl in (2, 3):
                days = episodes(cnt >= lvl)
                if not days: continue
                tr_days = [d for d in days if d < SPLIT]; te_days = [d for d in days if d >= SPLIT]; rg_days = [d for d in days if d >= REGIME]
                for h in HS:
                    r_tr, _ = fwd_stats(c, tr_days, h, 1); r_te, _ = fwd_stats(c, te_days, h, 1); r_all, _ = fwd_stats(c, days, h, 1)
                    r_rg, _ = fwd_stats(c, rg_days, h, 1)
                    b_tr, b_te, b_all = base_up(c, h, hi=SPLIT), base_up(c, h, lo=SPLIT), base_up(c, h)
                    s_tr, s_te, s_all = summ(r_tr), summ(r_te), summ(r_all)
                    pl = pooled.get((side, lvl, h))
                    cell = {"t": t, "side": side, "lvl": lvl, "h": h, "train": s_tr, "test": s_te, "all": s_all, "regime": summ(r_rg),
                            "base_train": b_tr, "base_test": b_te, "base_all": b_all, "verdict": None, "dir": None, "q": None, "p": None, "oos": None}
                    if s_tr and b_tr is not None and pl:
                        n = s_tr["n"]; lam = n / (n + 10)
                        up_s = lam * s_tr["up"] + (1 - lam) * pl["up"]; med_s = lam * s_tr["med"] + (1 - lam) * pl["med"]
                        e = up_s - b_tr; v = d_ = None
                        if side == "low":
                            if e >= EDGE and med_s > 0: v, d_ = "FADE", "long"
                            elif e <= -EDGE and med_s < 0: v, d_ = "MOMENTUM", "short"
                        else:
                            if e <= -EDGE and med_s < 0: v, d_ = "FADE", "short"
                            elif e >= EDGE and med_s > 0: v, d_ = "MOMENTUM", "long"
                        cell.update({"up_s": round(up_s, 1), "med_s": round(med_s, 2), "edge": round(e, 1)})
                        if v:
                            wins = int(round((s_tr["up"] if d_ == "long" else 100 - s_tr["up"]) / 100 * n))
                            base_d = (b_tr if d_ == "long" else 100 - b_tr) / 100
                            cell.update({"verdict": v, "dir": d_, "p": float(binom.sf(wins - 1, n, base_d))})
                            if s_te and s_te["n"] >= N_OOS and b_te is not None:
                                w_te = s_te["up"] if d_ == "long" else 100 - s_te["up"]; bb = b_te if d_ == "long" else 100 - b_te
                                cell["oos"] = "confirmed" if w_te > bb else "failed"
                            else:
                                cell["oos"] = "thin"
                    rec["cells"][f"{side}{lvl}_{h}"] = cell; cells.append(cell)
        lib[t] = rec
    # Benjamini-Hochberg across every cell that produced a verdict (the number of things we tried)
    tested = sorted([c for c in cells if c["p"] is not None], key=lambda c: c["p"]); m = len(tested); prev = 1.0
    for k in range(m - 1, -1, -1):
        q = min(prev, tested[k]["p"] * m / (k + 1)); tested[k]["q"] = round(q, 4); prev = q
    for c in cells:
        c["admitted"] = bool(c["verdict"] and c["q"] is not None and c["q"] <= Q_MAX and c["oos"] == "confirmed" and c["train"]["n"] >= N_MIN)

    # ── today's board: every name currently stretched at L2+ ──
    import io, contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        import ratio_regime as RR
    trades = []
    for t, z in names.items():
        c, L = z["c"], z["L"]; hi, lo = z["hi"], z["lo"]
        for side, cnt in (("high", hi), ("low", lo)):
            lvl_now = int(cnt.iloc[-1])
            if lvl_now < 2: continue
            k = 0
            for v in reversed((cnt >= 2).values):
                if not v: break
                k += 1
            lvl = 3 if lvl_now >= 3 else 2
            cs = [lib[t]["cells"].get(f"{side}{lvl}_{h}") for h in HS]
            g = groups[t]; gc = [G.get((g, side, lvl, h)) for h in HS]
            adm = []
            for gx, nx in zip(gc, cs):
                if not (gx and gx["admitted"]): continue
                if nx and nx.get("edge") is not None and nx["all"] and nx["all"]["n"] >= 5:
                    own = nx["edge"] if gx["dir"] == "long" else -nx["edge"]
                    if own <= -EDGE: continue                       # the name's own record clearly disagrees with its group
                adm.append((gx, nx))
            row = {"t": t, "group": g, "gcells": gc, "side": side, "lvl": lvl, "day": k, "close": round(float(c.iloc[-1]), 2), "asof": str(c.index[-1].date()),
                   "legs": {m: round(float(L[m][0].iloc[-1]), 1) for m in MAS}, "dist": {m: round(float(L[m][1].iloc[-1]) * 100, 2) for m in MAS},
                   "vol": round(z["vol"] * 100, 1), "cells": cs, "trade": None}
            if adm:
                gbest, nbest = max(adm, key=lambda x: abs(x[0]["edge"]))
                d_ = gbest["dir"]; h = gbest["h"]
                g_win = gbest["up_train"] if d_ == "long" else 100 - gbest["up_train"]; g_med = gbest["med_train"] if d_ == "long" else -gbest["med_train"]
                s_all = (nbest or {}).get("all") or {"n": 0, "up": g_win if d_ == "long" else 100 - g_win, "med": 0}
                n_nm = s_all["n"]; lam = n_nm / (n_nm + 10)
                n_win = s_all["up"] if d_ == "long" else 100 - s_all["up"]; n_med = s_all["med"] if d_ == "long" else -s_all["med"]
                win_d = lam * n_win + (1 - lam) * g_win; med_d = lam * n_med + (1 - lam) * g_med
                b_all = (nbest or {}).get("base_all") or gbest["base_train"]; base_d = b_all if d_ == "long" else 100 - b_all
                n_size = min(gbest["clusters_train"], 200)
                k_, b_, bl = RR.size(win_d, base_d, n_size, max(med_d, 0.0001))
                best = {"verdict": gbest["verdict"], "q": gbest["q"], "test": {"n": gbest["clusters_test"]}, "train": {"n": gbest["clusters_train"]}}
                s_tr = best["train"]
                _, mae = fwd_stats(c, episodes(cnt >= lvl), h, 1 if d_ == "long" else -1)
                stop = round(float(np.percentile(mae, 10)) * 100, 2) if len(mae) else None
                fut = t.endswith("=F")
                if fut: struct = f"{'long' if d_ == 'long' else 'short'} futures"
                elif h <= 10: struct = f"{'long' if d_ == 'long' else 'short'} stock"
                elif z["vol"] < 0.25: struct = ("bull put spread (credit), short strike near the 25th-pct path, 8% wide" if d_ == "long"
                                                else "bear call spread (credit), short strike near the 75th-pct path, 8% wide")
                else: struct = ("bull call spread, 8-16% wide" if d_ == "long" else "bear put spread, 8-16% wide")
                stress = 0.08 if t in BROAD else 0.15
                pm = None if ("spread" in struct) else round(bl / 100 * 1_250_000 * stress)
                row["trade"] = {"dir": d_, "h": h, "verdict": best["verdict"], "win": round(win_d, 1), "base": round(base_d, 1), "med": round(med_d, 2),
                                "n": n_nm, "n_train": s_tr["n"], "q": best["q"], "oos_n": (best["test"] or {}).get("n"), "basis": f"group {g} (week-clustered)",
                                "g_win": round(g_win, 1), "g_base": round(gbest["base_train"] if d_ == "long" else 100 - gbest["base_train"], 1),
                                "oos_win": gbest.get("oos_win"), "oos_base": gbest.get("oos_base"),
                                "kelly": k_, "brier": b_, "blend": bl, "struct": struct, "stop_pct": stop,
                                "tp": "21d leg back inside its 25-75th percentile (stretch normalised) or the house ladder", "time": f"{h} sessions",
                                "pm_est": pm, "pm_note": ("~" + str(int(stress * 100)) + "% of notional under Portfolio Margin (TIMS stress)") if pm else "spread: PM = max loss, priced at deploy"}
                trades.append({**row["trade"], "t": t, "side": side, "lvl": lvl})
            board.append(row)
    board.sort(key=lambda r: (r["trade"] is None, -r["lvl"], r["t"]))
    n_ver = sum(1 for c in cells if c["verdict"]); n_q = sum(1 for c in cells if c["q"] is not None and c["q"] <= Q_MAX)
    n_oos = sum(1 for c in cells if c["verdict"] and c["oos"] == "confirmed"); n_adm = sum(1 for c in cells if c["admitted"])
    gcells = sorted(G.values(), key=lambda c: (c["g"], c["side"], c["lvl"], c["h"]))
    n_gv = sum(1 for c in gcells if c["verdict"]); n_gq = sum(1 for c in gcells if c["q"] is not None and c["q"] <= Q_MAX)
    n_go = sum(1 for c in gcells if c["verdict"] and c["oos"] == "confirmed"); n_ga = sum(1 for c in gcells if c["admitted"])
    pooled_rows = [{"side": s, "lvl": l, "h": h, **{k: round(v, 1) for k, v in pooled[(s, l, h)].items()}} for (s, l, h) in sorted(pooled)]
    out = {"asof": datetime.now().strftime("%Y-%m-%d %H:%M"), "data_asof": max(str(z["c"].index[-1].date()) for z in names.values()),
           "params": {"mas": MAS, "look": LOOK, "hot": HOT, "gap": GAP, "hs": HS, "split": str(SPLIT.date()), "regime": str(REGIME.date()),
                      "edge": EDGE, "q_max": Q_MAX, "n_min": N_MIN, "n_oos": N_OOS},
           "funnel": {"names": len(names), "cells": len(cells), "verdicts": n_ver, "pass_q": n_q, "oos_confirmed": n_oos, "admitted": n_adm,
                      "g_cells": len(gcells), "g_verdicts": n_gv, "g_pass_q": n_gq, "g_oos": n_go, "g_admitted": n_ga,
                      "stretched_today": len(board), "trades": len(trades)},
           "groups": gcells,
           "pooled": pooled_rows, "board": board, "trades": trades}
    (D / "stretch_lab.json").write_text(json.dumps(out, default=float, separators=(",", ":")), encoding="utf-8")
    slim = {t: {"vol": r["vol"], "cells": {k: {kk: v.get(kk) for kk in ("all", "train", "test", "regime", "base_all", "base_train", "base_test",
                                                                         "verdict", "dir", "q", "oos", "admitted", "edge")} for k, v in r["cells"].items()}} for t, r in lib.items()}
    (D / "stretch_lab_lib.json").write_text(json.dumps(slim, default=float, separators=(",", ":")), encoding="utf-8")
    return out


if __name__ == "__main__":
    o = run(); F = o["funnel"]
    print(f"stretch lab NAME level: {F['names']} names -> {F['cells']} cells -> {F['verdicts']} verdicts -> {F['pass_q']} pass BH q<= {Q_MAX} -> "
          f"{F['oos_confirmed']} OOS-confirmed -> {F['admitted']} admitted (display only)")
    print(f"stretch lab GROUP level: {F['g_cells']} cells -> {F['g_verdicts']} verdicts -> {F['g_pass_q']} pass BH -> {F['g_oos']} OOS-confirmed -> "
          f"{F['g_admitted']} admitted | stretched today {F['stretched_today']} | trades {F['trades']}")
    for c in o["groups"]:
        if c["verdict"]:
            print(f"  {c['g']:11} {c['side']:4} L{c['lvl']} {c['h']:2}d {c['verdict']:8} {c['dir']:5} train {c['up_train']}% vs {c['base_train']}% "
                  f"({c['clusters_train']} wks) q {c['q']} | OOS {c['oos']} {c.get('oos_win')} vs {c.get('oos_base')} ({c['clusters_test']} wks){'  ADMITTED' if c['admitted'] else ''}")
    for tr in o["trades"]:
        print(f"  {tr['t']:7} {tr['side']:4} L{tr['lvl']} -> {tr['verdict']:8} {tr['dir']:5} {tr['h']:2}d  win {tr['win']}% vs {tr['base']}% n{tr['n']} q {tr['q']}  Blend {tr['blend']}%  {tr['struct']}")
    try:
        import stretch_lab_page; stretch_lab_page.build(o)
    except ImportError:
        pass
