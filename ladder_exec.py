# AQI Trading — AUTO-LADDER executor. Fires the 20-30-30-20 exit ladder off SESSION HIGH/LOW
# prints across the whole book. Run AFTER remark_options.py (which stamps sess_hi/sess_lo/sess_open
# per position). Reduces the position, books realized at the rung level (or the session open on a gap),
# logs a `trim` order, and tracks fired rungs so nothing re-fires. Fully-exited → closed (Completed tab).
#   C:/Python314/python.exe ladder_exec.py [--dry]
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, argparse
from datetime import datetime
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")
from ladder import rungs, spread_rungs, plan_fires, profit_lock, breakeven_stop, ARM_PROFIT, STOP_PNL, PUSH, r1_actions
from optprice import spread_value_at
from order_log import append_order

ap = argparse.ArgumentParser(); ap.add_argument("--dry", action="store_true"); a = ap.parse_args()
D = r"C:/Users/bsul/Documents/weighted_ad/"; NAV = 500000
TS = datetime.now().strftime("%Y-%m-%d %H:%M")
pos = json.load(open(D + "web/data/option_positions.json", encoding="utf-8"))
mk  = json.load(open(D + "web/data/option_marks.json", encoding="utf-8"))
pl  = json.load(open(D + "production_list.json", encoding="utf-8"))

CUT_BAL = 1   # cut rung index at which the BALANCE is stopped out (1 = L2)  # L2 STOP-OUT (Brad 2026-09-22): a stock that reaches cut level 2 is an AUTOMATIC stop-out of the BALANCE - no L3/L4 tranches
def lot(frac, orig):
    """tranche size for a rung. ROUNDS UP TO AT LEAST 1 (Brad 2026-10-05): 20% of a 1-contract MU call spread rounded to 0, so its L1 cut
    (-25%) was silently skipped and the position could only exit at L2 (-50%). On a small lot a rung now takes at least one unit."""
    return max(1, round(frac / 100 * orig)) if orig > 0 else 0

def qty_of(p): return int(p.get("contracts") or p.get("shares") or 0)
def set_qty(p, q):
    """write the remaining size to the key that actually HOLDS the size. Option specs carry both keys
    (contracts=N, shares=None); the old `"shares" if "shares" in p` wrote the remainder into `shares` and left
    `contracts` untouched, so qty_of() kept reading the full size and the position never closed (AMD 490/470, Sep 2026)."""
    key = "contracts" if p.get("contracts") is not None else ("shares" if p.get("shares") is not None else ("contracts" if "contracts" in p else "shares"))
    p[key] = q

fired = []
for p in pos:
    if p.get("closed") or p.get("pending") or p.get("ladder_exempt") or p.get("pair_ladder") or p.get("pair_lead"): continue   # pair legs ride the ratio ladder in tripwires.py, not the per-leg 20-30-30-20
    pid = p["id"]; m = mk.get(pid, {}); q = qty_of(p)
    if q <= 0 or m.get("sess_hi") is None or m.get("sess_lo") is None: continue
    orig = int(p.get("orig_qty") or q)

    if p.get("equity_ladder"):     # SPREAD laddered off the UNDERLYING stock (reliable print); tranche executes on the option
        uentry = p.get("underlying_entry", m.get("u_entry"))
        u_now = m.get("u_spot"); u_shi = m.get("u_sess_hi"); u_slo = m.get("u_sess_lo"); u_sopen = m.get("u_sess_open")
        u_rhi = m.get("u_run_hi", u_shi); u_rlo = m.get("u_run_lo", u_slo)
        if uentry is None or u_now is None or u_rhi is None or u_rlo is None: continue
        g = spread_rungs(p, uentry); fav, adv = g["fav"], g["adv"]; tp, cl = g["tp"], g["cl"]
        fpeak = u_rhi if fav == "hi" else u_rlo                     # best FAVORABLE underlying extreme since conversion
        apeak = u_rhi if adv == "hi" else u_rlo                     # worst ADVERSE underlying extreme
        struct = p["structure"]; pk = p.get("premium_kind", "debit"); mult = float(m.get("mult", p.get("mult", 100)))
        opt_mark = m.get("mark"); opt_entry = float(m.get("entry", p.get("entry_prem", 0)))
        klong = p.get("long_strike"); kshort = p.get("short_strike"); ivl = m.get("iv_long"); ivs = m.get("iv_short")
        try: Tyr = max((datetime.strptime(m.get("expiry") or p.get("expiry"), "%Y-%m-%d") - datetime.now()).days, 0) / 365.0
        except Exception: Tyr = 0.08
        def model_px(stock):       # Black-Scholes spread value AT a given underlying price — best-practice fill estimate
            v = spread_value_at(struct, stock, klong, kshort, ivl, ivs, Tyr)
            return v if v is not None else opt_mark
        def realized_at(px, tr):   # $ on the option at price px — debit profits as value rises, credit as cost-to-close falls
            return round(((px - opt_entry) if pk == "debit" else (opt_entry - px)) * mult * tr)
        def beyond(x, lv, d): return x is not None and (x >= lv if d == "hi" else x <= lv)
        tp_fired = set(p.get("tp_fired", [])); cl_fired = set(p.get("cl_fired", [])); stop_kind = None
        events = []                                                 # (tag, rung_index, stock_level)
        j = len(tp_fired)                                           # TAKE-PROFIT — HIGH-PRINT: a rung the peak cleared fires, priced AT the rung
        while j < 4 and beyond(fpeak, tp[j], fav): events.append(("take", j, tp[j])); j += 1
        if 0 < j < 3:                                              # FRONTIER TRAIL: attempted rung j (>=PUSH toward it) then fell back below the prior rung -> fill at l1
            l1u = p.get("l1_price") or (u_sopen if beyond(u_sopen, tp[0], fav) else tp[0])
            _prev = tp[j - 1]; _push = _prev + PUSH * (tp[j] - _prev)
            if beyond(fpeak, _push, fav) and not beyond(u_now, _prev, fav):
                events.append(("take", j, l1u))                    # runner (j>=3) never trails — rides the graduated stop
        if not tp_fired and not events:                            # CUT-LOSS — only while NO profit banked (breakeven owns the downside after)
            k = len(cl_fired)
            while k < 4 and beyond(apeak, cl[k], adv): events.append(("cut", k, cl[k])); k += 1
        for tag, i, stock_lv in events:
            tr = lot(g["fracs"][i], orig)
            if tag == "cut" and i >= CUT_BAL: tr = q; cl_fired.update(range(4))   # L2 STOP-OUT (Brad 2026-09-22): a stock that reaches cut level 2 is an AUTOMATIC stop-out of the BALANCE - no L3/L4 tranches
            tr = min(tr, q)
            if tr <= 0: continue
            fill = model_px(stock_lv); rl = realized_at(fill, tr)
            (tp_fired if tag == "take" else cl_fired).add(i)
            newq = max(0, q - tr); q = newq; rung = f"{'R' if tag == 'take' else 'L'}{i+1}"
            trig = "high" if (fav == "hi") == (tag == "take") else "low"
            line = f"{pid}: {'take-profit' if tag=='take' else 'cut-loss'} {g['fracs'][i]}% {rung} {tr}ct — stock {stock_lv} → BS {fill} = {rl:+} → {newq} left"
            fired.append(line); print(("DRY " if a.dry else "") + line)
            det = (f"AUTO {'take-profit' if tag=='take' else 'cut-loss'} {g['fracs'][i]}% · {rung} — {p['ticker']} underlying {stock_lv} "
                   f"(stock {trig} print); spread priced by Black-Scholes at that level = {fill}")
            if not a.dry:
                p["realized"] = round(float(p.get("realized", 0))) + rl
                if tag == "take" and i == 0: p["l1_price"] = stock_lv    # R1's underlying fill = the level-1 exit price for later trails
                append_order(ts=TS, id=pid, sym=p["sym"], action=("trim" if tag == "take" else "cut"), side=p.get("side", "Long"),
                             qty=tr, unit="ct", px=fill, kind="options", detail=det, usd=round(fill * mult * tr), realized=rl, status="filled")
        if q > 0:                  # breakeven / R2 trailing stop on the balance — priced by BS at the stop's stock level
            be_trig, be_stockfp = breakeven_stop(g, uentry, u_now, u_shi, u_slo, u_sopen, tp_fired)
            if be_trig:
                fill = model_px(be_stockfp); rl = realized_at(fill, q); stop_kind = "breakeven"; _n = len(tp_fired)
                _lbl = (f"R{_n-1} TRAILING STOP" if _n >= 2 else "BREAKEVEN+ STOP")
                line = f"{pid}: {_lbl} — underlying back to {be_stockfp} → BS {fill} · close {q}ct = {rl:+}"
                fired.append(line); print(("DRY " if a.dry else "") + line)
                if not a.dry:
                    p["realized"] = round(float(p.get("realized", 0))) + rl
                    _det = (f"AUTO {_lbl.lower()} — {p['ticker']} underlying back to {be_stockfp} "
                            f"({_n} profit(s) banked, stop at {'R'+str(_n-1) if _n>=2 else 'breakeven'}); spread priced by Black-Scholes = {fill}")
                    append_order(ts=TS, id=pid, sym=p["sym"], action="cut", side=p.get("side", "Long"), qty=q, unit="ct", px=fill,
                                 kind="options", detail=_det, usd=round(fill * mult * q), realized=rl, status="filled")
                q = 0
        if a.dry or (sorted(tp_fired) == sorted(p.get("tp_fired", [])) and sorted(cl_fired) == sorted(p.get("cl_fired", [])) and not stop_kind):
            continue
        p["orig_qty"] = orig; p["tp_fired"] = sorted(tp_fired); p["cl_fired"] = sorted(cl_fired)
        set_qty(p, q); m["contracts"] = q
        if q <= 0:
            p["closed"] = True; p["note"] = p.get("note", "") + f" | AUTO-LADDER (underlying) fully exited {TS}."
            pl["positions"][pid] = {"size": "closed", "since": pl["positions"].get(pid, {}).get("since", ""), "note": p["note"][:150]}
        else:
            pl["positions"][pid] = {"size": f"{round(q*opt_mark*mult/NAV*100,1)}%",
                                    "since": pl["positions"].get(pid, {}).get("since", ""), "note": pl["positions"].get(pid, {}).get("note", "")}
        continue
    entry = float(m.get("entry", p.get("entry_prem", 0)))
    g = rungs(p, entry); struct = p["structure"]
    is_val = g["basis"] == "value"
    mult = float(m.get("mult", p.get("mult", 100 if is_val else 1)))
    shi, slo, sopen = m["sess_hi"], m["sess_lo"], m.get("sess_open")
    now = m.get("mark")
    rhi = m.get("run_hi", shi); rlo = m.get("run_lo", slo)          # cross-session high/low water marks
    fpeak = rhi if g["fav"] == "hi" else rlo                        # best FAVORABLE extreme reached since open
    apeak = rhi if g["adv"] == "hi" else rlo                        # worst ADVERSE extreme reached since open
    tp_fired = set(p.get("tp_fired", [])); cl_fired = set(p.get("cl_fired", []))
    total = len(tp_fired) + len(cl_fired)

    def realized(fill, tr):
        if struct == "long_equity": return round((fill - entry) * tr)
        if struct == "short_index": return round((entry - fill) * tr)
        return round(((fill - entry) if g["fav"] == "hi" else (entry - fill)) * mult * tr)
    def pnl_at(px, units):   # position P&L if the mark were px, on `units`
        return realized(px, units)

    fav, adv = g["fav"], g["adv"]
    unit = "sh" if not is_val else "ct"; kind = "equity" if struct == "long_equity" else ("index" if struct == "short_index" else "options")
    # profit-lock ratchet: PEAK live P&L off the favorable water mark (captures intraday spikes); run_hi/run_lo persist
    peak_px = rhi if fav == "hi" else rlo
    peak_pnl = pnl_at(peak_px, q) if peak_px is not None else (pnl_at(now, q) if now is not None else 0)

    evs = plan_fires(g, fpeak, apeak, now, sopen, tp_fired, cl_fired, l1=p.get("l1_price"), r1_rule=True)   # (tag, i, fill_px, mode)
    for tag, i, _fp, _mode in evs:                                       # advance the fired-rung state
        (tp_fired if tag == "take" else cl_fired).add(i)

    for tag, i, fp, mode in evs:
        tr = lot(g["fracs"][i], orig)
        if tr <= 0: continue
        tr = min(tr, q)
        if tag == "cut" and i >= CUT_BAL: tr = q; cl_fired.update(range(4))   # L2 STOP-OUT (Brad 2026-09-22): a stock that reaches cut level 2 is an AUTOMATIC stop-out of the BALANCE - no L3/L4 tranches
        if len(tp_fired) + len(cl_fired) >= 4 and (tag, i) == (evs[-1][0], evs[-1][1]): tr = q   # the 4th tranche takes the BALANCE - 20/30/30/20 of an odd lot left a 1-share orphan on the Desk (NFLX 570 of 571, Sep 2026)
        rl = realized(fp, tr); newq = max(0, q - tr); q = newq
        rung = f"{'R' if tag == 'take' else 'L'}{i+1}"
        line = f"{pid}: {'take-profit' if tag=='take' else 'cut-loss'} {g['fracs'][i]}% {rung} {tr}{unit} @ {fp} = {rl:+} → {newq} left" + (" [TRAIL]" if mode == "trail" else "")
        fired.append(line); print(("DRY " if a.dry else "") + line)
        if mode == "trail":
            det = f"AUTO take-profit {g['fracs'][i]}% · {rung} @ {fp} (TRAIL · ran toward {rung}, sold at the level-1 exit price {fp})"
        elif mode == "open":
            det = f"AUTO take-profit {g['fracs'][i]}% · {rung} @ {fp} (gap open — filled the opening print)"
        elif tag == "take":
            det = f"AUTO take-profit {g['fracs'][i]}% · {rung} @ {fp} (static rung · session {'high' if fav=='hi' else 'low'} print)"
        else:
            det = (f"AUTO L2 STOP-OUT · {rung} @ {fp} - balance {tr}{unit} closed (session {'low' if adv=='lo' else 'high'} print; L2 = stop out the balance)" if i >= CUT_BAL
                   else f"AUTO cut-loss {g['fracs'][i]}% · {rung} @ {fp} (session {'low' if adv=='lo' else 'high'} print)")
        if not a.dry:
            p["realized"] = round(float(p.get("realized", 0))) + rl
            if tag == "take" and i == 0: p["l1_price"] = fp        # remember R1's fill = the level-1 exit price for later trails
            append_order(ts=TS, id=pid, sym=p["sym"], action="trim", side=p.get("side", "Long"), qty=tr, unit=unit, px=fp,
                         kind=kind, detail=det, usd=round(fp * (mult if is_val else 1) * tr), realized=rl, status="filled")

    # THE R1 STAGE (Brad 2026-09-23) - exactly one take banked: 50% at R1 after a failed 50% push, the rest at the R1/entry midpoint
    stop_kind = None
    if q > 0 and len(tp_fired) == 1 and not any(t == "take" and i >= 1 for t, i, *_ in evs):
        for tag, what, fp, why in r1_actions(g, entry, fpeak, now, sopen, bool(p.get("r1_split")), shi, slo):
            tr = q if what == "balance" else min(q, int(round(0.5 * orig)))
            if tr <= 0: continue
            rl = realized(fp, tr); q -= tr; stop_kind = "r1-rule"
            line = f"{pid}: R1 RULE - {why} · {tr}{unit} @ {fp} = {rl:+} → {q} left"
            fired.append(line); print(("DRY " if a.dry else "") + line)
            if not a.dry:
                p["realized"] = round(float(p.get("realized", 0))) + rl
                if what == "half": p["r1_split"] = True
                append_order(ts=TS, id=pid, sym=p["sym"], action=("trim" if what == "half" else "cut"), side=p.get("side", "Long"), qty=tr, unit=unit, px=fp,
                             kind=kind, detail=f"AUTO R1 rule - {why}", usd=round(fp * (mult if is_val else 1) * tr), realized=rl, status="filled")
            if q <= 0: break
    # breakeven / ratchet stop - two or more takes banked: the balance stops at R(n-1). (With one take banked the R1 stage above rules.)
    if q > 0 and len(tp_fired) != 1:
        be_trig, be_fp = breakeven_stop(g, entry, now, shi, slo, sopen, tp_fired)
        if be_trig:
            rl = realized(be_fp, q); stop_kind = "breakeven"
            _n = len(tp_fired)
            _lbl = (f"R{_n-1} TRAILING STOP" if _n >= 2 else "BREAKEVEN+ STOP")
            line = f"{pid}: {_lbl} — {str(_n)+' profits banked, stop at R'+str(_n-1) if _n>=2 else 'R1 banked, back to entry'} {be_fp} · close {q}{unit} = {rl:+}"
            fired.append(line); print(("DRY " if a.dry else "") + line)
            if not a.dry:
                p["realized"] = round(float(p.get("realized", 0))) + rl
                _det = (f"AUTO {_lbl.lower()} @ {be_fp} — {_n} take-profits banked, balance stopped at the R{_n-1} (profit) level; flattened"
                        if _n >= 2 else f"AUTO breakeven stop @ {be_fp} — first profit banked, drifted back to entry {entry}; balance flattened")
                append_order(ts=TS, id=pid, sym=p["sym"], action="cut", side=p.get("side", "Long"), qty=q, unit=unit, px=be_fp,
                             kind=kind, detail=_det, usd=round(be_fp * (mult if is_val else 1) * q), realized=rl, status="filled")
            q = 0

    # profit-lock hard stop — a RESTING stop at STOP_PNL: it fills AT the stop level (crossed intraday),
    # not at wherever the mark sits when the hourly check runs. Closes the WHOLE remaining position.
    cur_pnl = pnl_at(now, q) if now is not None else None
    if q > 0 and profit_lock(peak_pnl, cur_pnl):
        per = (mult if is_val else 1) * q                    # $ per 1.00 of price move on the whole lot
        _dp = 4 if p.get("asset_class") == "future_option" else 2  # futures options (RB $/gal) - never round a fill to cents
        stop_px = round(entry + STOP_PNL / per * (1 if fav == "hi" else -1), _dp)   # mark that yields exactly STOP_PNL
        if fav == "hi":                                       # long: a gap OPEN below the stop fills worse (at the open)
            fp = round(min(stop_px, sopen), _dp) if (sopen is not None and sopen < stop_px) else stop_px
        else:                                                 # short: a gap OPEN above the stop fills worse
            fp = round(max(stop_px, sopen), _dp) if (sopen is not None and sopen > stop_px) else stop_px
        rl = round(pnl_at(fp, q)); stop_kind = "profit-lock"
        line = f"{pid}: PROFIT-LOCK STOP — peaked +${peak_pnl:,} (armed >${ARM_PROFIT}); stop @ {fp} · close {q}{unit} = {rl:+}"
        fired.append(line); print(("DRY " if a.dry else "") + line)
        if not a.dry:
            p["realized"] = round(float(p.get("realized", 0))) + rl
            append_order(ts=TS, id=pid, sym=p["sym"], action="cut", side=p.get("side", "Long"), qty=q, unit=unit, px=fp,
                         kind=kind, detail=f"AUTO profit-lock stop @ {fp} — peaked +${peak_pnl:,}, ratchet stop at ${STOP_PNL} P&L (armed once >${ARM_PROFIT})",
                         usd=round(fp * (mult if is_val else 1) * q), realized=rl, status="filled")
        q = 0

    p["peak_pnl"] = peak_pnl                     # cache the running peak for display (recomputed from water marks anyway)
    if a.dry or (not evs and not stop_kind): continue
    p["orig_qty"] = orig; p["tp_fired"] = sorted(tp_fired); p["cl_fired"] = sorted(cl_fired)
    set_qty(p, q); m["contracts"] = q
    _closetxt = {"breakeven": "breakeven stop", "profit-lock": "PROFIT-LOCK stop", "r1-rule": "R1 rule exit"}.get(stop_kind, "AUTO-LADDER fully exited")
    if q <= 0:
        p["closed"] = True; p["note"] = p.get("note", "") + f" | {_closetxt} {TS}."
        pl["positions"][pid] = {"size": "closed", "since": pl["positions"].get(pid, {}).get("since", ""), "note": p["note"][:150]}
    else:
        pl["positions"][pid] = {"size": f"{round(q*entry*(1 if not is_val else mult)/NAV*100,1)}%",
                                "since": pl["positions"].get(pid, {}).get("since", ""), "note": pl["positions"].get(pid, {}).get("note", "")}

if not a.dry and fired:
    json.dump(pos, open(D + "web/data/option_positions.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(mk,  open(D + "web/data/option_marks.json", "w", encoding="utf-8"), indent=1)
    pl["updated"] = TS; json.dump(pl, open(D + "production_list.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"\n{'DRY-RUN — ' if a.dry else ''}auto-ladder: {len(fired)} tranche(s) fired")
