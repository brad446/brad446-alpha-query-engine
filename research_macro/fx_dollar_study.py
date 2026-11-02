"""
fx_dollar_study.py -- dollar-strength idea study (research only; no trading, no deploy).

House rule: "we do NOT manufacture an edge". Every idea = instrument x setup rule,
tested as an event study vs the unconditional base rate, in the DOLLAR-STRENGTH direction.

Pipeline
  1. Pull daily closes (yfinance, max history) for DXY/UUP, 16 USD pairs/crosses, ^TNX, SPY,
     and CME FX futures (vehicle quotes only; continuous futures have roll gaps, so the
     event studies run on spot).
  2. Clean single-day spike prints (Yahoo FX has a few).
  3. Current setup per instrument, on two snapshots:
        "close"    = latest COMPLETE session (today's partial bar dropped)
        "intraday" = today's live bar treated as the close ("if it closes here")
  4. A fixed, pre-declared rule family (below). Every rule that is TRUE today on either
     snapshot gets tested -- no rule is added or dropped after seeing results.
  5. Event study, de-overlapped (>= 5 sessions between event starts), fwd 5/10/21,
     edge = win(setup) - win(base, all days), score = edge10 * n/(n+20).
     Gate: n >= 15, edge10 >= +3 pts, median10 > 0 (trade direction).
  6. Regime re-run (since 2025-01-01, since 2026-03-01), drift check, seasonality,
     60d correlation clusters (> 0.85 = one trade).

Run:  PYTHONIOENCODING=ascii:replace C:\\Python314\\python.exe research_macro\\fx_dollar_study.py
Out:  research_macro/fx_dollar_ideas.json
"""
import json
import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

OUT = Path(__file__).resolve().parent / "fx_dollar_ideas.json"
EVENT_START = "2004-01-01"          # ~22y of event history (FX =X series start Dec-2003)
HORIZONS = (5, 10, 21)
PRIMARY_H = 10                      # house single-name horizon = 10 sessions
MIN_GAP = 5                         # de-overlap: sessions between event starts
REGIMES = {"since_2025": "2025-01-01", "since_2026_03": "2026-03-01"}
PCT_WIN = 756                       # trailing 3y window for percentile ranks (no look-ahead)

# name, yahoo, sign (+1 = instrument rises when USD strengthens), group, vehicle
INSTR = [
    ("DXY",    "DX-Y.NYB", +1, "index",  {"future": "DX (ICE US Dollar Index)", "contract": "$1,000 x index (~$101k notional)", "note": "DX=F not on Yahoo; ICE contract, not CME"}),
    ("UUP",    "UUP",      +1, "index",  {"future": None, "contract": "ETF (Invesco DB USD Bull)", "note": "ETF proxy for DXY futures"}),
    ("EURUSD", "EURUSD=X", -1, "g10",    {"future": "6E (CME Euro FX) -- SELL", "contract": "EUR 125,000", "yahoo": "6E=F"}),
    ("USDJPY", "JPY=X",    +1, "g10",    {"future": "6J (CME Yen) -- SELL", "contract": "JPY 12,500,000", "yahoo": "6J=F"}),
    ("GBPUSD", "GBPUSD=X", -1, "g10",    {"future": "6B (CME Pound) -- SELL", "contract": "GBP 62,500", "yahoo": "6B=F"}),
    ("AUDUSD", "AUDUSD=X", -1, "g10",    {"future": "6A (CME Aussie) -- SELL", "contract": "AUD 100,000", "yahoo": "6A=F"}),
    ("NZDUSD", "NZDUSD=X", -1, "g10",    {"future": "6N (CME Kiwi) -- SELL", "contract": "NZD 100,000", "yahoo": "6N=F"}),
    ("USDCAD", "CAD=X",    +1, "g10",    {"future": "6C (CME CAD) -- SELL", "contract": "CAD 100,000", "yahoo": "6C=F"}),
    ("USDCHF", "CHF=X",    +1, "g10",    {"future": "6S (CME Swiss franc) -- SELL", "contract": "CHF 125,000", "yahoo": "6S=F"}),
    ("USDSEK", "SEK=X",    +1, "g10",    {"future": None, "contract": "spot/fwd (CME SEK futures illiquid)"}),
    ("USDNOK", "NOK=X",    +1, "g10",    {"future": None, "contract": "spot/fwd (CME NOK futures illiquid)"}),
    ("USDCNY", "CNY=X",    +1, "em",     {"future": "CME USD/CNH (CNH) -- BUY", "contract": "USD 100,000", "note": "CNH=X has no history on Yahoo; onshore CNY=X used for study"}),
    ("USDMXN", "MXN=X",    +1, "em",     {"future": "6M (CME Peso) -- SELL", "contract": "MXN 500,000", "yahoo": "6M=F"}),
    ("USDZAR", "ZAR=X",    +1, "em",     {"future": "6Z (CME Rand) -- SELL, thin", "contract": "ZAR 500,000"}),
    ("USDBRL", "BRL=X",    +1, "em",     {"future": "6L (CME Real) -- SELL, thin", "contract": "BRL 100,000"}),
    ("USDKRW", "KRW=X",    +1, "em",     {"future": None, "contract": "NDF only (no liquid US future)"}),
    # crosses -- not USD trades; tested because a strong-USD / rates-up / risk-off world often drags them
    ("AUDJPY", "AUDJPY=X", -1, "cross",  {"future": "SELL 6A + BUY 6J (notional-matched)", "contract": "AUD 100k vs JPY 12.5M legs"}),
    ("CHFJPY", "CHFJPY=X", +1, "cross",  {"future": "BUY 6S + SELL 6J (notional-matched)", "contract": "CHF 125k vs JPY 12.5M legs"}),
]
DRIVERS = {"TNX": "^TNX", "SPY": "SPY"}
FUTS = ["6E=F", "6J=F", "6B=F", "6A=F", "6C=F", "6S=F", "6M=F", "6N=F"]

MACRO_NOTE = {
    "DXY": "the broad (57.6% EUR-weighted) dollar index; the cleanest single read on USD strength.",
    "UUP": "ETF wrapper on DXY futures; near-identical to DXY.",
    "EURUSD": "rates-up in the US vs a slower ECB widens the 2y differential in USD's favour; EUR is DXY's biggest weight.",
    "USDJPY": "the purest rates-differential pair -- higher US yields pull it up -- but JPY is also the haven a seasonal equity drawdown would bid, so it cuts both ways.",
    "GBPUSD": "GBP is high-beta to global risk and gilt-market stress; a bond-vigilante episode has historically hit sterling hard.",
    "AUDUSD": "AUD is the liquid proxy for global growth/China and equity risk appetite; it is the natural short if stocks fade seasonally.",
    "NZDUSD": "NZD trades as a higher-beta AUD.",
    "USDCAD": "CAD is oil-linked; the USD leg dominates less than in EUR or JPY.",
    "USDCHF": "CHF is a haven; USDCHF tends NOT to rise in risk-off even when USD is strong.",
    "USDSEK": "SEK is the highest-beta G10 currency to European risk appetite.",
    "USDNOK": "NOK is oil- and risk-linked and illiquid in stress.",
    "USDCNY": "managed by the PBoC fix; moves are small and policy-driven.",
    "USDMXN": "MXN is a carry currency; it gaps weaker when equity vol spikes.",
    "USDZAR": "ZAR is a high-carry, high-vol EM currency sensitive to risk-off.",
    "USDBRL": "BRL is high carry with a fiscal-risk premium.",
    "USDKRW": "KRW tracks the semiconductor/export cycle and Asian equity flows.",
    "AUDJPY": "the classic risk-appetite cross: short AUDJPY = long the haven vs the growth currency; it fits a seasonal equity pullback, NOT a rates-up story (higher US yields tend to weaken JPY, which lifts AUDJPY).",
    "CHFJPY": "long CHFJPY = short JPY vs another low-yielder; it expresses 'higher global yields weaken the yen' without taking USD or equity-beta risk.",
}

# ------------------------------------------------------------------ rule family (pre-declared)
# All conditions are written in DOLLAR-DIRECTION terms on the signed series (see features()).
RULES = {
    "R1_trend_breakout":  "USD-direction close above its 65d AND 200d MA, 21d USD-direction change in top quintile (trailing-3y pct >= 80), and a new 21-session USD-direction extreme.",
    "R2_trend_pullback":  "USD-direction close above its 200d MA but below its 21d MA, and 5d USD-direction change in bottom quintile (<= 20th pct) -- buying a dip in a dollar uptrend.",
    "R3_washout_reversal":"21d USD-direction change in bottom decile (<= 10th pct) and close >= 1.5 stdev on the USD-weak side of the 200d MA -- dollar deeply sold, fade it.",
    "R4_turn_up":         "USD-direction close back above its 65d MA today after being below it 5 sessions ago, with 5d USD-direction change positive.",
    "R5_new_65d_extreme": "New 65-session USD-direction extreme (high for USD-up pairs, low for EURUSD-style pairs).",
    "R6_bear_rally":      "USD-direction close below its 200d MA but 5d USD-direction change in top decile (>= 90th pct) -- sharp dollar bounce inside a dollar downtrend.",
    "R7_state_match":     "Nearest-state match: same position vs 65d and 200d MA (USD-direction) AND same quintile of 21d USD-direction change as today.",
    "X1_rates_up":        "US 10y yield (^TNX) 21d change in its top quintile (trailing-3y pct >= 80) -- rates-up regime conditioning.",
    "X2_spx_breakout":    "SPY at a new 65-session closing high (equities just moved higher) -- tests USD forward returns after equity breakouts.",
}


def fetch():
    tick = [t for _, t, *_ in INSTR] + list(DRIVERS.values()) + FUTS
    raw = yf.download(tick, start="1995-01-01", progress=False, auto_adjust=False, threads=True)
    return raw["Close"]


def despike(s):
    """Remove one-day spike prints: a big move that fully reverses next day."""
    s = s.dropna().copy()
    r = np.log(s).diff()
    mad = r.abs().rolling(63, min_periods=20).median()
    nxt = r.shift(-1)
    bad = (r.abs() > 8 * mad) & (np.sign(nxt) == -np.sign(r)) & (nxt.abs() > 0.7 * r.abs())
    n_bad = int(bad.sum())
    s[bad] = np.nan
    return s.ffill(), n_bad


def features(px, sign):
    """Signed features. px = raw price; USD-direction return = sign * pct change."""
    f = pd.DataFrame(index=px.index)
    f["px"] = px
    for w in (21, 65, 200):
        f[f"ma{w}"] = px.rolling(w).mean()
        f[f"d_ma{w}"] = sign * (px - f[f"ma{w}"])          # >0 = on the USD-strong side
    for w in (5, 21, 65):
        f[f"ret{w}"] = sign * (px / px.shift(w) - 1)
    f["pct21_tr"] = f["ret21"].rolling(PCT_WIN, min_periods=252).rank(pct=True)
    f["pct5_tr"] = f["ret5"].rolling(PCT_WIN, min_periods=252).rank(pct=True)
    f["z200"] = f["d_ma200"] / px.rolling(200).std()
    sp = sign * px
    f["hi21"] = sp >= sp.rolling(21).max()
    f["hi65"] = sp >= sp.rolling(65).max()
    f["lo21"] = sp <= sp.rolling(21).min()      # USD-weak extreme
    f["lo65"] = sp <= sp.rolling(65).min()
    for h in HORIZONS:
        f[f"fwd{h}"] = sign * (px.shift(-h) / px - 1)
    return f


def state_key(row):
    q = min(int(row["pct21_tr"] * 5), 4) if pd.notna(row["pct21_tr"]) else -1
    return (row["d_ma65"] > 0, row["d_ma200"] > 0, q)


def rule_masks(f, drv, today_row, lag_drivers=False):
    """lag_drivers: Yahoo '=X' daily bars are stamped one day late vs US-close series
    (measured: corr(DXY_t, -EURUSD=X_{t+1}) = 0.84 vs 0.12 same-day). For =X histories the
    ^TNX / SPY drivers are therefore lagged one row to avoid a 1-day look-ahead."""
    if lag_drivers:
        drv = drv.shift(1)
    m = {}
    m["R1_trend_breakout"] = (f.d_ma65 > 0) & (f.d_ma200 > 0) & (f.pct21_tr >= 0.8) & f.hi21
    m["R2_trend_pullback"] = (f.d_ma200 > 0) & (f.d_ma21 < 0) & (f.pct5_tr <= 0.2)
    m["R3_washout_reversal"] = (f.pct21_tr <= 0.10) & (f.z200 <= -1.5)
    m["R4_turn_up"] = (f.d_ma65 > 0) & (f.d_ma65.shift(5) < 0) & (f.ret5 > 0)
    m["R5_new_65d_extreme"] = f.hi65.astype(bool)
    m["R6_bear_rally"] = (f.d_ma200 < 0) & (f.pct5_tr >= 0.9)
    k = state_key(today_row)
    q = np.floor((f.pct21_tr * 5).clip(upper=4.999))
    m["R7_state_match"] = ((f.d_ma65 > 0) == k[0]) & ((f.d_ma200 > 0) == k[1]) & (q == k[2])
    m["X1_rates_up"] = drv["tnx_pct21"].reindex(f.index, method="ffill") >= 0.8
    m["X2_spx_breakout"] = drv["spy_hi65"].reindex(f.index, method="ffill").fillna(False).astype(bool)
    return {k2: v.fillna(False).astype(bool) for k2, v in m.items()}


def deoverlap(mask):
    idx = np.flatnonzero(mask.values)
    keep, last = [], -10**9
    for i in idx:
        if i - last >= MIN_GAP:
            keep.append(i)
            last = i
    out = pd.Series(False, index=mask.index)
    out.iloc[keep] = True
    return out


def stats(f, ev, start=None):
    """Win/median/n for events vs base, per horizon, from `start`."""
    sl = f.loc[start:] if start else f.loc[EVENT_START:]
    evs = ev.reindex(sl.index).fillna(False)
    res = {}
    for h in HORIZONS:
        col = sl[f"fwd{h}"]
        base = col.dropna()
        e = col[evs].dropna()
        if len(base) == 0:
            continue
        bw = float((base > 0).mean() * 100)
        d = {"n": int(len(e)), "base_n": int(len(base)), "base_win": round(bw, 1),
             "base_median_pct": round(float(base.median() * 100), 3)}
        if len(e):
            w = float((e > 0).mean() * 100)
            d.update({"win": round(w, 1), "edge_pts": round(w - bw, 1),
                      "median_pct": round(float(e.median() * 100), 3),
                      "mean_pct": round(float(e.mean() * 100), 3)})
        res[f"{h}d"] = d
    return res


def describe(f, name, when):
    r = f.iloc[-1]
    ret21_hist = f["ret21"].loc[EVENT_START:].dropna()
    pct_full = float((ret21_hist <= r.ret21).mean() * 100)
    side = lambda v: "USD-strong side" if v > 0 else "USD-weak side"
    ext = []
    if r.hi21: ext.append("new 21-session USD-direction high")
    if r.hi65: ext.append("new 65-session USD-direction high")
    if r.lo21: ext.append("new 21-session USD-direction LOW")
    if r.lo65: ext.append("new 65-session USD-direction LOW")
    d = {
        "asof": str(f.index[-1].date()), "snapshot": when, "price": round(float(r.px), 5),
        "vs_ma21": side(r.d_ma21), "vs_ma65": side(r.d_ma65), "vs_ma200": side(r.d_ma200),
        "ma21": round(float(r.ma21), 5), "ma65": round(float(r.ma65), 5), "ma200": round(float(r.ma200), 5),
        "usd_dir_ret5_pct": round(float(r.ret5 * 100), 2), "usd_dir_ret21_pct": round(float(r.ret21 * 100), 2),
        "usd_dir_ret65_pct": round(float(r.ret65 * 100), 2),
        "ret21_pctile_full_2004on": round(pct_full, 1),
        "ret21_pctile_trailing3y": round(float(r.pct21_tr * 100), 1) if pd.notna(r.pct21_tr) else None,
        "dist_200d_stdev_usd_dir": round(float(r.z200), 2),
        "extremes": ext or ["none"],
    }
    d["text"] = (f"{name} {d['price']} ({when}, {d['asof']}): {d['vs_ma21']} of 21d, {d['vs_ma65']} of 65d, "
                 f"{d['vs_ma200']} of 200d; USD-dir chg 5d {d['usd_dir_ret5_pct']:+.2f}% / 21d {d['usd_dir_ret21_pct']:+.2f}% / "
                 f"65d {d['usd_dir_ret65_pct']:+.2f}%; 21d chg at {d['ret21_pctile_full_2004on']:.0f}th pct (full) / "
                 f"{d['ret21_pctile_trailing3y'] or 0:.0f}th (3y); {d['dist_200d_stdev_usd_dir']:+.2f} sd from 200d (USD-dir); "
                 f"{', '.join(d['extremes'])}.")
    return d


def seasonality(px, sign, start=None):
    s = px.dropna()
    if start:
        s = s.loc[start:]
    out = {}
    rows = {"october": [], "late_sep": [], "sep23_to_oct31": []}
    sessions, by_year = [], {}
    for y in sorted(set(s.index.year)):
        try:
            sep_end = s.loc[f"{y}-09-01":f"{y}-09-30"].iloc[-1]
            oct_end = s.loc[f"{y}-10-01":f"{y}-10-31"]
            if len(oct_end) < 15:
                continue
            oct_end = oct_end.iloc[-1]
            pre = s.loc[:f"{y}-09-23"]
            if len(pre) == 0 or (pd.Timestamp(f"{y}-09-23") - pre.index[-1]).days > 5:
                continue
            p22 = pre.iloc[-1]
        except IndexError:
            continue
        rows["october"].append(sign * (oct_end / sep_end - 1))
        rows["late_sep"].append(sign * (sep_end / p22 - 1))
        rows["sep23_to_oct31"].append(sign * (oct_end / p22 - 1))
        by_year[y] = round(float(rows["sep23_to_oct31"][-1] * 100), 2)
        sessions.append(len(s.loc[pre.index[-1]:f"{y}-10-31"]) - 1)
    for k, v in rows.items():
        v = np.array(v) * 100
        if len(v):
            out[k] = {"n": int(len(v)), "mean_pct": round(float(v.mean()), 2), "median_pct": round(float(np.median(v)), 2),
                      "pct_positive": round(float((v > 0).mean() * 100), 0)}
    # all-months base for October context (USD-direction % of positive months)
    m = s.resample("ME").last().pct_change().dropna() * sign * 100
    out["all_months"] = {"n": int(len(m)), "mean_pct": round(float(m.mean()), 2), "median_pct": round(float(m.median()), 2),
                         "pct_positive": round(float((m > 0).mean() * 100), 0)}
    # base rate for the Sep23->Oct31 window: every day's forward N-session USD-direction return
    if sessions:
        N = int(np.median(sessions))
        fw = (sign * (s.shift(-N) / s - 1)).dropna()
        bw = float((fw > 0).mean() * 100)
        sw = out["sep23_to_oct31"]
        edge = sw["pct_positive"] - bw
        out["sep23_to_oct31_vs_base"] = {
            "window_sessions": N, "base_win": round(bw, 1), "base_median_pct": round(float(fw.median() * 100), 2),
            "edge_pts": round(edge, 1), "score": round(edge * sw["n"] / (sw["n"] + 20), 2), "by_year": by_year}
    return out


def main():
    run_ts = dt.datetime.now()
    today = pd.Timestamp(run_ts.date())
    close = fetch()
    live_last = {c: (str(close[c].dropna().index[-1].date()), float(close[c].dropna().iloc[-1])) for c in close.columns if close[c].notna().any()}

    # drivers
    tnx = close["^TNX"].dropna()
    spy = close["SPY"].dropna()
    drv_close = {}
    for when in ("close", "intraday"):
        t = tnx[tnx.index < today] if when == "close" else tnx
        sp = spy[spy.index < today] if when == "close" else spy
        ch = t.diff(21)
        drv_close[when] = pd.DataFrame({
            "tnx_pct21": ch.rolling(PCT_WIN, min_periods=252).rank(pct=True),
        }).join(pd.DataFrame({"spy_hi65": sp >= sp.rolling(65).max()}), how="outer")

    feats, current, spikes, idea_rows, rets_for_corr = {}, {}, {}, [], {}
    for name, tk, sign, grp, veh in INSTR:
        if tk not in close:
            continue
        px, nb = despike(close[tk])
        spikes[name] = nb
        snaps = {}
        for when in ("close", "intraday"):
            p = px[px.index < today] if when == "close" else px
            if when == "intraday" and px.index[-1] < today:
                continue                                  # no live bar today
            snaps[when] = features(p, sign)
        feats[name] = snaps["close"]
        current[name] = {w: describe(fr, name, w) for w, fr in snaps.items()}
        rr = sign * px[px.index < today].pct_change()
        rets_for_corr[name] = rr.shift(-1) if tk.endswith("=X") else rr   # re-stamp =X to US-close dates

        # which rules are true today (either snapshot)?
        active = {}
        for when, fr in snaps.items():
            masks_now = rule_masks(fr, drv_close[when], fr.iloc[-1])
            for rk, mk in masks_now.items():
                if bool(mk.iloc[-1]):
                    active.setdefault(rk, []).append(when)
        # study on the complete-close history (forward returns need realised data anyway)
        f = snaps["close"]
        for rk, whens in active.items():
            # R7 depends on today's state; rebuild with the snapshot that triggered it (prefer intraday if both differ)
            ref_row = (snaps.get("intraday", f) if "intraday" in whens else f).iloc[-1]
            mk = rule_masks(f, drv_close["close"], ref_row, lag_drivers=tk.endswith("=X"))[rk]
            ev = deoverlap(mk.loc[EVENT_START:].reindex(f.index).fillna(False))
            full = stats(f, ev)
            reg = {rn: stats(f, ev, rs) for rn, rs in REGIMES.items()}
            p = full.get(f"{PRIMARY_H}d", {})
            n = p.get("n", 0)
            edge = p.get("edge_pts", float("nan"))
            med = p.get("median_pct", float("nan"))
            score = round(edge * n / (n + 20), 2) if n else None
            reasons = []
            if n < 15: reasons.append(f"n={n} < 15")
            if not (edge >= 3): reasons.append(f"edge10 {edge:+.1f} < +3")
            if not (med > 0): reasons.append(f"median10 {med:+.3f}% <= 0")
            drift = p.get("base_win", 50) > 60
            # regime flags
            def reg_edge(rn):
                s = reg[rn].get(f"{PRIMARY_H}d", {})
                return s.get("edge_pts"), s.get("n", 0)
            e25, n25 = reg_edge("since_2025")
            e26, n26 = reg_edge("since_2026_03")
            if e25 is None or n25 < 5:
                rflag = "recent regime too thin to judge"
            elif edge >= 3 and e25 >= 3:
                rflag = "edge in full history AND since 2025"
            elif edge >= 3 and e25 < 3:
                rflag = "edge in FULL HISTORY ONLY -- fading/absent since 2025"
            elif edge < 3 and e25 >= 3:
                rflag = "edge in RECENT REGIME ONLY -- not in long history"
            else:
                rflag = "no edge in either"
            h_pos = sum(1 for h in HORIZONS if full.get(f"{h}d", {}).get("edge_pts", -99) > 0)
            idea_rows.append({
                "id": f"{name}:{rk}", "instrument": name, "yahoo": tk, "group": grp,
                "direction": ("LONG " if sign > 0 else "SHORT ") + name + " (USD strength)",
                "vehicle": veh, "rule": rk, "setup_rule": RULES[rk], "triggered_on": whens,
                "current_setup": current[name].get("intraday" if "intraday" in whens else "close")["text"],
                "n": n, "win_pct": p.get("win"), "base_win_pct": p.get("base_win"), "edge_pts": edge,
                "median_fwd_pct": {h: full.get(f"{h}d", {}).get("median_pct") for h in HORIZONS},
                "base_median_fwd_pct": {h: full.get(f"{h}d", {}).get("base_median_pct") for h in HORIZONS},
                "full_history": full, "regime": reg,
                "score": score,
                "score_by_h": {h: (round(full[f'{h}d']['edge_pts'] * full[f'{h}d']['n'] / (full[f'{h}d']['n'] + 20), 2)
                                   if full.get(f'{h}d', {}).get('n') else None) for h in HORIZONS},
                "horizons_with_positive_edge": h_pos,
                "passes_gate": not reasons, "fail_reasons": reasons,
                "drift_flag": ("BASE RATE > 60% -- the pair drifts this way; only the edge counts" if drift else None),
                "regime_flag": rflag,
            })

    # theses (event-study ideas; seasonal ideas carry their own)
    for r in idea_rows:
        if "thesis" in r:
            continue
        p = r["full_history"].get(f"{PRIMARY_H}d", {})
        g25 = r["regime"]["since_2025"].get(f"{PRIMARY_H}d", {})
        g26 = r["regime"]["since_2026_03"].get(f"{PRIMARY_H}d", {})
        verdict = "PASSES the house gate" if r["passes_gate"] else "FAILS the house gate (" + "; ".join(r["fail_reasons"]) + ")"
        r["thesis"] = (
            f"{r['direction']}: {MACRO_NOTE.get(r['instrument'], '')} Today's setup -- {r['current_setup']} "
            f"Rule {r['rule']} ({r['setup_rule']}) has fired {r['n']} de-overlapped times since 2004; "
            f"10 sessions later the dollar-direction move was positive {p.get('win', float('nan'))}% of the time vs "
            f"{p.get('base_win')}% on all days (edge {r['edge_pts']:+.1f} pts), median {p.get('median_pct', float('nan')):+.2f}% vs base "
            f"{p.get('base_median_pct', float('nan')):+.2f}%. Since 2025: n={g25.get('n', 0)}, edge "
            f"{g25.get('edge_pts', float('nan')):+.1f} pts; since Mar-2026: n={g26.get('n', 0)}, edge {g26.get('edge_pts', float('nan')):+.1f} pts "
            f"({r['regime_flag']}). Verdict: {verdict}; shrunk score {r['score']}."
            + (f" Drift note: {r['drift_flag']}." if r["drift_flag"] else "")
        )

    # ---------------- rates -> dollar link (is 'rates up' still 'dollar up'?)
    link = {}
    t21 = tnx[tnx.index < today].diff(21)
    for name in ("DXY", "EURUSD", "USDJPY", "GBPUSD", "AUDUSD"):
        tk = dict((a, b) for a, b, *_ in INSTR)[name]
        sign = dict((a, c) for a, _, c, *_ in INSTR)[name]
        px, _ = despike(close[tk])
        px = px[px.index < today]
        if tk.endswith("=X"):                       # re-stamp =X one day earlier to US-close dates
            px = px.shift(-1).dropna()
        u21 = sign * px.pct_change(21)
        j = pd.concat([t21, u21], axis=1, keys=["tnx", "usd"]).dropna()
        link[name] = {k: (round(float(j.loc[s:].corr().iloc[0, 1]), 2), int(len(j.loc[s:])))
                      for k, s in (("2004_on", "2004-01-01"), ("2015_2024", "2015-01-01"),
                                   ("since_2025", "2025-01-01"), ("since_2026_03", "2026-03-01"))}
        link[name]["2015_2024"] = (round(float(j.loc["2015-01-01":"2024-12-31"].corr().iloc[0, 1]), 2),
                                   int(len(j.loc["2015-01-01":"2024-12-31"])))

    # ---------------- seasonality
    seas = {}
    for name, tk, sign, grp, veh in INSTR:
        if tk not in close:
            continue
        px, _ = despike(close[tk])
        px = px[px.index < today]
        seas[name] = {"since_2004": seasonality(px, sign, "2004-01-01")}
        if name == "DXY":
            seas[name]["since_1990"] = seasonality(px, sign)
        sv = seas[name]["since_2004"]
        if "sep23_to_oct31_vs_base" in sv:
            sb, sw = sv["sep23_to_oct31_vs_base"], sv["sep23_to_oct31"]
            reasons = []
            if sw["n"] < 15: reasons.append(f"n={sw['n']} < 15")
            if sb["edge_pts"] < 3: reasons.append(f"edge {sb['edge_pts']:+.1f} < +3")
            if sw["median_pct"] <= 0: reasons.append(f"median {sw['median_pct']:+.2f}% <= 0")
            yrs = sb["by_year"]
            last3 = {y: yrs[y] for y in sorted(yrs)[-3:]}
            idea_rows.append({
                "id": f"{name}:S1_seasonal", "instrument": name, "yahoo": tk, "group": grp,
                "direction": ("LONG " if sign > 0 else "SHORT ") + name + " (USD strength)",
                "vehicle": veh, "rule": "S1_seasonal_sep23_oct31",
                "setup_rule": f"Calendar only: enter at the Sep-23 close (today), exit Oct-31 close (~{sb['window_sessions']} sessions), every year since 2004.",
                # live only INSIDE the Sep-23 .. Oct-31 window (2026-11-02: it stayed 'triggered' after the window closed and kept ranking)
                "triggered_on": (["calendar"] if "09-23" <= __import__("datetime").date.today().strftime("%m-%d") <= "10-31" else []), "current_setup": current[name]["close"]["text"],
                "n": sw["n"], "win_pct": sw["pct_positive"], "base_win_pct": sb["base_win"], "edge_pts": sb["edge_pts"],
                "median_fwd_pct": {"window": sw["median_pct"]}, "base_median_fwd_pct": {"window": sb["base_median_pct"]},
                "full_history": {"window": sw}, "regime": {"last_3_years_pct": last3},
                "score": sb["score"], "passes_gate": not reasons, "fail_reasons": reasons,
                "drift_flag": ("BASE RATE > 60%" if sb["base_win"] > 60 else None),
                "regime_flag": "calendar idea: one observation per year; last 3 years shown",
                "thesis": (f"{('LONG ' if sign > 0 else 'SHORT ') + name}: seasonal window Sep-23 close -> Oct-31. Since 2004 the dollar-direction "
                           f"return was positive {sw['pct_positive']:.0f}% of {sw['n']} years (median {sw['median_pct']:+.2f}%, mean {sw['mean_pct']:+.2f}%) "
                           f"vs {sb['base_win']:.0f}% for any {sb['window_sessions']}-session window (edge {sb['edge_pts']:+.1f} pts, shrunk score {sb['score']}). "
                           f"Last 3 years: {last3}. October alone: {sv['october']['pct_positive']:.0f}% positive, median {sv['october']['median_pct']:+.2f}% -- "
                           f"most of the seasonal dollar strength is in the last week of September (late-Sep {sv['late_sep']['pct_positive']:.0f}% positive). "
                           + ("PASSES the house gate." if not reasons else "FAILS the house gate (" + "; ".join(reasons) + ").")),
            })
    # stocks for Brad's premise
    sp = close["SPY"].dropna()
    seas["SPY_(context)"] = {"since_1994": seasonality(sp[sp.index < today], +1, "1994-01-01")}

    # ---------------- correlation clusters (60 sessions, USD-direction daily returns)
    R = pd.DataFrame(rets_for_corr).dropna(how="all").iloc[-61:]
    C = R.corr(min_periods=40)
    passed = sorted([r for r in idea_rows if r["passes_gate"] and r["triggered_on"]], key=lambda r: -r["score"])   # ranked = firing now (2026-11-02)
    leaders, cl_of = [], {}
    for r in passed:
        inst = r["instrument"]
        if inst in cl_of:
            r["cluster"] = cl_of[inst]
            continue
        home = None
        for L in leaders:
            if pd.notna(C.loc[inst, L]) and C.loc[inst, L] > 0.85:
                home = L
                break
        if home is None:
            leaders.append(inst)
            home = inst
        cl_of[inst] = f"C:{home}"
        r["cluster"] = cl_of[inst]
    for r in idea_rows:
        r.setdefault("cluster", None)
        r["corr60_to_DXY"] = round(float(C.loc[r["instrument"], "DXY"]), 2) if pd.notna(C.loc[r["instrument"], "DXY"]) else None

    # one idea per cluster for the ranked list
    ranked, seen = [], set()
    for r in passed:
        if r["cluster"] in seen:
            continue
        seen.add(r["cluster"])
        r["cluster_members_also_passing"] = [x["id"] for x in passed if x["cluster"] == r["cluster"] and x["id"] != r["id"]]
        ranked.append(r)
    for i, r in enumerate(ranked, 1):
        r["rank"] = i

    out = {
        "meta": {
            "generated": run_ts.isoformat(timespec="seconds"),
            "note": "Research only. No trades placed. USD-direction = positive when the dollar strengthens (EURUSD etc. sign-flipped).",
            "event_window_start": EVENT_START, "horizons": HORIZONS, "primary_horizon": PRIMARY_H,
            "deoverlap_min_gap_sessions": MIN_GAP, "gate": "n>=15, edge10>=+3pts, median10>0",
            "score": "edge10 x n/(n+20)", "regimes": REGIMES,
            "snapshots": "close = latest complete session (today's partial bar dropped); intraday = today's live bar as if it closed there",
            "spike_prints_removed": spikes,
            "last_prints": live_last,
            "rules": RULES,
        },
        "current_setups": current,
        "ranked_ideas": [r["id"] for r in ranked],
        "ideas": sorted(idea_rows, key=lambda r: (-(r["score"] if r["score"] is not None else -99))),
        "corr60": {a: {b: (round(float(C.loc[a, b]), 2) if pd.notna(C.loc[a, b]) else None) for b in C.columns} for a in C.index},
        "seasonality": seas,
        "rates_dollar_link_corr_21d_changes": {"note": "corr(21d change in ^TNX, 21d USD-direction change); (corr, n days)", **link},
        "futures_quotes": {f: live_last.get(f) for f in FUTS},
    }
    OUT.write_text(json.dumps(out, indent=1, default=str))

    # ---------------- console summary
    print(f"wrote {OUT}")
    print("\nCURRENT (intraday if available)")
    for n_, d in current.items():
        print(" ", (d.get("intraday") or d["close"])["text"])
    print("\nALL TESTED IDEAS (sorted by score)")
    for r in out["ideas"]:
        p = r["full_history"].get("10d", r["full_history"].get("window", {}))
        g = r["regime"].get("since_2025", {}).get("10d", {})
        g2 = r["regime"].get("since_2026_03", {}).get("10d", {})
        if r["rule"].startswith("S1"):
            p = {"win": r["win_pct"], "base_win": r["base_win_pct"]}
            g = {"n": "yrs", "edge_pts": r["regime"]["last_3_years_pct"]}
        print(f"  {'PASS' if r['passes_gate'] else 'fail'} {r['id']:<32} {'/'.join(r['triggered_on']):<15} n={r['n']:<4} "
              f"win={p.get('win')} base={p.get('base_win')} edge={r['edge_pts']:+.1f} med5/10/21={r['median_fwd_pct']} "
              f"score={r['score']} | 25: n={g.get('n',0)} e={g.get('edge_pts')} | 26: n={g2.get('n',0)} e={g2.get('edge_pts')} | "
              f"{r['cluster']} {r['fail_reasons']}")
    print("\nRANKED:", out["ranked_ideas"])
    print("\nRATES->USD link:", json.dumps(link))
    print("\nSEASONALITY (USD-direction %)")
    for k, v in seas.items():
        for per, d in v.items():
            print(f"  {k:<14}{per:<11} Oct {d.get('october')}  lateSep {d.get('late_sep')}  Sep23-Oct31 {d.get('sep23_to_oct31')}  allMonths {d.get('all_months')}")


if __name__ == "__main__":
    main()
