"""rs_turn_feed.py - FORWARD TRACKING of the Compass stretch-then-turn fade (research_rs/prereg_rs_turn_forward_2026-11-28.json; Brad 2026-11-28 '1').
A Sector Compass member whose 21-day peer RSI was at its own 95th+ percentile within the prior 10 sessions and today closes back below 60 is logged
as 'FUND vs PROXY' short for 63 sessions -> web/data/rs_turn.json -> idea_feeds LEDGER_ONLY feed rs_turn (never Flash, the funnel, Testing Hub or
Auto Zone). No size. The evidence numbers are the in-sample cell that suggested it (rs_crossover.py) and are labelled as such; the forward record
in the idea ledger is the test. Runs nightly right after compass_lookbook.py (peer_rsi files fresh).
    python rs_turn_feed.py
"""
import bisect, json, sys
from datetime import datetime
from pathlib import Path
import numpy as np
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = Path(__file__).resolve().parent; W = BASE / "web/data"
EVIDENCE = {"win": 62.6, "base": 53.1, "n": 195, "med": 1.16, "src": "in-sample, rs_crossover.py U1 B_down +63 since 2021 (found, not yet tested forward)"}
H = 63; LOOK = 1        # the latest session only: the ledger enters every idea at the feed's asof close, so older signals would enter late (the forward evaluation recomputes every signal from the peer_rsi history anyway)

def causal_pct(v, minn=504):
    hist, out = [], np.full(len(v), np.nan)
    for i, x in enumerate(v):
        if x is None or np.isnan(x): continue
        k = bisect.bisect_right(hist, x); hist.insert(k, x)
        if len(hist) >= minn: out[i] = k / len(hist) * 100
    return out

def main():
    idx = json.loads((W / "peer_rsi" / "_index.json").read_text(encoding="utf-8"))
    ideas, asof = [], None
    try:
        import yfinance as yf, tempfile
        yf.set_tz_cache_location(tempfile.mkdtemp())
    except Exception:
        yf = None
    for t, meta in idx.items():
        p = W / "peer_rsi" / f"{t}.json"
        if not p.exists(): continue
        P = json.loads(p.read_text(encoding="utf-8")); d = P["d"]; r = np.array([np.nan if x is None else x for x in P["r21"]], dtype=float)
        if len(r) < 520: continue
        pc = causal_pct(r); n = len(r); asof = max(asof or d[-1], d[-1])
        proxy = "SPY" if meta["basket"].startswith("cap") else "RSP"
        for i in range(max(11, n - LOOK), n):
            pw = pc[i - 10:i]
            if np.all(np.isnan(pw)): continue
            if np.nanmax(pw) >= 95 and r[i] < 60 and r[i - 1] >= 60:
                ideas.append({"t": f"{t} vs {proxy}", "fund": t, "proxy": proxy, "dir": "short", "h": H, "date": d[i], "rsi21": round(float(r[i]), 1),
                              "peak_pct_10d": round(float(np.nanmax(pw))), "win": EVIDENCE["win"], "base": EVIDENCE["base"], "n": EVIDENCE["n"], "med": EVIDENCE["med"],
                              "signal": f"{t} peer RSI 21 rolled back below 60 ({r[i]:.1f}) after a top-5% stretch (peak pct {np.nanmax(pw):.0f}) - short {t} / long {proxy}, 63 sessions (forward test)"})
    # ratio price at the signal (the ledger also prices the ratio itself from price_sym)
    if ideas and yf is not None:
        try:
            syms = sorted({x["fund"] for x in ideas} | {x["proxy"] for x in ideas})
            px = yf.download(syms, period="10d", auto_adjust=True, progress=False)["Close"]
            for x in ideas:
                a, b = px[x["fund"]].dropna(), px[x["proxy"]].dropna()
                x["px"] = round(float(a.iloc[-1] / b.iloc[-1]), 6)
        except Exception as e:
            print("ratio price skipped:", e)
    out = {"asof": asof, "built": datetime.now().strftime("%Y-%m-%d %H:%M"), "prereg": "research_rs/prereg_rs_turn_forward_2026-11-28.json",
           "evidence": EVIDENCE, "ideas": ideas}
    (W / "rs_turn.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"rs_turn: {len(ideas)} signal(s) in the last {LOOK} sessions (asof {asof}): {[x['t'] + ' ' + x['date'] for x in ideas]}")

if __name__ == "__main__":
    main()
