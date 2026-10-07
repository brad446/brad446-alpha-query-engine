"""us_tenor_regime.py - US rates by TENOR in the current regime (Brad 2026-10-07: "run your tenor on US rates since March 1 with an even
greater weight placed since Aug 25 when Warsh gave his Jackson Hole address").

SERIES   US 2y / 5y / 10y / 30y constant-maturity yields (FRED DGS*, the global rates study's cache) + the 2s10s / 5s30s / 10s30s / 2s30s
         curves, in bp. 5y / 10y / 30y are extended past FRED's lag with the CBOE yield indexes (^FVX / ^TNX / ^TYX); 2y ends at FRED's last day.
SETUPS   exactly the global rates study's (global_rates_study.features / masks): STATE match (today's side of the 200d and 65d MAs and a similar
         21-session change), 21/65-session HIGH (continuation), 21/65-session LOW, BLOW-OFF, WASHOUT, DIP IN AN UPTREND.
READS    direction-neutral: P(the yield / curve is HIGHER h sessions later) after the setup vs on any day in the same window (the base), at
         h = 5 / 10 / 21. Edge > 0 = the move continued higher; edge < 0 = it reversed lower.
WINDOWS  full history | since 2025 | since 2026-03-01 (War-26) | since 2026-08-25 (Warsh, Jackson Hole) | WEIGHTED = since Mar-1 with every
         observation from Aug-25 on counted W = 3 times (Brad's 'even greater weight').
SAMPLE   short windows are read on DAILY observations (every day the setup was on; overlapping, so not independent) and the number of
         INDEPENDENT episodes (de-overlapped by the horizon) is printed beside every number - that n is the honest sample size.
  python research_macro/us_tenor_regime.py   ->  research_macro/us_tenor_regime.json
"""
import json, sys, warnings
from pathlib import Path
import numpy as np, pandas as pd
warnings.filterwarnings("ignore"); sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent; CACHE = HERE / "cache"
W_WARSH, MAR1, AUG25, Y25 = 3.0, pd.Timestamp("2026-03-01"), pd.Timestamp("2026-08-25"), pd.Timestamp("2025-01-01")
HS = (5, 10, 21)


def pct_rank_causal(x, win):
    a = x.values; out = np.full(len(a), np.nan)
    for i in range(win, len(a)):
        w = a[i - win:i]; w = w[np.isfinite(w)]
        if len(w) > win // 2 and np.isfinite(a[i]): out[i] = 100.0 * (w < a[i]).mean() + 50.0 * (w == a[i]).mean()
    return pd.Series(out, index=x.index)


def features(s, w21=504):                       # identical to global_rates_study.features
    f = pd.DataFrame({"x": s})
    f["ma21"], f["ma65"], f["ma200"] = s.rolling(21).mean(), s.rolling(65).mean(), s.rolling(200).mean()
    for k in (5, 21, 65): f[f"ch{k}"] = s.diff(k)
    f["p21"] = pct_rank_causal(f["ch21"], w21); f["p5"] = pct_rank_causal(f["ch5"], 252)
    f["hi21"] = s >= s.rolling(21).max(); f["lo21"] = s <= s.rolling(21).min()
    f["hi65"] = s >= s.rolling(65).max(); f["lo65"] = s <= s.rolling(65).min()
    return f


def masks(f, t):                                 # identical to global_rates_study.masks (+ lo21 for symmetry)
    m = {}
    if np.isfinite(t["ma200"]) and np.isfinite(t["p21"]):
        m["state"] = (np.sign(f["x"] - f["ma200"]) == np.sign(t["x"] - t["ma200"])) & (np.sign(f["x"] - f["ma65"]) == np.sign(t["x"] - t["ma65"])) & ((f["p21"] - t["p21"]).abs() <= 15)
    m["hi65"] = f["hi65"]; m["hi21"] = f["hi21"]; m["lo21"] = f["lo21"]; m["lo65"] = f["lo65"]
    m["blowoff"] = f["hi21"] & (f["p5"] >= 90); m["washout"] = f["lo21"] & (f["p5"] <= 10)
    m["dip_up"] = (f["x"] > f["ma200"]) & (f["ma65"] > f["ma200"]) & (f["p5"] <= 20)
    return m


def fred(sid):
    d = pd.read_csv(CACHE / f"fred_{sid}.csv"); d.columns = ["date", "v"]
    d["v"] = pd.to_numeric(d["v"], errors="coerce")
    return pd.Series(d["v"].values * 100, index=pd.to_datetime(d["date"])).dropna()      # bp


def extend(s, yt):
    try:
        import yfinance as yf
        h = yf.Ticker(yt).history(period="10d")["Close"]
        h.index = h.index.tz_localize(None).normalize()
        add = h[h.index > s.index[-1]] * 100
        if len(add): s = pd.concat([s, add])
    except Exception as e:
        print(f"  {yt}: no CBOE extension ({e})")
    return s


def read(s, mask, h, d0=None, d1=None, weighted=False):
    fw = (s.shift(-h) - s); ok = fw.notna()
    win = pd.Series(True, index=s.index)
    if d0 is not None: win &= s.index >= d0
    if d1 is not None: win &= s.index < d1
    ev = mask.fillna(False) & ok & win; base = ok & win
    w = pd.Series(1.0, index=s.index)
    if weighted: w[s.index >= AUG25] = W_WARSH
    def p_up(sel):
        ww = w[sel]
        return (float((ww * (fw[sel] > 0)).sum() / ww.sum() * 100) if ww.sum() > 0 else None), int(sel.sum())
    pe, nd = p_up(ev); pb, _ = p_up(base)
    pos = np.flatnonzero(ev.values); ind = 0; last = -10 ** 9           # independent episodes: de-overlap by the horizon
    for p in pos:
        if p - last >= h: ind += 1; last = p
    med = float(np.median(fw[ev])) if nd else None
    return {"up": round(pe, 1) if pe is not None else None, "base": round(pb, 1) if pb is not None else None,
            "edge": round(pe - pb, 1) if (pe is not None and pb is not None) else None, "med_bp": round(med, 1) if med is not None else None,
            "days": nd, "episodes": ind}


def main():
    Y = {2: fred("DGS2"), 5: extend(fred("DGS5"), "^FVX"), 10: extend(fred("DGS10"), "^TNX"), 30: extend(fred("DGS30"), "^TYX")}
    S = {f"US{t}y": Y[t] for t in (2, 5, 10, 30)}
    for a, b in ((2, 10), (5, 30), (10, 30), (2, 30)):
        S[f"US {a}s{b}s"] = (Y[b] - Y[a]).dropna()
    out = {"asof": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), "weight_since_warsh": W_WARSH, "series": {}}
    for name, s in S.items():
        s = s[~s.index.duplicated(keep="last")].sort_index()
        f = features(s); t = f.iloc[-1]; M = masks(f, t)
        firing = [k for k, m in M.items() if k != "state" and bool(m.iloc[-1])]
        cur = {"date": str(s.index[-1].date()), "level_bp": round(float(s.iloc[-1]), 1), "ch5": round(float(t["ch5"]), 1), "ch21": round(float(t["ch21"]), 1),
               "ch_since_mar1": round(float(s.iloc[-1] - s[s.index >= MAR1].iloc[0]), 1), "ch_since_aug25": round(float(s.iloc[-1] - s[s.index >= AUG25].iloc[0]), 1),
               "vs_ma200": round(float(t["x"] - t["ma200"]), 1), "firing": firing}
        rows = {}
        for sk in ["state"] + firing:
            if sk not in M: continue
            rows[sk] = {h: {"full": read(s, M[sk], h), "since_2025": read(s, M[sk], h, Y25), "since_mar1": read(s, M[sk], h, MAR1),
                            "since_aug25": read(s, M[sk], h, AUG25), "weighted": read(s, M[sk], h, MAR1, weighted=True)} for h in HS}
        out["series"][name] = {"current": cur, "setups": rows}
    (HERE / "us_tenor_regime.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    o = main()
    for name, d in o["series"].items():
        c = d["current"]
        print(f"\n{name}: {c['level_bp']}bp ({c['date']}) | 5d {c['ch5']:+} 21d {c['ch21']:+} | since Mar-1 {c['ch_since_mar1']:+} since Aug-25 {c['ch_since_aug25']:+} | firing {c['firing']}")
        for sk, hh in d["setups"].items():
            for h, r in hh.items():
                f_, m1, a25, wt = r["full"], r["since_mar1"], r["since_aug25"], r["weighted"]
                g = lambda x: (f"{x['up']:.0f}/{x['base']:.0f} {x['edge']:+.0f} ({x['episodes']}ep)" if x["up"] is not None else "   -   ")
                print(f"   {sk:8} +{h:2}d  full {g(f_):>18} | Mar-1 {g(m1):>16} | Aug-25 {g(a25):>16} | WEIGHTED {g(wt):>16} med {wt['med_bp']}bp")
