"""
close_fut_at.py - close a FUTURES position (in full, or --qty N of it) at a given ET minute's 1-min close, priced off IBKR (the exact contract month).
  python close_fut_at.py --id zsx26_short --time 10:28 [--qty N] [--why "desk stop (Brad)"] [--no-rebuild]
  --qty N = partial exit (default: the whole position). Calendar spreads (contract + contract2) price as near - far, both legs' HH:MM bars.
Why not close_at.py: that prices off Yahoo 1-min bars, which lag futures 10-15 min and fall back to a stale 'latest' print.
IBKR's CBOT/NYMEX 1-min bars on this account are ~10 min DELAYED too, so this WAITS (up to 30 min) for the HH:MM ET bar to exist and
fills at that bar's close - the true HH:MM print, booked a few minutes after the fact. Bars are requested with UTC stamps (formatDate=2)
and converted to ET, so exchange time zones (CT for CBOT) can't shift the minute. IDEMPOTENT per id/time. Logs to close_fut_at.log.
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, time, argparse, subprocess
from datetime import datetime
from pathlib import Path
import pandas as pd
D = Path(r"C:/Users/bsul/Documents/weighted_ad"); sys.path.insert(0, str(D))
from order_log import append_order
import ib_fetch
ap = argparse.ArgumentParser(); ap.add_argument("--id", required=True); ap.add_argument("--time", required=True)
ap.add_argument("--why", default="desk exit (Brad)"); ap.add_argument("--qty", type=int, default=0); ap.add_argument("--no-rebuild", action="store_true"); ap.add_argument("--max-wait", type=int, default=1800)
a = ap.parse_args()
LOG = D / "close_fut_at.log"
def log(s):
    print(s); LOG.open("a", encoding="utf-8").write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {s}\n")
TODAY = pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d"); TS = f"{TODAY} {a.time}"
pp, mp = D / "web/data/option_positions.json", D / "web/data/option_marks.json"
ol = json.loads((D / "web/data/order_log.json").read_text(encoding="utf-8"))
if any(o.get("id") == a.id and o.get("ts") == TS and o.get("action") in ("cover", "sell", "cut") for o in ol):
    log(f"{a.id}: already closed at {TS} - skip"); sys.exit(0)
p0 = next((x for x in json.loads(pp.read_text(encoding="utf-8")) if x["id"] == a.id), None)
if not p0 or p0.get("closed"): log(f"{a.id}: not open - skip"); sys.exit(0)
LEGS = [ib_fetch.parse_contract(c) for c in (p0["contract"], p0.get("contract2")) if c]     # 1 leg, or near + far for a calendar

def _leg_close(ib, root, ym):
    from ib_async import Future
    exch = ib_fetch._SPEC_EXCH[root]; ccy = ib_fetch._CCY.get(exch, "USD")          # 2026-10-01: EUR/GBP contracts (Eurex, ICE) + IBKR symbol map
    sym = getattr(ib_fetch, "_SYM", {}).get(root, root); tcl = ib_fetch._TCLASS.get(root, root)
    c = Future(sym, ym, exch, currency=ccy, tradingClass=tcl)
    if not ib.qualifyContracts(c): c = Future(sym, ym, exch, currency=ccy); ib.qualifyContracts(c)
    if exch == "ICEEU":                                                              # ICE expiry string is rejected - request by conId
        from ib_async import Contract
        c = Contract(secType="FUT", conId=c.conId, exchange=exch, currency=ccy)
    bars = ib.reqHistoricalData(c, endDateTime="", durationStr="7200 S", barSizeSetting="1 min", whatToShow="TRADES", useRTH=False, formatDate=2)
    seen = "?"
    for b in bars or []:
        t = pd.Timestamp(b.date); t = (t.tz_localize("UTC") if t.tzinfo is None else t).tz_convert("America/New_York"); seen = t.strftime("%H:%M")
        if t.strftime("%Y-%m-%d %H:%M") == TS: return float(b.close), seen
    return None, seen

def bar_close_at(hhmm):
    ib, _ = ib_fetch.connect(None)
    try:
        got = [_leg_close(ib, r, y) for r, y in LEGS]
    finally:
        ib.disconnect()
    if any(v is None for v, _ in got): return None, " / ".join(s_ for _, s_ in got)
    if len(got) == 2:                                   # spread value as the desk books it: fx_a*A - ratio2*fx_b*B (plain near - far when no fx/ratio)
        fa, fb, r2 = float(p0.get("fx_a", 1)), float(p0.get("fx_b", 1)), float(p0.get("ratio2", 1))
        return round(fa * got[0][0] - r2 * fb * got[1][0], 4), hhmm
    return got[0][0], hhmm

t0 = time.time(); px = None
while time.time() - t0 < a.max_wait:
    try:
        px, seen = bar_close_at(a.time)
        if px is not None: break
        log(f"{a.id}: {a.time} bar not published yet (latest {seen} ET) - waiting")
    except Exception as e:
        log(f"{a.id}: IBKR error {str(e)[:80]} - retrying")
    time.sleep(60)
if px is None:
    log(f"{a.id}: NO {a.time} print after {a.max_wait // 60} min - NOT closed. Close it manually."); sys.exit(1)

for _ in range(40):                                     # never write while a mark pass runs (it would overwrite us, or we it)
    # match the SCRIPT FILE names with a literal '.ps1' ([.]), so this probe's own command line (which contains the pattern) never matches itself
    _busy = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process -Filter \"name='powershell.exe'\" | Where-Object { $_.CommandLine -match 'pnl15[.]ps1|hourly_update[.]ps1' -and $_.CommandLine -notmatch 'Get-CimInstance' } | Measure-Object | Select-Object -ExpandProperty Count"], capture_output=True, text=True).stdout.strip()
    if _busy in ("0", ""): break
    log(f"{a.id}: mark pass running - waiting to write"); time.sleep(15)
pos = json.loads(pp.read_text(encoding="utf-8")); mk = json.loads(mp.read_text(encoding="utf-8"))   # re-read: a pass may have written meanwhile
p = next(x for x in pos if x["id"] == a.id)
if p.get("closed"): log(f"{a.id}: closed by another process meanwhile - skip"); sys.exit(0)
held = int(p.get("shares") or p.get("contracts") or 0); e = float(p["entry_prem"]); mult = float(p.get("mult") or 1); short = p.get("side") == "Short"
q = min(a.qty, held) if a.qty else held; left = held - q; full = left <= 0
cname = p["contract"] + (f"-{p['contract2']}" if p.get("contract2") else "")
rl = round(((e - px) if short else (px - e)) * q * mult)
p["realized"] = round(float(p.get("realized", 0))) + rl
for _k in ("contracts", "shares"):                       # futures spreads carry BOTH fields - zero/trim both (2026-10-01: DE left shares 7)
    if p.get(_k) is not None: p[_k] = left
if full: p["closed"] = True
else:
    import re as _re
    p["sym"] = _re.sub(r"\d+ of (\d+) lots", lambda m_: f"{left} of {m_.group(1)} lots", p["sym"])
p["note"] = (p.get("note", "") or "") + f" | {'EXIT' if full else 'PARTIAL'} {TS}: {'covered' if short else 'sold'} {q} @ {px} (IBKR {cname} {a.time} ET 1-min close) -> {rl:+,}; {left} left. {a.why}"
act = ("cover" if short else "sell") if full or short else "trim"
append_order(ts=TS, id=a.id, sym=p["sym"], action=act, side=p.get("side", "Long"), qty=q, unit="ct", px=px, kind="future",
             detail=f"DESK {'close 100%' if full else f'partial {q} of {held}'} @ {a.time} ET - {'covered' if short else 'sold'} {q} {cname} @ {px} (IBKR 1-min close); {left} left; {a.why}",
             usd=round(px * q * mult), realized=rl, status="filled")
mk.setdefault(a.id, {}).update({"contracts": left, **({"mark": px, "spot": px, "asof": f"{TS} EXIT"} if full else {})})
try:
    _plp = D / "production_list.json"; _pl = json.loads(_plp.read_text(encoding="utf-8"))
    if a.id in _pl.get("positions", {}) and p.get("margin_per"):
        _pl["positions"][a.id]["size"] = "closed" if full else f"{round(float(p['margin_per']) * left / 1250000 * 100, 1)}%"
        _plp.write_text(json.dumps(_pl, ensure_ascii=False, indent=1), encoding="utf-8")
except Exception: pass
pp.write_text(json.dumps(pos, ensure_ascii=False, indent=1), encoding="utf-8"); mp.write_text(json.dumps(mk, indent=1), encoding="utf-8")
log(f"{a.id}: {'covered' if short else 'sold'} {q} {cname} @ {px} = {rl:+,}; {left} left (position realized {p['realized']:+,})")
if not a.no_rebuild:
    PY = r"C:\Python314\python.exe"
    for s in ("live_protocol.py", "risk_model.py", "pnl_history.py", "build_radar_slate.py", "aqi_trading.py"):
        subprocess.run([PY, s], cwd=str(D), capture_output=True)
    subprocess.run([r"C:\Program Files\nodejs\npx.cmd", "wrangler", "pages", "deploy", "web_trading/", "--project-name=aqi-trading", "--branch=main", "--commit-dirty=true"],
                   cwd=str(D), capture_output=True, env={**__import__("os").environ, "CI": "true", "WRANGLER_SEND_METRICS": "false"})
    log("book rebuilt + terminal deployed")
