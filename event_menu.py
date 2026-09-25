"""
event_menu.py - "find the best available trade on the board for the event that was registered" (Brad, 2026-09-22).

Given a registered TOP-5 DAY (a stock's point-in-time top-5 up-day of its trailing year) of size R%:
  ANALOGS   every top-5 day across the universe whose gain was >= MAG x R  (default 0.7 - Brad's example: ARM +17% -> analogs >= +12%)
  MENU      LONG / SHORT at the signal close, hold 1 / 5 / 10 / 21 / 65 sessions;  LONG on the day-5 dip (only if day-5 close < signal
            close) held to day 21 or day 65
  BASE      the same universe, any day, the same holding length and direction, in the SAME window (like-for-like)
  VALID     wins >= 50% with a POSITIVE median in its own direction AND beats its base by >= +3 pts   (a trade that "beats base" but
            still loses money - e.g. a 65-day short after a spike: 41% vs 26% base, median -12% - is NOT a trade)
  AGREE     the stock's OWN history of top-5 days (any size, same window family) must also beat ITS own base for the same trade (>= 5 own
            events); disagreement = no listing (the lenses split on ARM 2026-09-22)
  SCORE     edge x n/(n+20)  (sample shrink).  1-session holds are shown but never picked: the study runs after the signal close,
            so a trade that ends at the next close cannot be placed in time.
Windows: "cur" since 2025-07-01 (default, the current environment) and "ai" since 2023-04-01 (context). Nothing earlier.
"""
import numpy as np, pandas as pd
HS = [1, 5, 10, 21, 65]; DIP = [(16, 21), (60, 65)]           # (sessions held after the day-5 entry, exit day)
ANCH = {"cur": "2025-07-01", "ai": "2023-04-01"}
MAG, MIN_WIN, MIN_EDGE, SHRINK, MIN_OWN = 0.7, 50.0, 3.0, 20, 5

def build(px, win=252, topk=5, start=ANCH["ai"]):
    """px: DataFrame of adjusted closes (columns = tickers). Returns (E events, B base dict {h: (tk array, date array, ret array)})."""
    ev, bt, bd, br = [], {h: [] for h in HS + [d for d, _ in DIP]}, {h: [] for h in HS + [d for d, _ in DIP]}, {h: [] for h in HS + [d for d, _ in DIP]}
    s0 = pd.Timestamp(start)
    for tk in px.columns:
        c = px[tk].dropna()
        if len(c) < win + 30: continue
        v = c.values; ix = c.index; n = len(v); r = c.pct_change(); rv = r.values
        thr = r.rolling(win).apply(lambda w: np.sort(w[~np.isnan(w)])[-topk] if (~np.isnan(w)).sum() >= topk else np.nan, raw=True).values
        for i in range(n):
            if ix[i] < s0: continue
            for h in bt:
                if i + h < n: bt[h].append(tk); bd[h].append(ix[i]); br[h].append((v[i + h] / v[i] - 1) * 100)
            if np.isfinite(thr[i]) and rv[i] >= thr[i] and rv[i] > 0:
                e = {"tk": tk, "d": ix[i], "ret": rv[i] * 100, "dip": bool(i + 5 < n and v[i + 5] < v[i])}
                for h in HS: e[f"L{h}"] = (v[i + h] / v[i] - 1) * 100 if i + h < n else np.nan
                for h, _x in DIP: e[f"D{h}"] = (v[i + 5 + h] / v[i + 5] - 1) * 100 if i + 5 + h < n else np.nan
                ev.append(e)
    B = {h: (np.array(bt[h]), np.array(bd[h], dtype="datetime64[ns]"), np.array(br[h])) for h in bt}
    return pd.DataFrame(ev), B

def _trades():
    out = [(f"L{h}", 1, h, f"LONG at the signal close, hold {h}") for h in HS] + [(f"L{h}", -1, h, f"SHORT at the signal close, hold {h}") for h in HS]
    out += [(f"D{h}", 1, h, f"LONG on the day-5 dip, hold to day {x}") for h, x in DIP]
    return out

def _base(B, h, s0, sign, tk=None):
    t, d, r = B[h]; m = d >= np.datetime64(pd.Timestamp(s0))
    if tk is not None: m &= (t == tk)
    x = r[m] * sign
    return (float((x > 0).mean() * 100) if len(x) else None), len(x)

def menu(E, B, tk, ret, window="cur", mag=MAG):
    """The full trade menu for a registered event (tk, ret%). Returns dict(best, best_pooled, trades[], analogs, dates)."""
    s0 = ANCH[window]; a = E[(E.d >= pd.Timestamp(s0)) & (E.ret >= mag * ret)]
    own = E[(E.tk == tk) & (E.d >= pd.Timestamp(ANCH["ai"]))]                  # the stock's own top-5 days (any size) - AI-era family
    rows = []
    for col, sign, h, name in _trades():
        src = a[a.dip] if col.startswith("D") else a
        x = src[col].dropna() * sign
        if len(x) < 8: continue
        w = float((x > 0).mean() * 100); bw, _ = _base(B, h, s0, sign); med = float(x.median())
        osrc = own[own.dip] if col.startswith("D") else own
        ox = osrc[col].dropna() * sign
        ow = float((ox > 0).mean() * 100) if len(ox) else None; obw, _ = _base(B, h, ANCH["ai"], sign, tk)
        valid = w >= MIN_WIN and med > 0 and (w - bw) >= MIN_EDGE
        agree = bool(len(ox) >= MIN_OWN and ow is not None and obw is not None and ow > obw)
        rows.append({"key": col + ("S" if sign < 0 else ""), "name": name, "dir": "long" if sign > 0 else "short", "h": h, "n": len(x), "dates": int(src.loc[x.index, "d"].nunique()),
                     "win": round(w, 1), "base": round(bw, 1), "edge": round(w - bw, 1), "med": round(med, 2),
                     "p25": round(float(np.percentile(x, 25)), 1), "p75": round(float(np.percentile(x, 75)), 1),
                     "own_n": len(ox), "own_win": (round(ow, 1) if ow is not None else None), "own_base": (round(obw, 1) if obw is not None else None),
                     "valid": valid, "agree": agree, "score": round((w - bw) * len(x) / (len(x) + SHRINK), 2)})
    rows.sort(key=lambda r: -r["score"])
    # a 1-session hold from the signal close is NOT actionable: the study runs after that close, so the trade is over before it can be placed
    for r in rows: r["actionable"] = r["h"] > 1
    best = next((r for r in rows if r["valid"] and r["agree"] and r["actionable"]), None)
    bestp = next((r for r in rows if r["valid"] and r["actionable"]), None)
    return {"window": window, "mag": mag, "thr": round(mag * ret, 1), "analogs": len(a), "dates": int(a.d.nunique()), "own": len(own),
            "best": best, "best_pooled": bestp, "trades": rows}
