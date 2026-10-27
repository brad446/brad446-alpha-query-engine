"""
exit_guard.py - the exits the per-leg auto-ladder cannot see (Brad, 2026-09-18: "Cut and Profit levels in some stocks
have been achieved but we are not out"). Every miss was a `ladder_exempt` position: exempt meant "no per-leg ladder",
and nothing else was watching. Runs in the mark chain right AFTER ladder_exec.py.

 1. BUY-WRITE UNIT LADDER  (<x>_bw_stk + <x>_bw_cc).  The legs can't ladder separately (selling stock leaves a naked
    call), so the UNIT ladders off the STOCK's own 20-30-30-20 rungs (+4/8/12/16% take, -3/6/9/12% cut - the levels
    the Desk dial shows) against the stock's high/low water marks, and each tranche sells the shares AND buys back the
    matching calls. Whole lots only, cumulative rounding (20/50/80/100% of the lots -> a 1-lot unit exits at R2).
    Trailing stop as on the main ladder: R1 banked + back to entry, or Rn banked + back to R(n-1) -> flatten the unit.
    FILLS ARE AT THE CURRENT MARKS of both legs (never back-dated to a rung the tape has left - no manufactured P&L);
    the call is floored at intrinsic so a misprint can't gift a cheap buy-back.
 2. CUSTOM LEVELS for an exempt single:  p["exit_levels"] = {"stop": 373, "targets": [[402, 50], [416, 100]]}
    (targets = [level, cumulative % of original]). Resting-order fills: at the level, or at the session open on a gap.
 3. AUDIT - any open exempt position with NO exit mechanism at all is printed as UNGUARDED, every pass.
   python exit_guard.py [--dry]
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, re, argparse
import numpy as np
from math import floor
from datetime import datetime
from pathlib import Path
D = Path(r"C:/Users/bsul/Documents/weighted_ad"); sys.path.insert(0, str(D))
sys.stdout.reconfigure(encoding="ascii", errors="replace")
from ladder import rungs
from order_log import append_order
import fut_replay
ap = argparse.ArgumentParser(); ap.add_argument("--dry", action="store_true"); a = ap.parse_args()
TS = datetime.now().strftime("%Y-%m-%d %H:%M"); CUM = (.2, .5, .8, 1.0)
pp = D / "web/data/option_positions.json"; mp = D / "web/data/option_marks.json"
pos = json.loads(pp.read_text(encoding="utf-8")); mk = json.loads(mp.read_text(encoding="utf-8")); byid = {p["id"]: p for p in pos}
fired = []
def qkey(p): return "contracts" if p.get("contracts") is not None else "shares"
def qty(p): return int(p.get(qkey(p)) or 0)
def live(p): return p and not p.get("closed") and p.get("status") == "filled" and qty(p) > 0

def book(p, n, px, action, detail, kind, unit, mult=1):
    """reduce p by n at px; realized vs entry by side; blotter row; close at zero."""
    e = float(p["entry_prem"]); short = p.get("side") == "Short"
    rl = round(((e - px) if short else (px - e)) * n * mult); left = qty(p) - n
    line = f"{p['id']}: {action} {n}{unit} @ {px} = {rl:+,} -> {left} left | {detail}"; fired.append(line); print(("DRY " if a.dry else "") + line)
    if a.dry: return rl
    p.setdefault("orig_qty", qty(p)); p["realized"] = round(float(p.get("realized", 0))) + rl; p[qkey(p)] = left
    if p.get("asset_class") == "future":                 # futures spreads carry BOTH contracts and shares - keep them in step (2026-10-02)
        for _k in ("contracts", "shares"):
            if p.get(_k) is not None: p[_k] = left
    append_order(ts=TS, id=p["id"], sym=p["sym"], action=action, side=p.get("side", "Long"), qty=n, unit=unit, px=px, kind=kind,
                 detail=detail, usd=round(px * n * mult), realized=rl, status="filled")
    m = mk.setdefault(p["id"], {}); m["contracts"] = left
    if left <= 0:
        p["closed"] = True; m.update({"mark": px, "asof": f"{TS} EXIT"}); p["note"] = (p.get("note", "") or "") + f" | EXIT-GUARD fully exited {TS}."
    return rl

# ---------- 1. buy-write units ----------
for p in pos:
    mt = re.match(r"(.+)_bw_stk$", p["id"])
    if not mt or not live(p): continue
    cc = byid.get(mt.group(1) + "_bw_cc")
    if not live(cc): continue
    ms, mc = mk.get(p["id"], {}), mk.get(cc["id"], {})
    now, hi, lo = ms.get("mark"), ms.get("run_hi"), ms.get("run_lo"); cmark = mc.get("mark")
    if None in (now, hi, lo, cmark): continue
    lots0 = int(p.get("bw_lots") or cc.get("orig_qty") or qty(cc)); lots = qty(cc); per = int(round((p.get("orig_qty") or qty(p)) / lots0))
    e = float(p["entry_prem"]); g = rungs(p, e); K = float(cc.get("strike") or cc.get("short_strike") or 0)
    n_tp = sum(1 for x in g["tp"] if hi >= x); n_cl = sum(1 for x in g["cl"] if lo <= x)
    target = (floor(CUM[n_tp - 1] * lots0 + .5) if n_tp else 0) + (floor(CUM[n_cl - 1] * lots0 + .5) if n_cl else 0)
    why = f"stock rungs reached: take R{n_tp}" if n_tp else ""
    if n_cl: why += (" / " if why else "stock rungs reached: ") + f"cut L{n_cl}"
    if n_cl >= 2: target = lots0; why += " = L2 STOP-OUT, whole unit"   # L2 STOP-OUT (Brad 2026-09-22): a stock that reaches cut level 2 is an AUTOMATIC stop-out of the BALANCE - no L3/L4 tranches
    if n_tp:
        stop_lv = e if n_tp == 1 else g["tp"][n_tp - 2]
        if now <= stop_lv: target = lots0; why += f"; TRAILING STOP - back under {'entry' if n_tp == 1 else 'R' + str(n_tp - 1)} {stop_lv}"
    sell = min(lots0, target) - (lots0 - lots)
    if not a.dry: p["bw_lots"] = lots0; p["tp_fired"] = list(range(n_tp)); p["cl_fired"] = list(range(n_cl))     # the Desk dial shows fired rungs
    if sell <= 0: continue
    cpx = round(max(float(cmark), now - K if K else 0.0), 2)                     # call buy-back floored at intrinsic (misprint guard)
    det = f"BUY-WRITE UNIT ladder - {why}; {sell} of {lots0} lot(s) out at the CURRENT marks (stock {now}, call {cpx})"
    book(p, min(qty(p), sell * per), float(now), "trim" if sell < lots else "sell", det, "equity", "sh")
    book(cc, sell, cpx, "cover", det, "options", "ct", mult=float(mc.get("mult", cc.get("mult", 100)) or 100))

# ---------- 1b. FUTURES MARGIN LADDER (Brad 2026-09-22) ----------
# The reading = P&L per contract / margin per contract x 100 ("up $1k on $10k margin = 10, on the way to 100").
#   take-profit (cumulative % of the size when the ladder armed): 20 -> 25% | 30 / 40 / 50 -> 35 / 45 / 55% | 70 -> 80% | 90 -> 100%
#   stop:  -20 -> 50% out | -40 -> 100% out
# Margin = the desk override `margin_per`, else the OUTRIGHT margin for the root (risk_model.FUT_MARGIN) - calendars use the
# outright too (a CL calendar posts ~$1k, which would make the reading run ~6x faster). Replaces the desk ATR stop/targets on
# futures. Levels are replayed over the 1-min TAPE since the last check (fut_replay) so an overnight crossing fills at its own
# rung price; only when that tape is unavailable does the pass fall back to the current mark. Cumulative rounding floor(x+.5).
#   RATCHET STOP (Brad 2026-09-22, after RB banked +20 then slid to -18 with nothing protecting the balance): once a profit zone is
#   banked, the BALANCE carries a protective stop AT THE ZONE BELOW it - zone 2 (+30) -> stop +20, zone 3 -> +30, zone 4 -> +40,
#   zone 5 (+70) -> +50; zone 1 (+20) -> +10, halfway to entry. Falling to that reading flattens the rest. The fill is the
#   PRICE at the stop reading when the retrace happened since the last pass (a resting stop fills at its level, or worse on a gap);
#   if the reading was already under the stop at the previous pass, it is a catch-up and fills at the current mark - never back-dated.
_src = (D / "risk_model.py").read_text(encoding="utf-8")
FUT_MARGIN = eval(re.search(r"FUT_MARGIN = (\{.*?\})", _src, re.S).group(1))
FM_TP = [(20, 25), (30, 35), (40, 45), (50, 55), (70, 80), (90, 100)]
FM_SL = [(-20, 50), (-40, 100)]
FM_RATCHET = lambda j: (FM_TP[j - 1][0] if j else FM_TP[0][0] / 2)   # zone banked -> stop at the zone BELOW it (zone 1 -> +10, halfway to entry). Brad 2026-09-23.
FM_BE_ARM = FM_TP[0][0] / 2   # BREAKEVEN STOP arms at a +10 peak with zone 1 unbanked; a return to entry flattens the balance (Brad 2026-09-29)
def fut_root(p):
    c = (p.get("contract") or p.get("ticker") or "").split(".")[0].replace("=F", "")
    return re.sub(r"[FGHJKMNQUVXZ]\d{2}$", "", c)
def fut_margin(p):
    if p.get("fm_margin"): return p["fm_margin"]                                   # ladder-only override
    if p.get("contract2") or "calendar" in (p.get("sym") or "").lower(): return FUT_MARGIN.get(fut_root(p))   # calendars: OUTRIGHT margin (Brad), not the ~$1k spread margin_per
    return p.get("margin_per") or FUT_MARGIN.get(fut_root(p))
FM_READ = {}
for p in pos:
    if not live(p) or p.get("asset_class") != "future" or p.get("fm_off"): continue
    if p.get("pair_ladder"): continue                                           # futures PAIRS ladder as one unit (1c) - never leg by leg
    mg = fut_margin(p); mark = mk.get(p["id"], {}).get("mark")
    if not mg or mark is None: print(f"FUT-LADDER: {p['id']} no margin/mark - skipped"); continue
    e = float(p["entry_prem"]); mult = float(p.get("mult") or 1); short = p.get("side") == "Short"
    ppc = ((e - mark) if short else (mark - e)) * mult; M = ppc / mg * 100; FM_READ[p["id"]] = round(M, 1)
    fl = p.get("fm_ladder") or {"base_qty": qty(p), "armed": TS, "tp": [], "sl": []}
    base = int(fl["base_qty"]); sold = base - qty(p)
    # --- TAPE REPLAY between passes (Brad 2026-09-23): futures trade ~24h but passes run 08:00-16:00. Walk the 1-min tape since
    #     the last check so a zone or stop crossed overnight fires at ITS OWN price instead of being marked off a stale print.
    since = fl.get("last_ts") or fl.get("armed") or TS
    ratchet_of = FM_RATCHET
    try:
        _s = fut_replay.series(p, since)
    except Exception:
        _s = None
    if _s is not None and len(_s):
        evs = fut_replay.replay(_s, entry=e, short=short, mult=mult, margin=mg, base_qty=base, qty=qty(p),
                                tp_done=fl["tp"], sl_done=fl["sl"], TP=FM_TP, SL=FM_SL, ratchet_of=ratchet_of)
        for ev in evs:
            if not live(p): break
            if ev["kind"] == "take" and ev["qty"] <= 0:            # zone banked without a sale (1-lot rounding): arm the ratchet only
                if not a.dry: fl["tp"] = sorted(set(fl["tp"]) | {ev["zone"] - 1})
                print(f"FUT-LADDER: {p['id']} {ev['why']}"); continue
            lbl = {"take": "FUTURES MARGIN LADDER", "stop": "FUTURES MARGIN LADDER stop", "ratchet": "FUTURES RATCHET STOP"}[ev["kind"]]
            det = f"{lbl} (tape replay since {since}) - {ev['why']}; {ev['qty']} ct @ {ev['px']}"
            book(p, min(ev["qty"], qty(p)), ev["px"], ("cover" if short else ("sell" if ev["kind"] != "take" else "trim")), det, "future", "ct", float(mult))
            if not a.dry:
                if ev["kind"] == "take": fl["tp"] = sorted(set(fl["tp"]) | {ev["zone"] - 1})
                elif ev["kind"] == "stop": fl["sl"] = sorted(set(fl["sl"]) | {ev["zone"] - 1})
            if "shares" in p and p.get("shares") is not None: p["shares"] = qty(p)
        if evs: print(f"FUT-LADDER: {p['id']} tape replay fired {len(evs)} event(s) since {since}")
        sold = base - qty(p)
        if not live(p):
            if not a.dry: fl["last_ts"] = TS; fl["last"] = round(M, 1); fl["margin"] = mg; p["fm_ladder"] = fl
            print(f"FUT-LADDER: {p['id']} flat after the replay"); continue
    tp = [i for i, (lv, _) in enumerate(FM_TP) if M >= lv]; sl = [i for i, (lv, _) in enumerate(FM_SL) if M <= lv]
    cum = max([FM_TP[i][1] for i in tp] + [FM_SL[i][1] for i in sl] + [0])
    want = min(base, floor(base * cum / 100 + .5)); n = min(qty(p), want - sold)
    new_tp = [i for i in tp if i not in fl["tp"]]; new_sl = [i for i in sl if i not in fl["sl"]]
    banked = sorted(set(fl["tp"]) | set(tp))                                    # profit zones banked so far (this pass included)
    stop_R = None
    if banked and not sl:
        j = max(banked); stop_R = FM_RATCHET(j)                                     # back to the zone below (zone 1 -> +10)
    if n > 0:
        rung = (f"+{FM_TP[max(tp)][0]}" if (tp and not sl) else f"{FM_SL[max(sl)][0]}")
        det = (f"FUTURES MARGIN LADDER - reading {M:+.0f} (P&L ${ppc:,.0f}/ct on ${mg:,.0f} margin) crossed {rung}: to {cum}% of {base} out; "
               f"{n} ct @ the current mark {mark}")
        book(p, n, round(float(mark), 4), ("cover" if short else "sell") if sl and not tp else ("cover" if short else "trim"), det, "future", "ct", float(mult))
        if not a.dry and "shares" in p and p.get("shares") is not None: p["shares"] = qty(p)
    if stop_R is not None and live(p) and M <= stop_R:                          # RATCHET STOP - the balance goes
        px_at = lambda r: e + (-1 if short else 1) * r / 100 * mg / mult
        fresh = fl.get("last") is None or fl["last"] > stop_R                   # crossed since the previous pass -> resting-stop fill at the level
        so = mk.get(p["id"], {}).get("sess_open")
        fp = px_at(stop_R)
        if fresh and so is not None and ((so > fp) if short else (so < fp)): fp = float(so)      # gapped through: fill the open
        if not fresh: fp = float(mark)                                          # catch-up: the mark, never back-dated
        det = (f"FUTURES RATCHET STOP - zone {max(banked)+1} (+{FM_TP[max(banked)][0]}) banked, reading fell to {M:+.0f} <= +{stop_R:g} "
               f"(back to {'halfway to entry' if max(banked) == 0 else 'zone ' + str(max(banked)) + ' +' + str(FM_TP[max(banked)-1][0])}); balance {qty(p)} ct @ "
               + (f"the stop level {fp:.4f}" if fresh else f"the current mark {fp:.4f} (catch-up - the retrace pre-dates the rule)"))
        book(p, qty(p), round(fp, 4), "cover" if short else "sell", det, "future", "ct", float(mult))
    # BREAKEVEN STOP (Brad 2026-09-29, Gilt/Bund: "should be stopped out after traveling to nearly profit 1 then back to entry"):
    #   once the reading has PEAKED at >= +10 (halfway to zone 1, the same halfway the ratchet uses) with no zone banked, a return to
    #   entry (reading <= 0) flattens the balance. Peak = best of the stored peak, this pass, the replayed tape and the marks' favorable
    #   run extreme. Fill: resting stop AT ENTRY when the crossing is fresh (gap-open worse); a catch-up fills at the current mark.
    _cands = [fl.get("peak"), M]
    try:
        if _s is not None and len(_s):
            _cands.append(float(((e - _s.min()) if short else (_s.max() - e)) * mult / mg * 100))
    except Exception:
        pass
    _fav = mk.get(p["id"], {}).get("run_lo" if short else "run_hi")
    if _fav is not None: _cands.append(((e - float(_fav)) if short else (float(_fav) - e)) * mult / mg * 100)
    peak = max(c for c in _cands if c is not None)
    if live(p) and not banked and peak >= FM_BE_ARM and M <= 0:
        fresh = fl.get("last") is not None and fl["last"] > 0
        so = mk.get(p["id"], {}).get("sess_open"); fp = e
        if fresh and so is not None and ((so > fp) if short else (so < fp)): fp = float(so)
        if not fresh: fp = float(mark)
        det = (f"FUTURES BREAKEVEN STOP - peaked at {peak:+.1f} (>= +{FM_BE_ARM:g}, zone 1 +{FM_TP[0][0]} never banked) and came back to "
               f"{M:+.1f}; balance {qty(p)} ct @ " + (f"entry {fp:.4f}" if fresh else f"the current mark {fp:.4f} (catch-up - the retrace pre-dates this pass)"))
        book(p, qty(p), round(fp, 4), "cover" if short else "sell", det, "future", "ct", float(mult))
    if not a.dry:
        fl["peak"] = round(peak, 1)
        fl["tp"] = sorted(set(fl["tp"]) | set(new_tp)); fl["sl"] = sorted(set(fl["sl"]) | set(new_sl)); fl["last"] = round(M, 1); fl["margin"] = mg
        fl["stop_R"] = stop_R; fl["last_ts"] = TS; p["fm_ladder"] = fl
    print(f"FUT-LADDER: {p['id']} reading {M:+.1f} (${ppc:,.0f}/ct / ${mg:,.0f}) base {base} left {qty(p)}"
          + (f" -> sold {n}" if n > 0 else "") + (f" | ratchet stop +{stop_R:g}" if stop_R is not None else ""))

# ---------- 1c. FUTURES PAIR LADDER - BOTH LEGS OR NONE (Brad 2026-10-16: "never close the zb portion; either both or none") ----------
# The 1b ladder ran each leg of ES/ZB on its own reading and sold all 4 ZB (Oct 14-15) while the ES short ran on alone. Legs that carry
# the same `pair_ladder` now ladder as ONE position: the reading = pair P&L per unit / pair margin per unit x 100 (unit = the legs' base
# quantities over their gcd, e.g. 1 ES : 4 ZB), the same FM_TP / FM_SL zones, ratchet and breakeven stop as 1b, and every exit sells WHOLE
# UNITS - each leg its ratio share in the same pass, so the hedge ratio never breaks (a 1-unit pair exits whole at the first zone that rounds
# to 100%; zones that round to 0 units only arm the ratchet). Fills at each leg's CURRENT mark (no per-leg tape replay - a pair has no
# single price to replay); a leg without a mark skips the whole pair that pass. State lives on the lead (first) leg's `pair_fm`.
from math import gcd
_pairs = {}
for p in pos:
    if p.get("asset_class") == "future" and p.get("pair_ladder") and not p.get("fm_off") and p.get("status") == "filled" and not p.get("closed"):
        _pairs.setdefault(p["pair_ladder"], []).append(p)
for nm, legs in _pairs.items():
    legs = sorted(legs, key=lambda x: x["id"]); lead = legs[0]
    st = lead.get("pair_fm") or {"base": {l["id"]: qty(l) for l in legs}, "armed": TS, "tp": [], "sl": []}
    base = {l["id"]: int(st["base"].get(l["id"], qty(l))) for l in legs}
    if any(v <= 0 for v in base.values()):
        print(f"PAIR-LADDER: {nm} a leg has no base quantity - skipped"); continue
    g = 0
    for v in base.values(): g = gcd(g, v)
    ratio = {k: v // g for k, v in base.items()}; units_base = g
    units = min(qty(l) // ratio[l["id"]] for l in legs)
    if units <= 0: continue
    marks = {l["id"]: mk.get(l["id"], {}).get("mark") for l in legs}
    mgs = {l["id"]: fut_margin(l) for l in legs}
    if any(v is None for v in marks.values()) or any(not v for v in mgs.values()):
        print(f"PAIR-LADDER: {nm} missing mark/margin on a leg - skipped (no leg is touched alone)"); continue
    def _ppc(l):
        e = float(l["entry_prem"]); m = float(marks[l["id"]]); return ((e - m) if l.get("side") == "Short" else (m - e)) * float(l.get("mult") or 1)
    pnl_u = sum(_ppc(l) * ratio[l["id"]] for l in legs); mg_u = sum(float(mgs[l["id"]]) * ratio[l["id"]] for l in legs)
    M = pnl_u / mg_u * 100
    tp = [i for i, (lv, _) in enumerate(FM_TP) if M >= lv]; sl = [i for i, (lv, _) in enumerate(FM_SL) if M <= lv]
    cum = max([FM_TP[i][1] for i in tp] + [FM_SL[i][1] for i in sl] + [0])
    sold_u = units_base - units
    n_u = min(units, min(units_base, floor(units_base * cum / 100 + .5)) - sold_u)
    banked = sorted(set(st["tp"]) | set(tp))
    stop_R = FM_RATCHET(max(banked)) if (banked and not sl) else None
    peak = max([x for x in (st.get("peak"), M) if x is not None])
    why = None
    if n_u > 0:
        rung = (f"+{FM_TP[max(tp)][0]}" if (tp and not sl) else f"{FM_SL[max(sl)][0]}")
        why = (f"FUTURES PAIR LADDER {nm} - pair reading {M:+.0f} (${pnl_u:,.0f}/unit on ${mg_u:,.0f} margin) crossed {rung}: to {cum}% of "
               f"{units_base} unit(s) out; {n_u} unit(s), both legs @ the current marks")
    elif stop_R is not None and M <= stop_R:
        n_u = units; why = f"FUTURES PAIR RATCHET STOP {nm} - zone +{FM_TP[max(banked)][0]} banked, pair reading fell to {M:+.0f} <= +{stop_R:g}; whole pair @ the current marks"
    elif not banked and peak >= FM_BE_ARM and M <= 0:
        n_u = units; why = f"FUTURES PAIR BREAKEVEN STOP {nm} - pair peaked at {peak:+.1f} (>= +{FM_BE_ARM:g}, zone 1 never banked), back to {M:+.1f}; whole pair @ the current marks"
    if why:
        for l in legs:
            book(l, n_u * ratio[l["id"]], round(float(marks[l["id"]]), 4), ("cover" if l.get("side") == "Short" else ("trim" if n_u < units else "sell")),
                 why, "future", "ct", float(l.get("mult") or 1))
    if not a.dry:
        st.update({"base": base, "tp": sorted(set(st["tp"]) | set(tp)), "sl": sorted(set(st["sl"]) | set(sl)), "last": round(M, 1),
                   "peak": round(peak, 1), "stop_R": stop_R, "margin_unit": round(mg_u), "ratio": ratio, "last_ts": TS})
        lead["pair_fm"] = st
    print(f"PAIR-LADDER: {nm} reading {M:+.1f} (${pnl_u:,.0f}/unit / ${mg_u:,.0f}) units {units}/{units_base} ratio {ratio}"
          + (f" -> exited {n_u} unit(s)" if why else "") + (f" | ratchet stop +{stop_R:g}" if stop_R is not None else ""))

# ---------- 2. custom levels on exempt singles ----------
for p in pos:
    xl = p.get("exit_levels")
    if not xl or not live(p) or p.get("structure") not in ("long_equity", "short_index"): continue
    if p.get("asset_class") == "future" and not p.get("fm_off"): continue          # futures run on the MARGIN LADDER (1b) now
    m = mk.get(p["id"], {}); hi, lo, so = m.get("run_hi"), m.get("run_lo"), m.get("sess_open")
    arm = xl.get("armed")        # levels added AFTER entry test only prices seen SINCE they were set - never a pre-arming high/low (no false fills)
    if arm and m.get("mark") is not None:
        ad = arm["ts"][:10]; later = (m.get("sess_date") or "") > ad
        chi = m.get("sess_hi") if later and m.get("sess_hi") is not None else m["mark"]; clo = m.get("sess_lo") if later and m.get("sess_lo") is not None else m["mark"]
        arm["hi"] = max(arm["hi"], chi); arm["lo"] = min(arm["lo"], clo); hi, lo = arm["hi"], arm["lo"]
        so = so if later else None                                  # the gap-open fill applies only to a session that opened after arming
    if hi is None or lo is None: continue
    short = p.get("side") == "Short"; fut = p.get("asset_class") == "future"          # a SHORT stops ABOVE and takes profit BELOW
    kind, unit, mult = ("future" if fut else ("index" if short else "equity")), ("ct" if fut else "sh"), (float(p.get("mult") or 1) if fut else 1)
    orig = int(xl.get("base_qty") or p.get("orig_qty") or qty(p)); done = set(p.get("xl_fired", [])); st = xl.get("stop")   # base = size when the levels were ARMED (manual covers before arming don't count)
    if st is not None and ((hi >= st) if short else (lo <= st)):
        gap = so is not None and ((so > st) if short else (so < st)); fp = round(so, 4) if gap else st
        book(p, qty(p), fp, "cover" if short else "cut", f"STOP {st} (desk level) - balance out @ {fp}", kind, unit, mult); continue
    for i, (lv, cum) in enumerate(xl.get("targets", [])):
        if i in done or not live(p) or ((lo > lv) if short else (hi < lv)): continue
        n = min(qty(p), max(0, floor(orig * cum / 100 + .5) - (orig - qty(p))))     # half-lots round UP (as the buy-write unit ladder): a 1-lot exits at the 50% target
        if n > 0: book(p, n, lv, "cover" if short else ("trim" if n < qty(p) else "sell"), f"TARGET {lv} (desk level) - to {cum}% of original out", kind, unit, mult)
        done.add(i)
        if not a.dry: p["xl_fired"] = sorted(done)

# ---------- 2b. BRIEF EXITS on option spreads (Brad 2026-09-25, first: AQI-ES-2026-META-01) ----------
#   p["brief_exits"] = {"tp_mark": 4.20, "und_close_above": 800, "und_close_below": None, "time_stop": "2026-10-14", "src": "..."}
#   tp_mark      spread marks at/below it (credit) or at/above it (debit) -> close all at the current mark
#   und_close_*  a DAILY CLOSE of the underlying through the level -> close. Judged at the 16:00 pass on the last print, or -
#                if that pass was missed - at the next pass on the official close, filled at that pass's mark (never back-dated)
#   time_stop    close at the 16:00 pass on that date, or the first pass after it
#   stop_mark    spread marks at/above it (credit) or at/below it (debit) -> STOP, close all at the current mark (2026-10-01, ZC-01: 2x credit)
#   cond_time_stop {"date": D, "unless_mark_le": X} -> at the 16:00 pass on D (or the first pass after) close all UNLESS the mark is <= X
#                (credit) / >= X (debit)  (ZC-01: close before the Nov 10 WASDE unless the spread is 0.75 or less)
def _session_close(tk, day):
    try:
        import yfinance as yf
        import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
        h = yf.Ticker(tk).history(start=day, end=str(np.busday_offset(np.datetime64(day), 1, roll="forward")), auto_adjust=False)
        return float(h["Close"].iloc[-1]) if len(h) else None
    except Exception:
        return None
_now = datetime.now(); _today = _now.strftime("%Y-%m-%d"); _at_close = _now.strftime("%H:%M") >= "15:59"
_last_sess = _today if (_at_close and _now.weekday() < 5) else str(np.busday_offset(np.datetime64(_today), -1, roll="backward"))
for p in pos:
    be = p.get("brief_exits")
    if not be or not live(p) or not p.get("expiry"): continue
    m = mk.get(p["id"], {}); mark = m.get("mark")
    if mark is None: continue
    credit = p.get("premium_kind") == "credit"; why = None
    sm = be.get("stop_mark")
    if sm is not None and ((mark >= sm) if credit else (mark <= sm)):
        why = f"STOP - spread marks {mark:.2f} {'>=' if credit else '<='} {sm}"
    tp = be.get("tp_mark")
    if why is None and tp is not None and ((mark <= tp) if credit else (mark >= tp)):
        why = f"TAKE PROFIT - spread marks {mark:.2f} {'<=' if credit else '>='} {tp}"
    if why is None and (be.get("und_close_above") is not None or be.get("und_close_below") is not None) and be.get("checked", "") < _last_sess \
            and _last_sess >= str(p.get("open_dt", ""))[:10]:
        _fo = p.get("asset_class") == "future_option"                  # futures options: yfinance has no 'ZC' / 'RB' - the root's continuous =F (front month; can differ from fut_month by the calendar spread)
        c = m.get("spot") if _last_sess == _today else _session_close(p["ticker"] + "=F" if _fo else p["ticker"], _last_sess)
        if c is not None:
            if be.get("und_close_above") is not None and c > be["und_close_above"]: why = f"STOP - {p['ticker']} closed {c:.2f} > {be['und_close_above']} on {_last_sess}"
            if be.get("und_close_below") is not None and c < be["und_close_below"]: why = f"STOP - {p['ticker']} closed {c:.2f} < {be['und_close_below']} on {_last_sess}"
            if not a.dry: be["checked"] = _last_sess
    ts_ = be.get("time_stop")
    if why is None and ts_ and (_today > ts_ or (_today == ts_ and _at_close)):
        why = f"TIME STOP {ts_} close"
    cts = be.get("cond_time_stop")
    if why is None and cts and (_today > cts["date"] or (_today == cts["date"] and _at_close)):
        keep = (mark <= cts["unless_mark_le"]) if credit else (mark >= cts["unless_mark_le"])
        if not keep: why = f"EVENT TIME STOP {cts['date']} - spread {mark:.2f} not {'<=' if credit else '>='} {cts['unless_mark_le']}"
        elif not a.dry: be["cond_time_stop"] = None                    # condition met: hold through, rule retired
    if why:
        book(p, qty(p), round(float(mark), 4 if p.get("asset_class") == "future_option" else 2), "cover" if credit else "sell", f"{why} ({be.get('src', 'brief')}) - closed all at the mark", "spread", "spread", float(p.get("mult") or 100))

# ---------- 2c. OPTION RATCHET (Brad 2026-10-02, after ZB: peaked +50% at 06:45, faded to +3.7% at the close) ----------
#   Any option position (stock options or futures options, debit or credit, exempt or not): once its BEST gain reached +ARM% of the
#   premium (run_hi for debit, run_lo for credit), a fall back to +FLOOR% or less closes the balance at the current mark. Skipped while
#   the house ladder has banked a take (tp_fired) - its R1/entry-midpoint stop is tighter. Fills at the CURRENT mark, never back-dated.
OPT_RATCHET_ARM, OPT_RATCHET_FLOOR = 0.25, 0.05
for p in pos:
    if not live(p) or p.get("structure") in ("long_equity", "short_index") or p.get("asset_class") == "future" or not p.get("expiry"):
        continue
    if p.get("tp_fired") or "_bw_" in p["id"]:          # ladder R1 stage active / buy-write leg (the unit ladder manages both legs)
        continue
    if p.get("hold_to_expiry"):                         # Brad 2026-10-12 (ZC-01): rides to expiry - only its brief STOPS can close it
        continue
    m = mk.get(p["id"], {}); mark = m.get("mark"); e = float(p.get("entry_prem") or 0)
    credit = p.get("premium_kind") == "credit"; best = m.get("run_lo" if credit else "run_hi")
    if mark is None or best is None or e <= 0:
        continue
    g_now = ((e - mark) if credit else (mark - e)) / e; g_pk = ((e - best) if credit else (best - e)) / e
    if g_pk >= OPT_RATCHET_ARM and not a.dry:
        p["ratchet"] = {"armed": True, "peak_gain_pct": round(g_pk * 100, 1)}
    if g_pk >= OPT_RATCHET_ARM and g_now <= OPT_RATCHET_FLOOR:
        book(p, qty(p), round(float(mark), 4), "cover" if credit else "sell",
             f"OPTION RATCHET - best gain {g_pk*100:+.0f}% of premium (>= {OPT_RATCHET_ARM*100:.0f}%) faded to {g_now*100:+.1f}% (<= {OPT_RATCHET_FLOOR*100:.0f}%) - balance closed at the mark",
             "options", "ct", float(p.get("mult") or 100))

# ---------- 3. audit ----------
for p in pos:
    if not live(p) or not p.get("ladder_exempt"): continue
    guarded = ("_bw_" in p["id"]) or (p.get("asset_class") == "future" and not p.get("fm_off")) or p.get("exit_levels") or p.get("pair_ladder") or p.get("pair_lead") or p.get("expiry")
    if not guarded: print(f"UNGUARDED: {p['id']} is ladder_exempt with no unit ladder, no exit_levels and no expiry - only the time rung will ever close it")

if not a.dry and fired:
    pp.write_text(json.dumps(pos, ensure_ascii=False, indent=1), encoding="utf-8"); mp.write_text(json.dumps(mk, indent=1), encoding="utf-8")
elif not a.dry:
    pp.write_text(json.dumps(pos, ensure_ascii=False, indent=1), encoding="utf-8")            # rung state for the dials
print(f"{'DRY-RUN ' if a.dry else ''}exit_guard: {len(fired)} fill(s)")
