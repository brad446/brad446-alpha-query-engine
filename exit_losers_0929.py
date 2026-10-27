"""
exit_losers_0929.py - Brad 2026-09-29: exit the losing single-stock longs that are >= 3 sessions in production (VZ, ADP, SCHW, DUK)
at the 12:14 print (Brad moved it from 11:43, which had passed) - only those STILL at a loss on that print. One-shot; fills via close_at.py (the completed 12:14 1-min close).
"""
import json, subprocess, sys, time
from pathlib import Path
import pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
D = Path(__file__).parent; T = "12:14"; DAY = "2026-09-29"
IDS = ["d24_vz_t15", "d24_adp_t15", "d24_schw_t15", "d24_duk_t15"]
if pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d") != DAY: print("not today - nothing done"); sys.exit(0)
P = {p["id"]: p for p in json.loads((D / "web/data/option_positions.json").read_text(encoding="utf-8"))}
live = [i for i in IDS if i in P and not P[i].get("closed") and int(P[i].get("shares") or 0) > 0]
tks = [P[i]["ticker"] for i in live]
px = {}
for _ in range(8):
    x = yf.download(tks, period="1d", interval="1m", prepost=False, progress=False, auto_adjust=False)["Close"]
    x.index = x.index.tz_convert("America/New_York"); x = x[x.index.strftime("%Y-%m-%d") == DAY]
    sub = x[x.index.strftime("%H:%M") <= T]
    if len(sub) and sub.index[-1].strftime("%H:%M") == T:
        px = {t: float(sub[t].iloc[-1]) for t in tks}; break
    time.sleep(8)
if not px:
    px = {t: float(sub[t].dropna().iloc[-1]) for t in tks}; print("12:14 bar not published - using the latest print")
losers = [i for i in live if px[P[i]["ticker"]] < float(P[i]["entry_prem"])]
for i in live:
    print(f"{i}: entry {float(P[i]['entry_prem']):.2f} print {px[P[i]['ticker']]:.2f} -> {'EXIT (loss)' if i in losers else 'KEEP (not a loss at 12:14)'}")
if losers:
    subprocess.run([sys.executable, str(D / "close_at.py"), "--ids", ",".join(losers), "--time", T, "--no-rebuild",
                    "--why", "desk exit (Brad 2026-09-29): losing single-stock long >= 3 sessions in production, exited at the 12:14 print (moved from 11:43 by Brad)"], cwd=str(D))
