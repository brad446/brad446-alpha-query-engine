"""Portfolio -4% DAILY circuit breaker.

If today's DAILY P&L (current cumulative open P&L minus yesterday's-close cumulative, off live_curve.json)
falls to <= -$48,000 (-4% of the $1.2M account), liquidate EVERY open position at market EXCEPT today's
new deployment — the Kelly Radar legs (id starts "kd_") and the Nikkei EWJ put spread (nikkei_ewj_ps),
which stay active. Run AFTER live_protocol.py (fresh live_curve) and BEFORE aqi_trading.py; if it fires,
re-run live_protocol -> aqi_trading -> deploy.

  python circuit_breaker.py [--dry]
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import argparse, json, sys
from datetime import datetime
from pathlib import Path
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from order_log import append_order

D = Path(__file__).resolve().parent / "web" / "data"
POS, MK, LC, PLJ = D / "option_positions.json", D / "option_marks.json", D / "live_curve.json", Path(__file__).resolve().parent / "production_list.json"
BASE_ACCT = 1_200_000; DD_PCT = 0.04; THRESH = -round(BASE_ACCT * DD_PCT)     # -48,000
SPARE_PREFIX = ("kd_",); SPARE_IDS = {"nikkei_ewj_ps"}
TS = datetime.now().strftime("%Y-%m-%d %H:%M"); TODAY = TS[:10]


def spared(pid): return pid in SPARE_IDS or any(pid.startswith(x) for x in SPARE_PREFIX)


def spot(t):
    try: return round(float(yf.Ticker(t).fast_info["lastPrice"]), 4)
    except Exception:
        try: return round(float(yf.Ticker(t).history(period="1d")["Close"].iloc[-1]), 4)
        except Exception: return None


def daily_pnl():
    lc = json.loads(LC.read_text(encoding="utf-8")) if LC.exists() else []
    if not lc: return 0, 0, None
    cur = float(lc[-1].get("pnl") or 0)
    prior = [p for p in lc if str(p.get("t", ""))[:10] < TODAY]
    pc = float(prior[-1].get("pnl") or 0) if prior else cur
    return round(cur - pc), round(cur), (round(pc) if prior else None)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--dry", action="store_true"); a = ap.parse_args()
    dp, cur, pc = daily_pnl()
    print(f"Daily P&L today: ${dp:,}  (cum ${cur:,} vs prior-close ${pc:,})   threshold ${THRESH:,} (-{DD_PCT*100:.0f}% of ${BASE_ACCT:,})")
    if dp > THRESH:
        print(f"NOT TRIGGERED — daily P&L ${dp:,} is above ${THRESH:,}. No action."); return

    print(f"*** -4% CIRCUIT BREAKER TRIGGERED (${dp:,} <= ${THRESH:,}) — liquidate all open positions except today's new trades ***\n")
    pos = json.loads(POS.read_text(encoding="utf-8"))
    mk = json.loads(MK.read_text(encoding="utf-8"))
    pl = json.loads(PLJ.read_text(encoding="utf-8"))
    flat_n = 0; flat_pnl = 0
    for p in pos:
        pid = p["id"]
        if p.get("closed") or p.get("pending") or spared(pid): continue
        qty = int(p.get("shares") or p.get("contracts") or 0)
        if qty <= 0: continue
        entry = float(p.get("entry_prem") or 0); mult = float(p.get("mult", 1))
        is_spread = p.get("long_strike") is not None and p.get("short_strike") is not None
        m = mk.get(pid, {})
        if is_spread:
            fill = float(m.get("mark") or entry)                      # close the spread at its current mark
        else:
            fill = spot(p.get("ticker")) or float(m.get("mark") or entry)
        long_side = p.get("side", "Long") == "Long"
        rl = round(((fill - entry) if long_side else (entry - fill)) * mult * qty)
        flat_n += 1; flat_pnl += rl
        unit = "ct" if (is_spread or p.get("asset_class") == "future") else "sh"
        kind = ("spread" if is_spread else ("future" if p.get("asset_class") == "future" else ("equity" if p.get("structure") == "long_equity" else "index")))
        act = "sell" if long_side else "buy"
        print(f"  {'DRY ' if a.dry else ''}{pid:18} {act:4} {qty}{unit} @ {fill:g} (entry {entry:g}) = {rl:+,}")
        if not a.dry:
            if not p.get("orig_qty"): p["orig_qty"] = qty
            p["realized"] = round(float(p.get("realized", 0))) + rl
            p["shares"] = 0; p["contracts"] = 0; p["closed"] = True; p["status"] = "filled"
            p["exit_px"] = fill; p["exit_dt"] = TS
            p["note"] = p.get("note", "") + f" | -4% CIRCUIT BREAKER {TS}: account daily P&L ${dp:,} <= ${THRESH:,}; flattened @ {fill:g}. Realized ${rl:,}."
            m.update({"mark": fill, "asof": TS + " (breaker)", "closed": True, "contracts": 0}); mk[pid] = m
            append_order(ts=TS, id=pid, sym=p.get("sym", pid), action="cut", side=("Sell" if long_side else "Cover"),
                         qty=qty, unit=unit, px=fill, kind=kind,
                         detail=f"-4% CIRCUIT BREAKER — account daily P&L ${dp:,} <= -$48k; liquidated at market",
                         usd=round(fill * mult * qty), realized=rl, status="filled")
            pl["positions"][pid] = {"size": "closed", "since": pl["positions"].get(pid, {}).get("since", ""), "note": p["note"][:150]}

    print(f"\n{'DRY-RUN — ' if a.dry else ''}breaker: {flat_n} position(s) flattened, realized ${flat_pnl:,}. Spared: today's kd_* Kelly legs + nikkei_ewj_ps.")
    if not a.dry and flat_n:
        POS.write_text(json.dumps(pos, ensure_ascii=False, indent=1), encoding="utf-8")
        MK.write_text(json.dumps(mk, ensure_ascii=False, indent=1), encoding="utf-8")
        pl["updated"] = TS; PLJ.write_text(json.dumps(pl, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
