"""
time_rung.py — the DURATION exit: every position carries a horizon (sessions) and a time rung fires at it.
=======================================================================================================
Brad (2026-09-16): "each position is part of a duration idea as well (# of days) … we might have an exit
area based on that as well." The ledger agreed: on the book's own completed equity trades the median
cumulative P&L peaks around D5–D8 and rolls over by D10, and past D8 NOTHING improves whether the trade
was working or not. The forward studies only ever measured 5/10/21 sessions — past the window the trade
is an untested hold.

Horizon (sessions) per position — explicit `horizon_d` field wins ("manual"), else by type:
  option structures, and any leg whose partner is an option (buy-writes, stock + short put)
                                        → trading days to expiry  (src "expiry")  · theta IS the horizon: no time exit
  ratio / spread pairs (sym "A/B")       → 21   (src "pair")     · judged as a PAIR (combined P&L, pair_tp_fired)
  basket holds (sym "basket")            → 21   (src "basket")
  everything else (single-name ideas)    → 10   (src "single")

The rule, on the first mark pass at/after the horizon (days_on = sessions since open_dt, from the ledger):
  WORKING   = a take-profit rung has fired (tp_fired / pair_tp_fired) — for ladder-exempt names with no
              rungs, current (pair-combined) P&L > 0 stands in.
  working   → extend ONCE by ceil(h/2) sessions (`horizon_ext`); the trailing / exhaustion / profit-lock
              stops own it from there. Past the extension → exit the balance.
  not working → exit the balance at the current mark: "TIME RUNG — thesis window expired".
Time exits apply to equity legs only (long_equity / short_index); options run to their own expiry.

Runs in the mark chain AFTER ladder_exec.py (price rungs first) and BEFORE live_protocol.py.
  C:/Python314/python.exe time_rung.py [--dry]
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, re, math, argparse
from datetime import datetime
import numpy as np
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")
from order_log import append_order

ap = argparse.ArgumentParser(); ap.add_argument("--dry", action="store_true"); a = ap.parse_args()
D = r"C:/Users/bsul/Documents/weighted_ad/"; NAV = 500000
NOW = datetime.now(); TS = NOW.strftime("%Y-%m-%d %H:%M"); TODAY = NOW.strftime("%Y-%m-%d")
H_PAIR, H_BASKET, H_SINGLE = 21, 21, 10
EQUITY = ("long_equity", "short_index")

pos = json.load(open(D + "web/data/option_positions.json", encoding="utf-8"))
mk = json.load(open(D + "web/data/option_marks.json", encoding="utf-8"))
pl = json.load(open(D + "production_list.json", encoding="utf-8"))
try:
    H = json.load(open(D + "web/data/pnl_history.json", encoding="utf-8")).get("trades", {})
except Exception:
    H = {}

def qty_of(p): return int(p.get("contracts") or p.get("shares") or 0)
def set_qty(p, q):
    """write the remaining size to the key that actually HOLDS the size. Option specs carry both keys
    (contracts=N, shares=None); the old `"shares" if "shares" in p` wrote the remainder into `shares` and left
    `contracts` untouched, so qty_of() kept reading the full size and the position never closed (AMD 490/470, Sep 2026)."""
    key = "contracts" if p.get("contracts") is not None else ("shares" if p.get("shares") is not None else ("contracts" if "contracts" in p else "shares"))
    p[key] = q
def bdays(d0, d1):
    try: return int(np.busday_count(d0, d1)) + 1                     # inclusive of both ends
    except Exception: return 1
def days_on(p):
    """sessions since open: the ledger's exact session count for equity legs (backfilled from real closes,
    holidays excluded); a business-day count otherwise (options aren't backfilled — and never time-exit)."""
    rec = H.get(p["id"]); n = len([d for d in (rec or {}).get("days", {}) if d <= TODAY]) if rec else 0
    if n and p.get("structure") in EQUITY: return n
    return max(n, bdays(p.get("open_dt") or TODAY, TODAY))
def is_option(p): return p.get("structure") not in EQUITY
def mark_of(p):
    v = mk.get(p["id"], {}).get("mark")
    return float(v) if v not in (None, "") else None
def leg_pnl(p):
    """current P&L on the leg incl. booked realized (equity legs only)."""
    m = mark_of(p); e = float(p.get("entry_prem") or 0); q = qty_of(p); r = round(float(p.get("realized") or 0))
    if m is None or q <= 0: return r
    return r + round(((m - e) if p.get("side") == "Long" else (e - m)) * q * float(p.get("mult") or 1))

# ── group legs: ratio pairs (sym "A/B"), buy-writes (*_bw_*), stock + short-put combos (<tk>_short_*/<tk>_long_stk) ──
open_pos = [p for p in pos if not p.get("closed") and not p.get("pending") and p.get("status", "filled") == "filled"]
def group_key(p):
    sym = p.get("sym", "") or ""; pid = p["id"]
    m = re.search(r"\b([A-Z]{2,5}/[A-Z]{2,5})\b", sym)
    if m: return "pair:" + m.group(1)
    if "_bw_" in pid: return "bw:" + pid.split("_bw_")[0]
    m2 = re.match(r"^([a-z]+)_(short|long)_(stk|put|call)$", pid)
    if m2: return "combo:" + m2.group(1)
    return "solo:" + pid
groups = {}
for p in open_pos:
    groups.setdefault(group_key(p), []).append(p)

# ── assign horizons (idempotent; explicit horizon_d wins) ────────────────────────────────────────
def expiry_days(p):
    try: return max(1, bdays(p.get("open_dt") or TODAY, p.get("expiry")))
    except Exception: return None
for key, legs in groups.items():
    opt_exp = [expiry_days(l) for l in legs if is_option(l) and l.get("expiry")]
    for p in legs:
        if p.get("horizon_src") == "manual" or (p.get("horizon_d") and not p.get("horizon_src")):
            p["horizon_src"] = "manual"; continue
        if opt_exp:
            p["horizon_d"] = max(opt_exp); p["horizon_src"] = "expiry"
        elif key.startswith("pair:"):
            p["horizon_d"] = H_PAIR; p["horizon_src"] = "pair"
        elif "basket" in (p.get("sym", "") or "").lower():
            p["horizon_d"] = H_BASKET; p["horizon_src"] = "basket"
        else:
            p["horizon_d"] = H_SINGLE; p["horizon_src"] = "single"
        p.setdefault("horizon_ext", 0)
    for p in legs:
        p["days_on"] = days_on(p)

# ── the time rung ────────────────────────────────────────────────────────────────────────────────
fired = []; flagged = []
for key, legs in groups.items():
    eq = [l for l in legs if not is_option(l)]
    if not eq: continue
    lead = eq[0]
    if lead.get("horizon_src") == "expiry": continue               # theta owns it
    h = int(lead.get("horizon_d") or 0) + int(lead.get("horizon_ext") or 0)
    don = max(l["days_on"] for l in eq)
    if h <= 0 or don < h:
        if h and don >= h - 2: flagged.append(f"{key}: D{don}/{h} — {h - don} session(s) to the time rung")
        continue
    has_rung = any(l.get("tp_fired") or l.get("pair_tp_fired") for l in legs)
    runs_ladder = any(not l.get("ladder_exempt") and not l.get("pair_ladder") and not l.get("pair_lead") for l in eq)
    combined = sum(leg_pnl(l) for l in eq)
    working = has_rung or ((not runs_ladder) and combined > 0)
    _erns = None
    if working and not int(lead.get("horizon_ext") or 0):            # Brad 2026-10-12 (ITW): NEVER extend a position into its own earnings
        try:
            _ev = json.loads((__import__("pathlib").Path(__file__).parent / "ledger" / "events.json").read_text(encoding="utf-8"))
            _ed = (_ev.get("earnings") or _ev).get(str(lead.get("ticker", "")).upper()) if isinstance(_ev, dict) else None
            _end = str(np.busday_offset(np.datetime64(TS[:10]), math.ceil(int(lead["horizon_d"]) / 2), roll="forward"))
            if _ed and TS[:10] < str(_ed)[:10] <= _end: _erns = str(_ed)[:10]
        except Exception:
            pass
        if _erns:
            line = f"{key}: D{don} >= horizon {h}, working, but {lead.get('ticker')} reports {_erns} inside the extension - NO extension, exit at the horizon"
            fired.append(line); print(("DRY " if a.dry else "") + line)
    if working and not int(lead.get("horizon_ext") or 0) and not _erns:
        ext = math.ceil(int(lead["horizon_d"]) / 2)
        line = f"{key}: D{don} ≥ horizon {h} but WORKING ({'rung banked' if has_rung else f'P&L {combined:+,}'}) → extended +{ext} sessions (to D{h + ext}); trailing/exhaustion stops own it"
        fired.append(line); print(("DRY " if a.dry else "") + line)
        if not a.dry:
            for l in legs:
                l["horizon_ext"] = ext; l["note"] = (l.get("note", "") or "") + f" | TIME RUNG {TS}: D{don} reached horizon {h}, working → extended +{ext}."
        continue
    # exit the balance of every equity leg in the group at the current mark
    why = ("extended horizon expired" if int(lead.get("horizon_ext") or 0) else "no take-profit banked" if runs_ladder else f"P&L {combined:+,} at horizon")
    for l in eq:
        q = qty_of(l); m = mark_of(l)
        if q <= 0 or m is None: continue
        e = float(l.get("entry_prem") or 0); mult = float(l.get("mult") or 1)
        rl = round(((m - e) if l.get("side") == "Long" else (e - m)) * q * mult)
        kind = "equity" if l["structure"] == "long_equity" else "index"
        line = f"{l['id']}: TIME RUNG — D{don} ≥ horizon {h} ({why}); {'sold' if l.get('side') == 'Long' else 'covered'} {q} sh @ {m} = {rl:+,} → flat"
        fired.append(line); print(("DRY " if a.dry else "") + line)
        if a.dry: continue
        l["realized"] = round(float(l.get("realized", 0))) + rl
        append_order(ts=TS, id=l["id"], sym=l["sym"], action="cut", side=l.get("side", "Long"), qty=q, unit="sh", px=m, kind=kind,
                     detail=f"AUTO TIME RUNG @ {m} — D{don} reached the {h}-session horizon ({l.get('horizon_src')} · {why}); thesis window expired, balance flattened",
                     usd=round(m * mult * q), realized=rl, status="filled")
        set_qty(l, 0); mk.setdefault(l["id"], {})["contracts"] = 0
        l["closed"] = True; l["note"] = (l.get("note", "") or "") + f" | TIME RUNG exit {TS}: D{don}/{h}, {why}."
        pl["positions"][l["id"]] = {"size": "closed", "since": pl["positions"].get(l["id"], {}).get("since", ""), "note": l["note"][:150]}

if not a.dry:
    json.dump(pos, open(D + "web/data/option_positions.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if any("TIME RUNG —" in f for f in fired):
        json.dump(mk, open(D + "web/data/option_marks.json", "w", encoding="utf-8"), indent=1)
        pl["updated"] = TS; json.dump(pl, open(D + "production_list.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for f in flagged: print("  ⏱ " + f)
print(f"\n{'DRY-RUN — ' if a.dry else ''}time rung: {len(fired)} action(s) · {len(open_pos)} open positions carry horizons")
