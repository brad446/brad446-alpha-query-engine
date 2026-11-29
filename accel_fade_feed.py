"""accel_fade_feed.py - FORWARD TRACKING of 'fade accelerating breakouts' (research_ride/prereg_accel_fade_forward_2026-11-29.json; Brad 2026-11-29).
A Range-Close stock / ETF (cash-like funds excluded) at a new 126-session closing high on a rising, accelerating 63-session run is logged as
'X vs RSP' short for 63 sessions -> web/data/accel_fade.json -> idea_feeds LEDGER_ONLY feed accel_fade (never Flash, the funnel, Testing Hub or
Auto Zone). No size. Evidence numbers = the in-sample reversed cell that suggested it (ride_study.py), labelled as such.
    python accel_fade_feed.py
"""
import json, sys, tempfile, warnings
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
yf.set_tz_cache_location(tempfile.mkdtemp())
BASE = Path(__file__).resolve().parent; W = BASE / "web/data"
EVIDENCE = {"win": 57.2, "base": 51.3, "n": 339, "med": 1.16, "src": "in-sample, ride_study.py T2 long REVERSED, stocks +63 since 2020 (found, not yet tested forward)"}
H = 63

def main():
    ru = json.loads((W / "rangeclose_universe.json").read_text(encoding="utf-8"))
    tk = lambda x: (x["t"] if isinstance(x, dict) else x[0] if isinstance(x, list) else x).replace(".", "-")
    names = sorted({tk(x) for x in ru["stocks"]} | {tk(x) for x in ru["etfs"]})
    C = yf.download(names + ["RSP"], period="2y", auto_adjust=True, progress=False, threads=True)["Close"]
    C.index = pd.to_datetime(C.index).tz_localize(None); C = C.dropna(how="all")
    asof = C.index[-1]; ideas = []
    vol = np.log(C / C.shift(1)).iloc[-252:].std() * np.sqrt(252)
    ph = C.shift(1).rolling(126, min_periods=120).max(); r63 = C / C.shift(63) - 1
    acc = (C / C.shift(31) - 1) - (C.shift(31) / C.shift(63) - 1)
    sig = (C >= ph) & (r63 > 0) & (acc > 0)
    for t in names:
        if t not in C or pd.isna(C[t].iloc[-1]) or not (vol.get(t, 0) >= 0.03): continue
        s = sig[t]
        if not bool(s.iloc[-1]) or bool(s.iloc[-11:-1].any()): continue          # first day of a spell
        rsp = C["RSP"].iloc[-1]
        ideas.append({"t": f"{t} vs RSP", "name": t, "dir": "short", "h": H, "date": str(asof.date()), "r63": round(float(r63[t].iloc[-1]) * 100, 1),
                      "acc": round(float(acc[t].iloc[-1]) * 100, 1), "px": round(float(C[t].iloc[-1] / rsp), 6), "win": EVIDENCE["win"], "base": EVIDENCE["base"],
                      "n": EVIDENCE["n"], "med": EVIDENCE["med"],
                      "signal": f"{t} new 126-day closing high on an accelerating run (63d {r63[t].iloc[-1]*100:+.1f}%, accel {acc[t].iloc[-1]*100:+.1f} pts) - short {t} / long RSP, 63 sessions (forward test)"})
    out = {"asof": str(asof.date()), "built": datetime.now().strftime("%Y-%m-%d %H:%M"), "prereg": "research_ride/prereg_accel_fade_forward_2026-11-29.json",
           "evidence": EVIDENCE, "ideas": ideas}
    (W / "accel_fade.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"accel_fade: {len(ideas)} new spell(s) on {asof.date()}: {[x['name'] for x in ideas]}")

if __name__ == "__main__":
    main()
