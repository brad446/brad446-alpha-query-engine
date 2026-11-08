"""ma_stretch_lab.py - the MA STRETCH LAB: a daily stretch SCANNER with total odds and honest gates (Brad 2026-10-06).

  "render stocks/etfs/commodities and ratio spreads that are registering in the 95%-100% or 5-0% of their historical stretch only.
   Use the 5 day, 21 day, 65 and 200 day for inputs. Then our modeling just scans each day looking for those that meet at least 1 of
   the 4 criteria."

UNIVERSE   rc_hist (~358 stocks, ETFs, commodity futures; daily closes 2011+) + every ratio in pairs.csv (A/B from the Spread Lab's
           pair_universe.json closes, 2018+). Cash-like instruments (1y vol < 3%) are excluded - they 'stretch' on distribution drops.
LEGS       distance of the close from its 5 / 21 / 65 / 200-day SMA, ranked against the instrument's OWN FULL HISTORY to date (expanding
           percentile, causal - today included, nothing after it; >= 504 sessions of history required). 0-100.
SCAN       an instrument is on today's board when AT LEAST ONE of the 4 legs is >= 95 (stretched HIGH) or <= 5 (stretched LOW).
TOTAL ODDS per instrument x leg x side x horizon (5 / 10 / 21 / 63 sessions), from every past episode of THAT leg on THAT side (first day
           after >= 10 sessions without it): P(up), median, 25th / 75th pct, worst excursion (MAE) - always vs the instrument's own base.
VERDICTS   GROUP level (stocks / equity ETFs / bond ETFs / futures / ratios) x leg x side x horizon, ONE observation per event WEEK vs the
           group's weekly base: FADE (the stretch reverses) or MOMENTUM (it keeps going) by >= 5 pts with the median agreeing, called on data
           before 2023, Benjamini-Hochberg q <= 0.20 across every group cell, and confirmed on 2023+ (>= 8 weeks). Instrument-level reads are
           shown for context only (on day one none survived multiple testing - 5-20 episodes per name is too few).
TRADE      a board instrument whose triggered leg/side sits in an ADMITTED group cell, and whose own record does not clearly disagree:
           direction, horizon, Kelly / Brier / Blend, structure, exits, Portfolio Margin estimate. SHADOW FIRST - Auto Zone book 'stretchlab'.

Writes web/data/stretch_lab.json, web/data/stretch_lab_lib.json (every instrument's odds for the page lookup), web/stretch_lab.html.
  python ma_stretch_lab.py      (nightly, after build_rc_history.py)
"""
import json, math, sys, csv, warnings, io, contextlib
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import binom, t as tdist
warnings.filterwarnings("ignore"); sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).resolve().parent
D = BASE / "web" / "data"; H_DIR = D / "rc_hist"
MAS, MINHIST, HOT, GAP = (5, 21, 65, 200), 504, 95.0, 10
HS = (5, 10, 21, 63)
SPLIT, REGIME = pd.Timestamp("2023-01-01"), pd.Timestamp("2026-03-01")
EDGE, Q_MAX, N_OOS = 5.0, 0.20, 8
MIN_VOL = 0.03
GROUPS = ("stocks", "equity_etfs", "bond_etfs", "futures", "ratios")
BROAD = {"SPY", "QQQ", "DIA", "IWB", "IWM", "IWF", "IWD", "RSP", "VOO", "IVV", "VTI", "MDY"}
BONDS = {"AGG", "BND", "BSV", "BIV", "BLV", "GOVT", "IEF", "IEI", "TLT", "SHY", "MBB", "MUB", "VCIT", "VCSH", "VGIT", "VGSH", "VGLT", "LQD", "HYG",
         "JNK", "TIP", "SCHO", "SCHR", "SCHZ", "EMB", "IGSB", "IGIB", "VTEB", "JPST", "USHY", "SPSB", "BIL", "SGOV", "SHV", "VMBS", "SPTL", "SPTI"}


# ───────────────────────── data ─────────────────────────
def _settled_session():
    """The last futures session that has settled: today after ~17:15 ET, else the prior day, rolled back over the weekend (machine clock is ET)."""
    n = pd.Timestamp.now()
    s = n.normalize() if (n.hour, n.minute) >= (17, 15) else n.normalize() - pd.Timedelta(days=1)
    while s.weekday() >= 5: s -= pd.Timedelta(days=1)
    return s


def _fut_tail(t, c):
    """Extend a futures close series past the weekly rc_hist with the daily IBKR export (2026-11-08: the OHLC cache holds no =F columns, so every
    future froze at the last weekly rebuild - CL=F read 104.12 from Oct 30 against a 90.83 close on Nov 6). Ratio-spliced at the last common date;
    an unsettled session (the export also runs hourly) is never used."""
    try:
        j = json.loads((D / "ibkr_hist" / f"{t}.json").read_text(encoding="utf-8"))
        x = pd.Series(j["c"], index=pd.to_datetime(j["d"]), dtype=float).dropna()
    except Exception:
        return c
    x = x[x.index <= _settled_session()]
    if c.index[-1] in x.index and x[c.index[-1]] > 0:
        tail = x[x.index > c.index[-1]] * (c.iloc[-1] / x[c.index[-1]])
        if len(tail): return pd.concat([c, tail])
    return c


def load_universe():
    S = {}
    try:
        u = json.loads((D / "rangeclose_universe.json").read_text(encoding="utf-8")); etfs = {x[0] for x in u.get("etfs", [])}
    except Exception:
        etfs = set()
    # rc_hist is rebuilt WEEKLY (build_rc_history self-skips < 6 days) - the lab is a DAILY scanner, so every series is extended with the
    # nightly OHLC cache's closes past its last date (2026-10-07: the board ran on Oct 1 stock closes for a week). Ratio-spliced at the last
    # common date so a different dividend-adjustment snapshot can't fake a jump.
    try:
        _cc = pd.read_pickle(BASE / "cache" / "scan_rangeclose.pkl")["Close"]
    except Exception as e:
        _cc = None; print(f"  nightly OHLC cache not loaded ({e}) - rc_hist closes only")
    for p in sorted(H_DIR.glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8")); t = d["t"]
            c = pd.Series(d["c"], index=pd.to_datetime(d["dates"]), dtype=float).dropna()
        except Exception:
            continue
        if _cc is not None and t in _cc.columns and len(c):
            x = _cc[t].dropna(); x.index = pd.to_datetime(x.index).tz_localize(None).normalize()
            if c.index[-1] in x.index and x[c.index[-1]] > 0:
                tail = x[x.index > c.index[-1]] * (c.iloc[-1] / x[c.index[-1]])
                if len(tail): c = pd.concat([c, tail])
        if t.endswith("=F") and len(c): c = _fut_tail(t, c)
        g = "futures" if t.endswith("=F") else ("bond_etfs" if t in BONDS else ("equity_etfs" if t in etfs else "stocks"))
        S[t] = {"c": c, "g": g, "label": t}
    try:
        pu = json.loads((D / "pair_universe.json").read_text(encoding="utf-8")); idx = pd.to_datetime(pu["dates"]); px = pu["px"]
        for row in csv.reader((BASE / "pairs.csv").read_text(encoding="utf-8").splitlines()):
            if not row or row[0].strip().startswith("#") or len(row) < 2: continue
            a, b = row[0].strip(), row[1].strip()
            if a not in px or b not in px: continue
            sa, sb = pd.Series(px[a], index=idx, dtype=float), pd.Series(px[b], index=idx, dtype=float)
            r = (sa / sb).replace([np.inf, -np.inf], np.nan).dropna()
            key = f"{a}/{b}"
            if key not in S: S[key] = {"c": r, "g": "ratios", "label": (row[2].strip() if len(row) > 2 else key), "fam": (row[3].strip() if len(row) > 3 else "")}
    except Exception as e:
        print(f"  ratios not loaded: {e}")
    print("  futures last close dates:", dict(pd.Series([str(z["c"].index[-1].date()) for z in S.values() if z["g"] == "futures"]).value_counts().sort_index()))
    return S


def legs(c):
    out = {}
    for m in MAS:
        dist = c / c.rolling(m).mean() - 1
        out[m] = (dist.expanding(min_periods=MINHIST).rank(pct=True) * 100, dist)
    return out


def episodes(flag):
    v = flag.fillna(False).values; idx = flag.index; out, last = [], -10**9
    for i in range(len(v)):
        if v[i]:
            if i - last > GAP: out.append(idx[i])
            last = i
    return out


def fwd(c, days, h, sign=1):
    pos = {d: i for i, d in enumerate(c.index)}; v = c.values; r, mae = [], []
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


def call(side, edge, med):
    if side == "low":
        if edge >= EDGE and med > 0: return "FADE", "long"
        if edge <= -EDGE and med < 0: return "MOMENTUM", "short"
    else:
        if edge <= -EDGE and med < 0: return "FADE", "short"
        if edge >= EDGE and med > 0: return "MOMENTUM", "long"
    return None, None


# ───────────────────────── group verdicts (the honest unit) ─────────────────────────
def group_tests(S):
    """Group verdicts measured against EACH INSTRUMENT'S OWN BASE (2026-10-06 fix): an event scores x = 1[r > 0] - (that instrument's own
    unconditional P(up) over the same window) and y = r - (its own unconditional median). Direction-neutral, so a ratio written A/B or B/A,
    or a strongly trending name, cannot manufacture a 'fade' out of drift. Events cluster to ONE observation per week (mean x, mean y);
    one-sample t-test on the weekly x; verdict on pre-2023 weeks, BH across every group cell, confirmed on 2023+."""
    own = {}
    for k, z in S.items():
        c = z["c"]; own[k] = {}
        for h in HS:
            f = (c.shift(-h) / c - 1).dropna(); tr, te = f[f.index < SPLIT], f[f.index >= SPLIT]
            own[k][h] = {"btr": float((tr > 0).mean()) if len(tr) > 50 else None, "bte": float((te > 0).mean()) if len(te) > 50 else None,
                         "mtr": float(tr.median()) if len(tr) > 50 else None, "mte": float(te.median()) if len(te) > 50 else None, "f": f}
    out = {}
    for g in GROUPS:
        mem = [k for k in S if S[k]["g"] == g]
        if len(mem) < 3: continue
        for h in HS:
            for m in MAS:
                for side in ("high", "low"):
                    rows = []
                    for k in mem:
                        o = own[k][h]
                        for d in S[k]["ep"][(m, side)]:
                            r = o["f"].get(d)
                            if r is None or pd.isna(r): continue
                            b, md = (o["btr"], o["mtr"]) if d < SPLIT else (o["bte"], o["mte"])
                            if b is None: continue
                            rows.append((d, (1.0 if r > 0 else 0.0) - b, float(r) - md, b))
                    if not rows: continue
                    E = pd.DataFrame(rows, columns=["d", "x", "y", "b"]).set_index("d")
                    W = E.groupby(E.index.to_period("W-FRI")).mean(); W.index = W.index.to_timestamp(how="end").normalize()
                    tr, te = W[W.index < SPLIT], W[W.index >= SPLIT]
                    if len(tr) < 15: continue
                    ex, ey = float(tr["x"].mean() * 100), float(tr["y"].median() * 100)
                    v, d_ = call(side, ex, ey)
                    sd = float(tr["x"].std(ddof=1)) if len(tr) > 1 else 0.0
                    tstat = (tr["x"].mean() / (sd / np.sqrt(len(tr)))) if sd > 0 else 0.0
                    cell = {"g": g, "leg": m, "side": side, "h": h, "n_events": len(E), "clusters_train": len(tr), "clusters_test": len(te),
                            "edge": round(ex, 1), "medx_train": round(ey, 2), "base_train": round(float(tr["b"].mean() * 100), 1),
                            "up_train": round(float((tr["x"] + tr["b"]).mean() * 100), 1), "med_train": round(ey, 2), "t": round(float(tstat), 2),
                            "verdict": v, "dir": d_, "p": None, "q": None, "oos": None}
                    if v:
                        sgn = 1 if d_ == "long" else -1
                        cell["p"] = float(tdist.sf(sgn * tstat, len(tr) - 1))
                        if len(te) >= N_OOS:
                            et = float(te["x"].mean() * 100) * sgn
                            cell.update({"oos": "confirmed" if et > 0 else "failed", "oos_edge": round(et, 1),
                                         "oos_win": round(float(((te["x"] + te["b"]).mean() * 100) if sgn > 0 else (100 - (te["x"] + te["b"]).mean() * 100)), 1),
                                         "oos_base": round(float(te["b"].mean() * 100) if sgn > 0 else 100 - float(te["b"].mean() * 100), 1)})
                        else:
                            cell["oos"] = "thin"
                    out[(g, m, side, h)] = cell
    tested = sorted([c for c in out.values() if c["p"] is not None], key=lambda c: c["p"]); M = len(tested); prev = 1.0
    for i in range(M - 1, -1, -1):
        q = min(prev, tested[i]["p"] * M / (i + 1)); tested[i]["q"] = round(q, 4); prev = q
    for c in out.values():
        c["admitted"] = bool(c["verdict"] and c["q"] is not None and c["q"] <= Q_MAX and c["oos"] == "confirmed")
    return out


# ───────────────────────── run ─────────────────────────
def run():
    S = load_universe(); keep = {}
    for k, z in S.items():
        c = z["c"]
        if len(c) < MINHIST + 100: continue
        vol = float(c.pct_change().tail(252).std() * math.sqrt(252))
        if not np.isfinite(vol) or vol < MIN_VOL: continue
        L = legs(c)
        z.update({"L": L, "vol": vol, "ep": {(m, s): episodes(L[m][0] >= HOT if s == "high" else L[m][0] <= 100 - HOT) for m in MAS for s in ("high", "low")}})
        keep[k] = z
    S = keep
    # DATA-SUSPECT GUARD: a one-day move > 50% in the last 63 sessions is almost always an unadjusted split / spin-off or a bad print (CTVA
    # 77.65 -> 12.57 on 2026-10-01: the Corteva separation), and it fakes a 4-leg 'stretch'. Excluded and listed on the page.
    suspects = []
    for k in list(S):
        r = S[k]["c"].pct_change().tail(63)
        j = r[r.abs() > 0.5]
        if len(j):
            suspects.append({"t": k, "date": str(j.index[-1].date()), "move": round(float(j.iloc[-1]) * 100, 1)}); del S[k]
    G = group_tests(S)
    with contextlib.redirect_stdout(io.StringIO()):
        import ratio_regime as RR

    lib, board, trades = {}, [], []
    for k, z in S.items():
        c, L = z["c"], z["L"]; cells = {}
        for m in MAS:
            for side in ("high", "low"):
                days = z["ep"][(m, side)]
                for h in HS:
                    r_all, _ = fwd(c, days, h); r_tr, _ = fwd(c, [d for d in days if d < SPLIT], h); r_te, _ = fwd(c, [d for d in days if d >= SPLIT], h)
                    r_rg, _ = fwd(c, [d for d in days if d >= REGIME], h)
                    s_all = summ(r_all); b_all = base_up(c, h)
                    cell = {"all": s_all, "test": summ(r_te), "regime": summ(r_rg), "base": b_all, "edge": round(s_all["up"] - b_all, 1) if (s_all and b_all is not None) else None}
                    s_tr, b_tr = summ(r_tr), base_up(c, h, hi=SPLIT)
                    if s_tr and b_tr is not None:
                        v, d_ = call(side, s_tr["up"] - b_tr, s_tr["med"]); cell["read"] = f"{v.lower()} {d_}" if v else None
                    cells[f"{m}{side[0]}_{h}"] = cell
        lib[k] = {"g": z["g"], "label": z["label"], "vol": round(z["vol"] * 100, 1), "cells": cells,
                  "ep": {f"{m}{sd[0]}": [str(d.date()) for d in z["ep"][(m, sd)]] for m in MAS for sd in ("high", "low")},   # episode dates -> the page's spaghetti pop-out
                  "now": {m: round(float(L[m][0].iloc[-1]), 1) if not pd.isna(L[m][0].iloc[-1]) else None for m in MAS}}
        # ── today's scan: at least 1 of the 4 legs at >= 95 or <= 5 ──
        trig = []
        for m in MAS:
            p = L[m][0].iloc[-1]
            if pd.isna(p): continue
            if p >= HOT: trig.append((m, "high", float(p)))
            elif p <= 100 - HOT: trig.append((m, "low", float(p)))
        if not trig: continue
        legs_now = {m: (round(float(L[m][0].iloc[-1]), 1) if not pd.isna(L[m][0].iloc[-1]) else None) for m in MAS}
        dist_now = {m: round(float(L[m][1].iloc[-1]) * 100, 2) for m in MAS}
        tl = []
        for m, side, p in trig:
            k_run = 0
            for v in reversed(((L[m][0] >= HOT) if side == "high" else (L[m][0] <= 100 - HOT)).values):
                if not v: break
                k_run += 1
            gcells = {h: G.get((z["g"], m, side, h)) for h in HS}
            eps_ms = z["ep"][(m, side)]; ep0 = eps_ms[-1] if eps_ms else None
            fresh = bool(ep0 is not None and c.index.get_loc(ep0) >= len(c) - 3)       # the episode STARTED within the last 3 sessions
            tl.append({"leg": m, "side": side, "pct": round(p, 1), "dist": dist_now[m], "day": k_run, "ep_start": str(ep0.date()) if ep0 is not None else None, "fresh": fresh,
                       "odds": {h: cells[f"{m}{side[0]}_{h}"] for h in HS},
                       "group": {h: ({kk: gcells[h].get(kk) for kk in ("verdict", "dir", "q", "oos", "admitted", "up_train", "base_train", "edge", "oos_win", "oos_base", "clusters_train")} if gcells[h] else None) for h in HS}})
        # trade: best admitted group cell among the triggered legs, unless the instrument's own record clearly disagrees
        best = None
        stale = None
        for t_ in tl:
            if not t_["fresh"]:                  # odds are measured from an episode's FIRST day - a name stretched for weeks is not that setup (MCD/YUM 2026-10-07)
                if any((G.get((z["g"], t_["leg"], t_["side"], h)) or {}).get("admitted") for h in HS): stale = t_
                continue
            for h in HS:
                gx = G.get((z["g"], t_["leg"], t_["side"], h))
                if not (gx and gx["admitted"]): continue
                nc = t_["odds"][h]
                if nc and nc.get("edge") is not None and nc["all"] and nc["all"]["n"] >= 5:
                    own = nc["edge"] if gx["dir"] == "long" else -nc["edge"]
                    if own <= -EDGE: continue
                if best is None or abs(gx["edge"]) > abs(best[0]["edge"]): best = (gx, nc, t_)
        tr = None
        if not best and stale:
            tr = {"sized_zero": True, "leg": stale["leg"], "side": stale["side"], "h": 0, "verdict": "STALE", "dir": "-", "win": 0, "base": 0, "blend": 0,
                  "why": f"not a fresh episode - this {stale['leg']}d-{stale['side']} stretch began {stale['ep_start']}; the odds describe an episode's first day"}
        if best:
            gx, nc, t_ = best; d_ = gx["dir"]; h = gx["h"]
            g_win = gx["up_train"] if d_ == "long" else 100 - gx["up_train"]; g_med = gx["medx_train"] if d_ == "long" else -gx["medx_train"]
            s_all = (nc or {}).get("all") or {"n": 0, "up": 50, "med": 0}; n_nm = s_all["n"]; lam = n_nm / (n_nm + 10)
            win_d = lam * (s_all["up"] if d_ == "long" else 100 - s_all["up"]) + (1 - lam) * g_win
            med_d = lam * (s_all["med"] if d_ == "long" else -s_all["med"]) + (1 - lam) * g_med
            b = (nc or {}).get("base") or gx["base_train"]; base_d = b if d_ == "long" else 100 - b
            kk, bb, bl = RR.size(win_d, base_d, min(gx["clusters_train"], 200), max(med_d, 0.0001))
            setup = {"leg": t_["leg"], "side": t_["side"], "h": h, "verdict": gx["verdict"], "dir": d_, "win": round(win_d, 1), "base": round(base_d, 1), "blend": bl}
            _, mae = fwd(c, z["ep"][(t_["leg"], t_["side"])], h, 1 if d_ == "long" else -1)
            stop = round(float(np.percentile(mae, 10)) * 100, 2) if len(mae) else None
            if z["g"] == "ratios":
                a, b_ = k.split("/"); struct = f"ratio pair: long {a} / short {b_}" if d_ == "long" else f"ratio pair: long {b_} / short {a}"
            elif z["g"] == "futures": struct = f"{d_} futures"
            elif h <= 10: struct = f"{d_} stock"
            elif z["vol"] < 0.25: struct = "bull put spread (credit), 8% wide" if d_ == "long" else "bear call spread (credit), 8% wide"
            else: struct = "bull call spread, 8-16% wide" if d_ == "long" else "bear put spread, 8-16% wide"
            stress = 0.08 if k in BROAD else 0.15
            pm = round(bl / 100 * 1_250_000 * stress) if ("spread" not in struct or "ratio" in struct) else None
            tr = {"t": k, "label": z["label"], "group": z["g"], "leg": t_["leg"], "side": t_["side"], "lvl": len(tl), "dir": d_, "h": h, "verdict": gx["verdict"],
                  "win": round(win_d, 1), "base": round(base_d, 1), "med": round(med_d, 2), "n": n_nm, "n_train": gx["clusters_train"], "q": gx["q"],
                  "oos_win": gx.get("oos_win"), "oos_base": gx.get("oos_base"), "basis": f"group {z['g']} {t_['leg']}d-{t_['side']} (week-clustered)",
                  "kelly": kk, "brier": bb, "blend": bl, "struct": struct, "stop_pct": stop, "tp": f"{t_['leg']}d leg back inside its 25-75th pct, or the house ladder",
                  "time": f"{h} sessions", "pm_est": pm, "pm_note": (f"~{int(stress*100)}% of notional (Portfolio Margin stress)" if pm else "spread: PM = max loss, priced at deploy")}
            if "^" in k:                                       # an index (or index ratio, e.g. ^MOVE/^VIX) cannot be traded - research only
                tr = {"sized_zero": True, **setup, "why": "index - not tradeable (research only)"}
            elif bl > 0:
                trades.append(tr)
            else:
                tr = {"sized_zero": True, **setup, "why": "group setup admitted, but this instrument's own odds size to 0 (Blend) - no trade"}
        board.append({"t": k, "label": z["label"], "group": z["g"], "fam": z.get("fam", ""), "close": round(float(c.iloc[-1]), 4), "asof": str(c.index[-1].date()),
                      "vol": round(z["vol"] * 100, 1), "legs": legs_now, "dist": dist_now, "n_trig": len(tl), "trig": tl, "trade": tr})
    board.sort(key=lambda r: (0 if (r["trade"] and not r["trade"].get("sized_zero")) else (1 if r["trade"] else 2), -r["n_trig"], -max(abs(t["pct"] - 50) for t in r["trig"])))
    gc = sorted(G.values(), key=lambda c: (GROUPS.index(c["g"]), c["leg"], c["side"], c["h"]))
    F = {"names": len(S), "by_group": {g: sum(1 for z in S.values() if z["g"] == g) for g in GROUPS},
         "g_cells": len(gc), "g_verdicts": sum(1 for c in gc if c["verdict"]), "g_pass_q": sum(1 for c in gc if c["q"] is not None and c["q"] <= Q_MAX),
         "g_oos": sum(1 for c in gc if c["verdict"] and c["oos"] == "confirmed"), "g_admitted": sum(1 for c in gc if c["admitted"]),
         "flagged": len(board), "flag_by_group": {g: sum(1 for r in board if r["group"] == g) for g in GROUPS},
         "flag_by_leg": {str(m): sum(1 for r in board for t in r["trig"] if t["leg"] == m) for m in MAS}, "trades": len(trades)}
    out = {"asof": datetime.now().strftime("%Y-%m-%d %H:%M"), "data_asof": max(str(z["c"].index[-1].date()) for z in S.values()),
           "params": {"mas": MAS, "minhist": MINHIST, "hot": HOT, "gap": GAP, "hs": HS, "split": str(SPLIT.date()), "regime": str(REGIME.date()),
                      "edge": EDGE, "q_max": Q_MAX, "n_oos": N_OOS},
           "funnel": F, "groups": gc, "board": board, "trades": trades, "suspects": suspects}
    (D / "stretch_lab.json").write_text(json.dumps(out, default=float, separators=(",", ":")), encoding="utf-8")
    (D / "stretch_lab_lib.json").write_text(json.dumps(lib, default=float, separators=(",", ":")), encoding="utf-8")
    return out


if __name__ == "__main__":
    o = run(); F = o["funnel"]
    print(f"stretch lab: {F['names']} instruments {F['by_group']} | GROUP cells {F['g_cells']} -> {F['g_verdicts']} verdicts -> {F['g_pass_q']} pass BH -> "
          f"{F['g_oos']} OOS-confirmed -> {F['g_admitted']} admitted")
    print(f"  today: {F['flagged']} flagged (>=1 of 4 legs at >=95 / <=5) {F['flag_by_group']} | by leg {F['flag_by_leg']} | shadow trades {F['trades']}")
    for c in o["groups"]:
        if c["admitted"]:
            print(f"  ADMITTED {c['g']:11} {c['leg']:3}d {c['side']:4} {c['h']:2}d {c['verdict']:8} {c['dir']:5} train {c['up_train']}% vs {c['base_train']}% "
                  f"({c['clusters_train']} wk) q {c['q']} | OOS {c.get('oos_win')} vs {c.get('oos_base')}")
    for t in o["trades"]:
        print(f"  TRADE {t['t']:12} {t['leg']}d-{t['side']} -> {t['verdict']} {t['dir']} {t['h']}d win {t['win']}% vs {t['base']}% Blend {t['blend']}% | {t['struct']}")
    try:
        import stretch_lab_page; stretch_lab_page.build(o)
    except ImportError:
        pass
