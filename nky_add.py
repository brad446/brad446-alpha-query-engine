"""nky_add.py - NKY-01 staggered build: add ONE OSE Nikkei Dec10 72,000/80,000 call spread per Tokyo session after the first hour
(Brad 2026-10-07: "staggered buying 1 contract each day over the next 5 days after the 1st hour of trading in Japan, not during US hours ...
the briefing had 5 days of zero to lower returns in it, hence the 5 day positioning").

Run by the one-shot tasks AQI_NKY01_Add_* at 21:10 ET (10:10 JST). Guards:
  - the position must be open, below its build target, and today's Tokyo session (JST date) not already filled  (idempotent)
  - ADD-GUARD: no adds once any ladder rung has fired (tp_fired / cl_fired) - the house rule for every staged build
  - LIVE two-sided quotes on both legs (IBKR, delayed type 3 for OSE on this account); retries every 2 minutes up to 30, else no fill
  - waits while an update pass (night_fut / hourly / pnl15) is writing the ledgers
Fill = the spread MID (desk convention for option buys). Currency: the position keeps mult = 1000 / fx_entry; an add at yen price p and
USDJPY fx is booked in entry-FX points p * fx_entry / fx, and entry_prem becomes the contract-weighted average, so
(mark - entry) * mult * contracts stays the exact USD P&L (see mark_ose_ibkr.py).   IBKR client id 51.
  python nky_add.py [--dry]
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import argparse, json, subprocess, sys, time
from datetime import datetime, timedelta
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = Path(__file__).resolve().parent; D = BASE / "web" / "data"
POS, MK, OL, LOG = D / "option_positions.json", D / "option_marks.json", D / "order_log.json", BASE / "nky_add.log"
PID, CLIENT_ID = "d06_nky01_dec10_72000_80000_cs", 51
ap = argparse.ArgumentParser(); ap.add_argument("--dry", action="store_true"); a = ap.parse_args()


def log(s):
    print(s); LOG.open("a", encoding="utf-8").write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {s}\n")


def busy():
    ps = ("if (Get-CimInstance Win32_Process -Filter \"name='powershell.exe'\" | Where-Object { $_.CommandLine -match "
          "'night_fut[.]ps1|hourly_update[.]ps1|pnl15[.]ps1' -and $_.CommandLine -notmatch 'Get-CimInstance' }) { exit 0 } else { exit 1 }")
    return subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True).returncode == 0


def quote():
    import ib_fetch as I
    from ib_async import Option, Forex
    ib = I.connect(client_id=CLIENT_ID)[0]
    ib.RequestTimeout = 30                               # 2026-10-08: TWS lost its account link at 21:10, an untimed request hung ~10h and bought at 20:23 JST
    try:
        ib.reqMarketDataType(3)
        fx_c = ib.qualifyContracts(Forex("USDJPY")); tf = ib.reqMktData(fx_c[0], "", False, False)
        tk = []
        for k, sg in ((72000.0, 1), (80000.0, -1)):
            cs = [d.contract for d in ib.reqContractDetails(Option("N225", "202612", k, "C", "OSE.JPN", currency="JPY")) if d.contract.lastTradeDateOrContractMonth == "20261210"]
            tk.append((k, sg, ib.reqMktData(cs[0], "", False, False)))
        ib.sleep(6)
        ok = lambda x: x is not None and x == x and x > 0
        fx = (tf.bid + tf.ask) / 2 if ok(tf.bid) and ok(tf.ask) else None
        if not fx or not all(ok(t.bid) and ok(t.ask) for _, _, t in tk): return None
        legs = {int(k): ((t.bid + t.ask) / 2, t.bid, t.ask) for k, _, t in tk}
        return {"px": round(sum(sg * (t.bid + t.ask) / 2 for _, sg, t in tk), 1), "fx": round(fx, 3), "legs": legs}
    finally:
        ib.disconnect()


def main():
    now = datetime.now(); jst_dt = now + timedelta(hours=13); jst = jst_dt.strftime("%Y-%m-%d")     # ET -> JST (EDT +13)
    if not (10 <= jst_dt.hour < 15):                     # Tokyo day session after its first hour only (a task fired late after sleep must not buy)
        log(f"{PID}: {jst_dt:%Y-%m-%d %H:%M} JST is outside the 10:00-15:00 JST window - MISSED, no add (desk to decide)"); return
    P = json.loads(POS.read_text(encoding="utf-8")); p = next((x for x in P if x["id"] == PID), None)
    if not p or p.get("closed"): log(f"{PID}: not open - nothing to do"); return
    bp = p.get("build_plan") or {}; fills = bp.get("fills", []); n = int(p.get("contracts") or 0)
    if p.get("tp_fired") or p.get("cl_fired"): log(f"{PID}: a ladder rung has fired ({p.get('tp_fired')} / {p.get('cl_fired')}) - ADD-GUARD, no add"); return
    if n >= int(bp.get("target", 5)): log(f"{PID}: build complete ({n}/{bp.get('target')})"); return
    if jst not in bp.get("sessions_jst", []): log(f"{PID}: {jst} JST is not a planned build session {bp.get('sessions_jst')} - no add"); return
    if any(f.get("jst", "")[:10] == jst for f in fills): log(f"{PID}: {jst} JST already filled - skip"); return
    q = None
    for i in range(16):
        q = quote()
        if q: break
        log(f"{PID}: no two-sided quote on both legs (try {i+1}/16) - retry in 2 min"); time.sleep(120)
    if not q: log(f"{PID}: NO FILL for {jst} JST - legs never two-sided in 30 min (desk to decide)"); return
    fx0 = float(p["fx_entry"]); pe = round(q["px"] * fx0 / q["fx"], 2)                  # this fill in entry-FX points
    new_entry = round((float(p["entry_prem"]) * n + pe) / (n + 1), 2)
    usd = round(q["px"] * 1000 / q["fx"])
    line = (f"STAGGER {n+1}/{bp.get('target', 5)} - bought 1 @ {q['px']:,.0f} mid (72000C {q['legs'][72000][1]:g}/{q['legs'][72000][2]:g}, "
            f"80000C {q['legs'][80000][1]:g}/{q['legs'][80000][2]:g}), USDJPY {q['fx']} = ${usd:,}; avg entry {p['entry_prem']} -> {new_entry} (entry-FX pts)")
    if a.dry: log("DRY " + line); return
    for _ in range(30):
        if not busy(): break
        time.sleep(20)
    now = datetime.now(); jst_now = now + timedelta(hours=13)                                         # RE-CHECK the window at booking time:
    if not (10 <= jst_now.hour < 15) or jst_now.strftime("%Y-%m-%d") != jst:                         # a hung quote/wait must never book a stale or
        log(f"{PID}: quote/wait ran past the window ({jst_now:%Y-%m-%d %H:%M} JST) - NOT booked (desk to decide)"); return   # out-of-session price
    P = json.loads(POS.read_text(encoding="utf-8")); p = next(x for x in P if x["id"] == PID)          # re-read after the wait
    if any(f.get("jst", "")[:10] == jst for f in (p.get("build_plan") or {}).get("fills", [])): log(f"{PID}: {jst} filled meanwhile - skip"); return
    n = int(p["contracts"]); new_entry = round((float(p["entry_prem"]) * n + pe) / (n + 1), 2)
    p["contracts"] = n + 1; p["orig_qty"] = n + 1; p["entry_prem"] = new_entry
    p.setdefault("build_plan", {}).setdefault("fills", []).append({"ts_et": now.strftime("%Y-%m-%d %H:%M"), "jst": f"{jst} {(now + timedelta(hours=13)):%H:%M}",
                                                                    "px": q["px"], "fx": q["fx"], "qty": 1, "px_entry_fx": pe})
    POS.write_text(json.dumps(P, ensure_ascii=False, indent=1), encoding="utf-8")
    M = json.loads(MK.read_text(encoding="utf-8"))
    if PID in M: M[PID].update({"entry": new_entry, "contracts": n + 1,            # RESET the water marks at every add (2026-10-09): ladder_exec's profit-lock
                                "run_hi": pe, "run_lo": pe, "sess_hi": pe, "sess_lo": pe, "sess_open": pe})   # re-prices the stored run_hi at the NEW avg x NEW qty -
                                                                                   # a pre-add high read as a phantom +$2,584 peak and stopped all 3 ct out
    MK.write_text(json.dumps(M, indent=1), encoding="utf-8")
    O = json.loads(OL.read_text(encoding="utf-8"))
    O.append({"ts": now.strftime("%Y-%m-%d %H:%M"), "date": now.strftime("%Y-%m-%d"), "id": PID, "sym": p["sym"], "action": "buy", "side": "Long", "qty": 1,
              "unit": "ct", "px": q["px"], "kind": "options", "detail": line, "usd": usd, "realized": None, "status": "filled"})
    OL.write_text(json.dumps(O, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"{PID}: " + line)
    for s in ("mark_ose_ibkr.py", "live_protocol.py", "aqi_trading.py"):
        subprocess.run([sys.executable, str(BASE / s)], cwd=BASE, capture_output=True)
    log(f"{PID}: book rebuilt (deploy follows on the next night_fut pass)")


if __name__ == "__main__":
    main()
