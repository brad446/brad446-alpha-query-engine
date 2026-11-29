"""commodity_accel_feed.py - FORWARD TRACKING of commodity-ETF acceleration, both directions (research_ride/prereg_commodity_accel_forward_2026-11-29.json;
Brad 2026-11-29). LONG = new 126-session closing high on a rising, accelerating run -> long the ETF 21 sessions; SHORT_PAIR = new 126-session closing
low on a falling, accelerating run -> 'X vs DBC' short 63 sessions (DBC itself outright). -> web/data/commodity_accel.json -> idea_feeds LEDGER_ONLY
feed commodity_accel (never Flash, the funnel, Testing Hub or Auto Zone). No size. Evidence numbers = the in-sample cells, labelled.
    python commodity_accel_feed.py
"""
import json, sys, tempfile, warnings
from datetime import datetime
from pathlib import Path
import pandas as pd, yfinance as yf
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
yf.set_tz_cache_location(tempfile.mkdtemp())
BASE = Path(__file__).resolve().parent; W = BASE / "web/data"
UA = ["USO", "UNG", "UGA", "GLD", "SLV", "PPLT", "PALL", "CPER", "DBB", "DBA", "CORN", "WEAT", "SOYB", "DBC", "URA"]
EV = {"long": {"win": 62.1, "base": 56.7, "n": 227, "med": 2.36, "h": 21}, "short": {"win": 49.3, "base": 51.1, "n": 138, "med": 0.0, "h": 63}}

def main():
    C = yf.download(UA, period="2y", auto_adjust=True, progress=False, threads=True)["Close"]
    C.index = pd.to_datetime(C.index).tz_localize(None); C = C.dropna(how="all")
    asof = C.index[-1]; ideas = []
    ph = C.shift(1).rolling(126, min_periods=120).max(); pl = C.shift(1).rolling(126, min_periods=120).min()
    r63 = C / C.shift(63) - 1; acc = (C / C.shift(31) - 1) - (C.shift(31) / C.shift(63) - 1)
    L = (C >= ph) & (r63 > 0) & (acc > 0); S = (C <= pl) & (r63 < 0) & (acc < 0)
    for t in UA:
        if t not in C or pd.isna(C[t].iloc[-1]): continue
        for side, M in (("long", L), ("short", S)):
            s = M[t]
            if not bool(s.iloc[-1]) or bool(s.iloc[-11:-1].any()): continue
            e = EV[side]; pair = side == "short" and t != "DBC"
            sym = f"{t} vs DBC" if pair else t
            px = float(C[t].iloc[-1] / C["DBC"].iloc[-1]) if pair else float(C[t].iloc[-1])
            ideas.append({"t": sym, "etf": t, "dir": side, "h": e["h"], "date": str(asof.date()), "r63": round(float(r63[t].iloc[-1]) * 100, 1),
                          "acc": round(float(acc[t].iloc[-1]) * 100, 1), "px": round(px, 6), "win": e["win"], "base": e["base"], "n": e["n"], "med": e["med"],
                          "signal": (f"{t} new 126-day closing {'high' if side == 'long' else 'low'} on an accelerating run (63d {r63[t].iloc[-1]*100:+.1f}%) - "
                                     + (f"long {t}, 21 sessions" if side == "long" else (f"short {t} / long DBC, 63 sessions" if pair else "short DBC, 63 sessions")) + " (forward test)")})
    out = {"asof": str(asof.date()), "built": datetime.now().strftime("%Y-%m-%d %H:%M"), "prereg": "research_ride/prereg_commodity_accel_forward_2026-11-29.json",
           "evidence": EV, "ideas": ideas}
    (W / "commodity_accel.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"commodity_accel: {len(ideas)} new spell(s) on {asof.date()}: {[(x['t'], x['dir']) for x in ideas]}")

if __name__ == "__main__":
    main()
