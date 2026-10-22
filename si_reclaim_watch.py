"""
si_reclaim_watch.py - AQI-ES-2026-SI-01 "The Drop Is Buyable. The Break Isn't." (Brad 2026-09-28: build the trade with the new
weighting model, best practices). A GATED entry: nothing is bought on the break; silver length is added only if the December
contract SETTLES back above its own 65-day MA inside the ten-session window, and never after a second -4% session.

  CONTRACT  everything is judged on ONE contract, SIZ26 (Dec). The brief's live read mixed contracts: Yahoo's continuous SI=F
            rolled Sep -> Dec over the weekend, so "61.75, -3.9% from 64.245" compared Dec today with Sep's Friday settle. Same
            contract, the drop was -4.9% (Dec settled 64.801 Friday). Dec terms: trigger = settle <= 62.209; reclaim = settle > the
            Dec 65-day MA (~63.4-63.6 over the window, NOT the brief's Sep-terms 62.6-62.8).
  SETTLE    prior sessions: IBKR SIZ26 daily bars (= the exchange settles, checked to the tick). Today, at the 13:45 run: the IBKR SIZ26 1-min bar at 13:24 ET
            (the settlement minute; checked vs Yahoo settles Sep 23-25: within 0.08%). A reading within 0.15% of a threshold is
            BORDERLINE - no action until the 09:40 run confirms it against the official settle the next morning.
  SIZE      Kelly + Brier BLEND on the brief's honest cohort (entry ON the reclaim close, 8 of 24 events, 5 of 8 up to trigger day
            63, median +3.4%): house Kelly f 0.113 -> 3.5% (floor); Brier vs silver's 2010-2026 base (53.1% up over 57 sessions -
            the sample's own period; rc_hist SI=F only starts Jun 2024 and says 65.8%, which would make Brier refuse). Re-based
            2026-09-28 on fut_base.py (IBKR real-volume window + Yahoo depth validated vs IBKR, corr 0.9998): 54.0% -> Brier 3.07%;
            Blend 3.28% of NAV = $41,000 in SLV (1 micro SI contract would be ~4.9% - SLV sizes the model exactly).
  EXITS     stop  = the brief's waterfall line, -10% from the trigger settle, carried into SLV as % of the fill (resting stop, so it
                    fires on the intraday low - stricter than the brief's close);
            20/30/30/20 targets at +4 / +8 / +12 / +18% (the reclaim cohort's day-63 outcomes: median +3.4%, 75th pct ~+13%);
            time  = trigger day 63 = 2026-12-28 (horizon_d, the time rung).
  STATE     web/data/si_reclaim_state.json  (pending_trigger -> armed -> entered | defensive | expired | no_trigger)

  python si_reclaim_watch.py --run close      # 13:45 ET: judge today's settle (proxy)
  python si_reclaim_watch.py --run morning    # 09:40 ET: confirm a BORDERLINE read against yesterday's official settle
  add --dry to print the decision without writing or trading
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import sys, json, argparse, subprocess
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd

D = Path(__file__).parent; sys.path.insert(0, str(D)); DATA = D / "web/data"
ST = DATA / "si_reclaim_state.json"
TRIGGER_DAY, PRIOR_SETTLE, WINDOW_END, TIME_STOP = "2026-09-28", 64.801, "2026-10-12", "2026-12-28"
HOLIDAYS = ["2026-11-26", "2026-12-25"]
NAV, BLEND = 1_250_000, 0.0328
BORDER = 0.0015
SRC = "AQI-ES-2026-SI-01"

def official_settles():
    """SIZ26 daily settles from IBKR (Brad 2026-09-28: IBKR for the critical data). IBKR's daily futures bar closes AT the
    settlement price - checked Sep 23-25: 64.965 / 64.000 / 64.800 vs the exchange's 64.964 / 64.002 / 64.801. Today's bar is
    dropped (still live); today's settle comes from the 13:24 settlement-minute proxy."""
    import ib_fetch as F
    ib, _ = F.connect(client_id=44)
    try:
        d = F.hist_spec(ib, "SI", "COMEX", "202612", "1 Y", "1 day")
    finally:
        ib.disconnect()
    z = d["Close"].dropna(); z.index = pd.DatetimeIndex(z.index).normalize()
    today = pd.Timestamp(datetime.now().strftime("%Y-%m-%d"))
    if datetime.now().strftime("%H:%M") < "17:15": z = z[z.index < today]          # today's bar is not a settle until the session ends
    return z

def proxy_settle(day):
    """IBKR SIZ26 1-min bar at 13:24 ET on `day` (the settlement minute)."""
    try:
        import ib_fetch as F
        ib, _ = F.connect(client_id=44)
        try:
            d = F.hist_spec(ib, "SI", "COMEX", "202612", "1 D", "1 min")
        finally:
            ib.disconnect()
        x = d[d.index.strftime("%Y-%m-%d") == day].between_time("13:24", "13:24")["Close"]
        return (float(x.iloc[-1]), "IBKR 13:24 bar") if len(x) else (None, "no 13:24 bar")
    except Exception as e:
        return None, f"IBKR error {e}"

def judge(settle, prior_settles, prev_settle):
    ma = (prior_settles.tail(64).sum() + settle) / 65
    return ma, (settle / prev_settle - 1) * 100

def enter(S, day, settle, dry, note_when):
    k = int(np.busday_count(TRIGGER_DAY, day, holidays=HOLIDAYS))
    horizon = int(np.busday_count(day, TIME_STOP, holidays=HOLIDAYS))
    stop_si = round(S["trigger"]["settle"] * 0.90, 3)
    stop_pct = round((stop_si / settle - 1) * 100, 2)
    plan = {"tranches": 1, "date": datetime.now().strftime("%Y-%m-%d"), "built": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "source": f"{SRC} reclaim entry (si_reclaim_watch.py) - Blend {BLEND*100:.2f}% NAV",
            "legs": [{"id": "si01_slv_reclaim", "ticker": "SLV", "structure": "long_equity", "side": "Long",
                      "target_usd": round(NAV * BLEND), "feed": "Event Studies", "ladder_exempt": True, "horizon_d": horizon,
                      "exit_levels_pct": {"stop": stop_pct, "targets": [[4, 20], [8, 50], [12, 80], [18, 100]],
                                          "src": f"{SRC}: stop = SIZ26 {stop_si} (-10% from the {S['trigger']['settle']} trigger settle); 20/30/30/20 at +4/8/12/18%"},
                      "sym": f"SLV long - {SRC} silver 65d-MA reclaim (Blend {BLEND*100:.2f}% NAV)",
                      "note": (f"{SRC}: SIZ26 broke its 65d MA on a {S['trigger']['day_ret']:+.1f}% session {TRIGGER_DAY} (settle {S['trigger']['settle']}) and "
                               f"settled back above it on {day} (reclaim day {k}, settle {settle}). Reclaim-entry cohort: 5 of 8 up to day 63, median +3.4%, "
                               f"median worst close -2.2% over 21 sessions (worst -13.0%). Sized by the Kelly+Brier Blend at {BLEND*100:.2f}% NAV (Kelly 3.5% floor, "
                               f"Brier 3.07% vs the IBKR+validated 2009-2026 base of 54.0%). Exits: stop {stop_pct:+.1f}% from fill (SIZ26 {stop_si}), 20/30/30/20 at +4/8/12/18%, "
                               f"time stop {TIME_STOP} (trigger day 63). {note_when}")}]}
    pf = f"si01_plan_{plan['date']}.json"
    print(f"ENTER: reclaim day {k}, SIZ26 settle {settle} -> SLV ${NAV*BLEND:,.0f}, stop {stop_pct:+.2f}% (SIZ26 {stop_si}), horizon {horizon} sessions")
    if dry: return
    (DATA / pf).write_text(json.dumps(plan, indent=1), encoding="utf-8")
    r = subprocess.run([sys.executable, str(D / "deploy_kelly_tranche.py"), "--tranche", "1", "--plan", pf], capture_output=True, text=True, cwd=str(D))
    print(r.stdout[-1500:], r.stderr[-800:])
    pos = json.loads((DATA / "option_positions.json").read_text(encoding="utf-8"))
    got = next((p for p in pos if p.get("id") == "si01_slv_reclaim" and int(p.get("shares") or 0) > 0), None)
    if not got:                                   # no fill (price unavailable / lock timeout) - stay armed; the next run re-judges its own settle
        print("ENTRY NOT FILLED - staying armed"); S.setdefault("log", []).append(f"{datetime.now():%Y-%m-%d %H:%M} entry on {day} did not fill - still armed"); return
    S["status"] = "entered"; S["entry"] = {"day": day, "reclaim_day": k, "settle": settle, "plan": pf, "stop_si": stop_si, "when": note_when,
                                           "shares": got["shares"], "fill": got.get("entry_prem"), "exit_levels": got.get("exit_levels")}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--run", choices=["close", "morning"], required=True); ap.add_argument("--dry", action="store_true")
    ap.add_argument("--test-settle", type=float, help="TEST ONLY: use this settle instead of the IBKR proxy (with --state pointing at a scratch file)")
    ap.add_argument("--test-day", help="TEST ONLY: judge this date"); ap.add_argument("--state", help="TEST ONLY: state file path")
    a = ap.parse_args()
    global ST
    if a.state: ST = Path(a.state)
    now = datetime.now(); today = a.test_day or now.strftime("%Y-%m-%d")
    S = json.loads(ST.read_text(encoding="utf-8")) if ST.exists() else {"status": "pending_trigger", "log": []}
    def log(msg):
        print(msg); S["log"].append(f"{now:%Y-%m-%d %H:%M} [{a.run}] {msg}")
    if S["status"] in ("no_trigger", "defensive", "entered", "expired", "cancelled"):     # cancelled = Brad 2026-10-07
        print(f"si_reclaim_watch: {S['status']} - nothing to do"); return
    if pd.Timestamp(today).weekday() >= 5: print("weekend - nothing to do"); return
    Z = official_settles()
    if a.run == "close":
        day = today
        settle, src = (a.test_settle, "TEST value") if a.test_settle is not None else proxy_settle(day)
        if settle is None:
            log(f"{day}: no settle proxy ({src}) - will confirm at the 09:40 run"); S["pending_confirm"] = day
            if not a.dry: ST.write_text(json.dumps(S, indent=1))
            return
    else:
        day = S.get("pending_confirm")
        if not day: print("morning: nothing pending confirmation"); return
        if pd.Timestamp(day) not in Z.index:
            log(f"{day}: official settle not published yet - retry at the next run")
            if not a.dry: ST.write_text(json.dumps(S, indent=1))
            return
        settle, src = round(float(Z.loc[pd.Timestamp(day)]), 3), "official settle (IBKR SIZ26 daily bar)"
    prior = Z[Z.index < pd.Timestamp(day)]; prev = float(prior.iloc[-1])
    ma, dret = judge(settle, prior, prev)
    close_to = lambda lvl: abs(settle / lvl - 1) < BORDER
    log(f"{day}: SIZ26 settle {settle} ({src}) vs 65d MA {ma:.3f} | day {dret:+.2f}% | status {S['status']}")
    S.pop("pending_confirm", None)
    if S["status"] == "pending_trigger":
        if day != TRIGGER_DAY: log("trigger day passed without a confirmed trigger -> no_trigger (watch only)"); S["status"] = "no_trigger"
        elif a.run == "close" and (close_to(PRIOR_SETTLE * 0.96) or close_to(ma)):
            log("BORDERLINE trigger read - confirm against the official settle at the 09:40 run"); S["pending_confirm"] = day
        elif settle <= PRIOR_SETTLE * 0.96 and settle < ma:
            S["status"] = "armed"; S["trigger"] = {"day": day, "settle": settle, "day_ret": round(dret, 2), "ma": round(ma, 3)}
            log(f"TRIGGER CONFIRMED: {dret:+.2f}% and below the MA -> armed; reclaim window to {WINDOW_END} close")
        else:
            S["status"] = "no_trigger"; log(f"no trigger (needs settle <= {PRIOR_SETTLE*0.96:.3f} and < MA) - a watch, not a signal (brief p.4)")
    elif S["status"] == "armed":
        if day > WINDOW_END: S["status"] = "expired"; log("window expired without a reclaim - no entry (the desk holds no silver length to hedge)")
        elif dret <= -4.0: S["status"] = "defensive"; log(f"SECOND -4% SESSION ({dret:+.2f}%) inside the window -> defensive, no entry (brief tripwire)")
        elif a.run == "close" and close_to(ma): log("BORDERLINE reclaim read - confirm against the official settle at the 09:40 run"); S["pending_confirm"] = day
        elif settle > ma:
            enter(S, day, settle, a.dry, "Entered at the reclaim-day 13:45 check." if a.run == "close" else
                  f"Reclaim confirmed next morning against the official {day} settle - entered one session late (borderline proxy read).")
        else:
            log(f"no reclaim yet ({settle} <= MA {ma:.3f}); window to {WINDOW_END}")
    if not a.dry: ST.write_text(json.dumps(S, indent=1), encoding="utf-8")

if __name__ == "__main__":
    main()
