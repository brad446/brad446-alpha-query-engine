"""outside_month_study.py - AQI-RN-2026-OUTSIDE-01 (Brad 2026-11-30: 'it could be a fun research project type of thing for clients' -> 'yes').

Monthly OUTSIDE REVERSALS (outside_reversal.py definition) across 100 large caps + index ETFs + sector SPDRs, 2000-01 .. 2026-10, run exactly as
registered in prereg_outside_month_2026-11-30.json: forward 21 / 63 / 126 / 252 sessions vs each name's own normal month-end, odds + payoff,
calendar-shift placebo (1000 draws). Writes results.json + charts (PNG) for the client piece. Research only.
    python research_outside/outside_month_study.py
"""
import json, sys, random
from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
STOCKS = ["NVDA","MSFT","AAPL","GOOGL","AMZN","META","AVGO","TSLA","BRK-B","LLY","JPM","WMT","V","ORCL","MA","NFLX","XOM","COST","JNJ","HD","PG","ABBV","BAC","KO",
          "UNH","PLTR","CRM","CVX","TMUS","WFC","CSCO","PM","IBM","ABT","GE","MRK","LIN","AMD","NOW","MS","AXP","ISRG","GS","INTU","ACN","DIS","TXN","RTX","QCOM","BKNG",
          "ADBE","CAT","T","VZ","PFE","AMGN","SPGI","BSX","UBER","BLK","C","NEE","HON","SYK","TJX","LOW","DHR","PGR","GILD","BA","UNP","ETN","ADP","MMC","COP","MU","ADI",
          "LRCX","KLAC","PANW","CRWD","ANET","MDT","VRTX","REGN","CB","SCHW","FI","SO","DE","MO","BMY","PLD","DUK","APH","CME","ICE","ELV","MCD","KKR"]
INDEX = ["SPY", "QQQ", "IWM", "DIA", "MDY"]
SECTOR = ["XLK", "XLF", "XLE", "XLV", "XLI", "XLY", "XLP", "XLU", "XLB", "XLRE", "XLC"]
CLS = {**{t: "stock" for t in STOCKS}, **{t: "index" for t in INDEX}, **{t: "sector" for t in SECTOR}}
H = [21, 63, 126, 252]
START, END = "2000-01-01", "2026-10-31"
FOCUS = "2023-10-30"
SIMS = 1000


def load():
    px = {}
    tick = STOCKS + INDEX + SECTOR
    for i in range(0, len(tick), 20):
        df = yf.download(tick[i:i + 20], start="1999-06-01", auto_adjust=True, progress=False, group_by="ticker", threads=True)
        for t in tick[i:i + 20]:
            try:
                x = df[t][["High", "Low", "Close"]].dropna()
            except Exception:
                continue
            x = x[(x["Close"] > 0) & (x["High"] >= x["Low"])]
            if len(x) > 300: px[t] = x
    return px


def events(x):
    """month-end rows: date (last session), session index, bull/bear flags; forward returns at each H from that close."""
    c = x["Close"].values; idx = x.index
    g = x.groupby([idx.year, idx.month])
    hi = g["High"].max().values; lo = g["Low"].min().values
    last = g.apply(lambda s: s.index[-1]).values
    pos = np.array([idx.get_loc(d) for d in last])
    cl = c[pos]
    rows = []
    for k in range(1, len(pos)):
        d = pd.Timestamp(last[k])
        if d < pd.Timestamp(START) or d > pd.Timestamp(END): continue
        outside = hi[k] > hi[k - 1] and lo[k] < lo[k - 1]
        bull = bool(outside and cl[k] > hi[k - 1]); bear = bool(outside and cl[k] < lo[k - 1])
        fwd = {h: (c[pos[k] + h] / cl[k] - 1) * 100 if pos[k] + h < len(c) else None for h in H}
        rows.append({"d": str(d.date()), "bull": bull, "bear": bear, "fwd": fwd})
    return rows


def main():
    px = load()
    print(f"loaded {len(px)} of {len(CLS)} names")
    E = {t: events(x) for t, x in px.items()}
    base = {}                                                     # name -> h -> (up share, median return) over ALL month-ends
    for t, rows in E.items():
        base[t] = {}
        for h in H:
            v = np.array([r["fwd"][h] for r in rows if r["fwd"][h] is not None])
            base[t][h] = (float((v > 0).mean()) if len(v) else None, float(np.median(v)) if len(v) else None)

    def cell(sig_pick, side, h, filt=lambda t, r: True):
        """pooled stats for the signals sig_pick(t) -> list of row indices; side +1 bull (long) / -1 bear (short)."""
        wins = exp = 0.0; n = 0; ex = []
        for t, rows in E.items():
            b_up, b_med = base[t][h]
            if b_up is None: continue
            for i in sig_pick(t):
                r = rows[i]; v = r["fwd"][h]
                if v is None or not filt(t, r): continue
                n += 1; fav = v * side
                wins += fav > 0; exp += b_up if side > 0 else 1 - b_up
                ex.append((v - b_med) * side)
        if not n: return None
        return {"n": n, "win": wins / n * 100, "base": exp / n * 100, "edge": (wins - exp) / n * 100,
                "ex_mean": float(np.mean(ex)), "ex_med": float(np.median(ex))}

    sig = {s: {t: [i for i, r in enumerate(rows) if r[s]] for t, rows in E.items()} for s in ("bull", "bear")}
    out = {"universe": len(E), "events": {s: sum(len(v) for v in sig[s].values()) for s in sig}, "cells": {}, "splits": {}, "placebo": {}}
    rng = random.Random(20261130)
    offs = [rng.choice([-1, 1]) * rng.randint(12, 120) for _ in range(SIMS)]
    for s, side in (("bull", 1), ("bear", -1)):
        for h in H:
            obs = cell(lambda t: sig[s][t], side, h)
            if not obs: continue
            pe, px_ = [], []
            for o in offs:                                            # same calendar offset for every name (keeps cross-name clustering)
                st = cell(lambda t: [(i + o) % len(E[t]) for i in sig[s][t]], side, h)
                if st: pe.append(st["edge"]); px_.append(st["ex_mean"])
            p_odds = (1 + sum(1 for v in pe if v >= obs["edge"])) / (1 + len(pe))
            p_pay = (1 + sum(1 for v in px_ if v >= obs["ex_mean"])) / (1 + len(px_))
            obs.update(p_odds=round(p_odds, 4), p_pay=round(p_pay, 4),
                       pass_odds=bool(obs["edge"] >= 5 and p_odds < 0.10), pass_pay=bool(obs["ex_mean"] > 0 and p_pay < 0.10),
                       placebo_edge_med=float(np.median(pe)), placebo_ex_med=float(np.median(px_)))
            out["cells"][f"{s}_{h}"] = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in obs.items()}
            # splits (reported, not tested)
            for lab, f in (("stock", lambda t, r: CLS[t] == "stock"), ("index", lambda t, r: CLS[t] == "index"), ("sector", lambda t, r: CLS[t] == "sector"),
                           ("pre_oct2023", lambda t, r: r["d"] < FOCUS), ("since_oct2023", lambda t, r: r["d"] >= FOCUS), ("since_2020", lambda t, r: r["d"] >= "2020-01-01")):
                sp = cell(lambda t: sig[s][t], side, h, f)
                if sp: out["splits"][f"{s}_{h}_{lab}"] = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in sp.items()}
            print(f"{s:4s} {h:3d}: n {obs['n']:4d} win {obs['win']:.1f} vs {obs['base']:.1f} ({obs['edge']:+.1f} pts, placebo p {p_odds:.3f}) | "
                  f"excess mean {obs['ex_mean']:+.2f}% med {obs['ex_med']:+.2f}% (p {p_pay:.3f}) | odds {'PASS' if obs['pass_odds'] else 'fail'} payoff {'PASS' if obs['pass_pay'] else 'fail'}")
    # clustering: how concentrated the signals are in calendar months
    for s in ("bull", "bear"):
        months = pd.Series([E[t][i]["d"][:7] for t in E for i in sig[s][t]]).value_counts()
        out[f"top_months_{s}"] = months.head(8).to_dict()
    # TSLA case + the average excess path (for the chart)
    out["tsla"] = [{"d": E["TSLA"][i]["d"], **{f"f{h}": (round(E["TSLA"][i]["fwd"][h], 1) if E["TSLA"][i]["fwd"][h] is not None else None) for h in H}} for i in sig["bull"].get("TSLA", [])]
    path = {}
    for s, side in (("bull", 1), ("bear", -1)):
        path[s] = []
        for h in H:
            c = out["cells"].get(f"{s}_{h}")
            path[s].append({"h": h, "ex_mean": c["ex_mean"] if c else None, "win": c["win"] if c else None, "base": c["base"] if c else None})
    out["path"] = path
    (HERE / "results_outside_month.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    print("months with the most signals:", {s: list(out[f'top_months_{s}'].items())[:4] for s in ('bull', 'bear')})
    print("TSLA:", out["tsla"])
    return out


if __name__ == "__main__":
    main()
