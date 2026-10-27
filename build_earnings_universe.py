"""build_earnings_universe.py -> web/data/earnings_universe.json - the TOP 400 US-listed stocks by market cap (companies, ADRs included), the
names the Query Machine's earnings-hedge mode covers (Brad 2026-10-21: "make sure we have the top 400 market cap stocks ... for the option
hedging questions during earnings season").

Source = Nasdaq's public stock screener (every NYSE / Nasdaq / NYSE American common stock and ADR with its market cap; no ETFs). One company
counts once: share classes (GOOGL / GOOG, BRK-A / BRK-B) collapse to the most-traded class, and the other classes ride along as `siblings`
(each has its own options and the same report date). Preferreds, warrants, units, rights and notes are excluded. Liveness check: a name
Yahoo has no recent close for is dropped (the hedge panel and earnings_export both need Yahoo / CBOE data).
Weekly is plenty (skips when the file is < 6 days old; --force rebuilds).   python build_earnings_universe.py [--force] [--n 400]
"""
import json, re, sys, time
from datetime import datetime
from pathlib import Path
import requests, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
BASE = Path(__file__).resolve().parent; OUT = BASE / "web" / "data" / "earnings_universe.json"
N = int(sys.argv[sys.argv.index("--n") + 1]) if "--n" in sys.argv else 400
BAD = re.compile(r"\b(zones|exchangeable|subordinated|preferred|warrants?|units?|rights?|notes? due|debentures?|depositary shares? representing .*preferred|% |trust preferred)\b", re.I)
CUT = re.compile(r"\s+(class [a-z]\b|series [a-z]\b|common stock|common shares|ordinary shares|american depositary|capital stock|new\b|sponsored|each representing|\(the\)).*$", re.I)

def company(name):
    n = CUT.sub("", name or "").strip(" ,.")
    return re.sub(r"[^a-z0-9 ]", "", n.lower()).strip()

def main():
    if OUT.exists() and "--force" not in sys.argv:
        age = (datetime.now() - datetime.fromtimestamp(OUT.stat().st_mtime)).days
        if age < 6: print(f"earnings universe is {age}d old - kept (use --force)"); return
    r = requests.get("https://api.nasdaq.com/api/screener/stocks?tableonly=true&download=true", timeout=60,
                     headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    rows = r.json()["data"]["rows"]
    def f(x):
        try: return float(str(x).replace("$", "").replace(",", "") or 0)
        except ValueError: return 0.0
    cos = {}
    for x in rows:
        sym, name, cap = x["symbol"].strip(), x["name"] or "", f(x["marketCap"])
        if not cap or "^" in sym or BAD.search(name): continue
        ysym = sym.replace("/", "-")
        k = company(name) or ysym
        dv = f(x["lastsale"]) * f(x["volume"])
        c = cos.setdefault(k, {"name": CUT.sub("", name).strip(" ,."), "cap": 0, "classes": []})
        c["cap"] = max(c["cap"], cap); c["classes"].append((dv, ysym)); c.setdefault("sector", x.get("sector") or ""); c.setdefault("country", x.get("country") or "")
    ranked = sorted(cos.values(), key=lambda c: -c["cap"])[: N + 60]          # spare names in case the liveness check drops a few
    prim = [max(c["classes"])[1] for c in ranked]
    live = set()
    for i in range(0, len(prim), 50):
        ch = prim[i:i + 50]
        try: px = yf.download(ch, period="10d", progress=False, auto_adjust=True)["Close"]
        except Exception: continue
        if isinstance(px, pd.Series): px = px.to_frame(ch[0])
        live |= {s for s in ch if s in px.columns and px[s].dropna().size}
        time.sleep(0.5)
    out, dead = [], []
    for c, p in zip(ranked, prim):
        if p not in live: dead.append(p); continue
        sib = [s for _dv, s in sorted(c["classes"], reverse=True) if s != p]
        out.append({"t": p, "name": c["name"], "cap": round(c["cap"]), "sector": c["sector"], "country": c["country"], "siblings": sib})
        if len(out) == N: break
    OUT.write_text(json.dumps({"built": datetime.now().strftime("%Y-%m-%d %H:%M"), "source": "Nasdaq stock screener (market cap), Yahoo liveness check",
                               "n": len(out), "floor_cap": out[-1]["cap"] if out else None, "dropped_no_data": dead, "stocks": out}, indent=0), encoding="utf-8")
    print(f"earnings universe: {len(out)} companies (floor {out[-1]['t']} ${out[-1]['cap']/1e9:.1f}B), {sum(len(x['siblings']) for x in out)} sibling share classes"
          + (f"; no Yahoo data, skipped: {', '.join(dead[:12])}" if dead else ""))

if __name__ == "__main__":
    main()
