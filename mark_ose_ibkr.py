"""mark_ose_ibkr.py - mark OSE (Osaka) Nikkei 225 INDEX-OPTION positions off IBKR (Brad 2026-10-06: NKY-01 Dec10 72,000/80,000 call spread).

Yahoo carries no OSE options, so remark_options skips asset_class "index_option". This marks every open index_option position with
opt_exch "OSE.JPN" (not no_auto_mark): mark = sum of leg MIDS (both bid and ask live, > 0); a leg without a two-sided quote -> no new
mark this pass (same rule as remark_options / mark_fop_ibkr: never a stale last trade). IBKR market data on this account is DELAYED
for OSE (type 3, ~20 min) - the mark says so.

CURRENCY: the premium is in yen (¥1,000 per index point). The position carries mult = USD per point AT ENTRY (1000 / fx_entry) and
the mark is written in ENTRY-FX points:  mark = mark_jpy * fx_entry / fx_now.  Then (mark - entry) * mult * contracts is EXACTLY the
USD P&L, 1000 * contracts * (mark_jpy / fx_now - entry_jpy / fx_entry), yen move included, and the ladder / ratchet / time rung read
it unchanged. The raw yen mark and the live USDJPY are kept beside it (mark_jpy, fx).
IBKR client id 49.   python mark_ose_ibkr.py
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, math, sys
from datetime import datetime
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
D = Path(__file__).resolve().parent / "web" / "data"
POS, MK = D / "option_positions.json", D / "option_marks.json"
CLIENT_ID = 49
LEGS = {"call_spread": (("long_strike", "C", +1), ("short_strike", "C", -1)), "put_spread": (("long_strike", "P", +1), ("short_strike", "P", -1)),
        "long_call": (("strike", "C", +1),), "long_put": (("strike", "P", +1),)}


def ok(x): return x is not None and not (isinstance(x, float) and math.isnan(x)) and x > 0


def main():
    P = json.loads(POS.read_text(encoding="utf-8"))
    todo = [p for p in P if p.get("asset_class") == "index_option" and p.get("opt_exch") == "OSE.JPN" and not p.get("closed")
            and not p.get("no_auto_mark") and int(p.get("contracts") or 0) > 0]
    if not todo:
        print("mark_ose_ibkr: no open OSE index options"); return
    import ib_fetch as I
    from ib_async import Option, Index, Forex
    ib = I.connect(client_id=CLIENT_ID)[0]
    ib.reqMarketDataType(3)                                       # live if subscribed, else delayed (OSE is delayed on this account)
    marks = json.loads(MK.read_text(encoding="utf-8")) if MK.exists() else {}
    asof = datetime.now().strftime("%Y-%m-%d %H:%M"); today = asof[:10]
    try:
        fxc = ib.qualifyContracts(Forex("USDJPY")); tf = ib.reqMktData(fxc[0], "", False, False)
        idx = ib.qualifyContracts(Index("N225", "OSE.JPN", "JPY")); ti = ib.reqMktData(idx[0], "", False, False) if idx else None
        for p in todo:
            ym = p["expiry"].replace("-", "")[:6]; tk = []
            for key, rt, sg in LEGS[p["structure"]]:
                cs = [d.contract for d in ib.reqContractDetails(Option(p.get("und_symbol", "N225"), ym, float(p[key]), rt, "OSE.JPN", currency="JPY"))]
                cs = [c for c in cs if c.lastTradeDateOrContractMonth == p["expiry"].replace("-", "")] or cs
                if not cs: print(f"  {p['id']}: {p[key]}{rt} {ym} not found on IBKR"); tk = None; break
                tk.append((sg, ib.reqMktData(cs[0], "", False, False), p[key], rt))
            if not tk: continue
            ib.sleep(5)
            fx = (tf.bid + tf.ask) / 2 if ok(tf.bid) and ok(tf.ask) else (tf.last if ok(tf.last) else None)
            if not fx: print(f"  {p['id']}: no USDJPY quote - mark kept"); continue
            if not all(ok(t.bid) and ok(t.ask) for _, t, _, _ in tk):
                print(f"  {p['id']}: a leg has no two-sided quote - mark kept"); continue
            v_jpy = sum(sg * (t.bid + t.ask) / 2 for sg, t, _, _ in tk)
            fx0 = float(p["fx_entry"]); v = round(v_jpy * fx0 / fx, 2)
            spot = ti.last if ti is not None and ok(ti.last) else (ti.close if ti is not None and ok(ti.close) else None)
            if spot is None: spot = marks.get(p["id"], {}).get("spot")      # no N225 quote this pass (2026-10-07 night): keep the last spot, never write None (pm_margin needs it)
            detail = " / ".join(f"{int(k)}{rt} {t.bid:g}/{t.ask:g}" for _, t, k, rt in tk) + f" | mid ¥{v_jpy:,.0f} | USDJPY {fx:.3f} (delayed OSE quotes)"
            pid, prev = p["id"], marks.get(p["id"], {})
            entry = float(p["entry_prem"]); pk = p.get("premium_kind", "debit")
            if prev.get("sess_date") == today and prev.get("sess_hi") is not None:
                shi, slo, sopen = max(prev["sess_hi"], v), min(prev["sess_lo"], v), prev.get("sess_open", v)
            else:
                shi = slo = sopen = v
            rhi = shi if prev.get("run_hi") is None else max(prev["run_hi"], shi)
            rlo = slo if prev.get("run_lo") is None else min(prev["run_lo"], slo)
            units, mult = int(p["contracts"]), float(p["mult"])
            marks[pid] = {"entry": round(entry, 4), "entry_dt": prev.get("entry_dt", p.get("open_dt", today)), "mark": v, "asof": asof,
                          "spot": spot, "structure": p["structure"], "premium_kind": pk, "detail": detail,
                          "contracts": units, "mult": mult, "sess_hi": shi, "sess_lo": slo, "sess_open": sopen, "sess_date": today,
                          "run_hi": rhi, "run_lo": rlo, "guard_held": False, "src": "IBKR OSE mid (delayed)", "mark_jpy": round(v_jpy, 1), "fx": round(fx, 3)}
            pnl = round(((entry - v) if pk == "credit" else (v - entry)) * mult * units)
            print(f"{pid}: N225 {spot} · mid ¥{v_jpy:,.0f} · USDJPY {fx:.3f} -> mark {v} (entry-FX pts) vs entry {entry} -> P&L ${pnl:+,}")
    finally:
        ib.disconnect()
    MK.write_text(json.dumps(marks, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
