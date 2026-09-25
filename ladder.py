# AQI Trading — shared 20-30-30-20 exit-ladder geometry.
# One source of truth for rung PRICES + which session extreme confirms each rung,
# used by both ladder_exec.py (auto-fire) and aqi_trading.py (display).
FRAC = [20, 30, 30, 20]

def width(sp):
    s = sp.get("structure")
    if s == "call_spread":                       return abs(sp["short_strike"] - sp["long_strike"])
    if s in ("bear_call_spread", "put_spread"):  return abs(sp["long_strike"] - sp["short_strike"])
    if s == "bull_put_spread":                   return abs(sp["short_strike"] - sp["long_strike"])
    if s == "iron_fly":                          return abs(sp["call_wing"] - sp["short_strike"])
    return None

def rungs(sp, entry):
    """Return the ladder geometry for a position.
      basis : 'underlying' (rungs are stock prices)  |  'value' (rungs are the option mark)
      tp    : 4 take-profit rung levels (favorable)   ·  cl : 4 cut-loss rung levels (adverse)
      fav   : 'hi' or 'lo' — which SESSION EXTREME confirms a take-profit rung
      adv   : 'hi' or 'lo' — which SESSION EXTREME confirms a cut-loss rung
      fracs : [20,30,30,20] tranche percentages of the ORIGINAL size
    """
    s = sp["structure"]; e = float(entry); w = width(sp)
    if s == "long_equity":       # long stock: take profit as it RISES, cut as it FALLS
        return dict(basis="underlying", fracs=FRAC, fav="hi", adv="lo",
                    tp=[round(e*m, 2) for m in (1.04, 1.08, 1.12, 1.16)],
                    cl=[round(e*m, 2) for m in (.97, .94, .91, .88)])
    if s == "short_index":       # short stock: take profit as it FALLS, cut as it RISES
        return dict(basis="underlying", fracs=FRAC, fav="lo", adv="hi",
                    tp=[round(e*m, 2) for m in (.99, .98, .97, .96)],
                    cl=[round(e*m, 2) for m in (1.01, 1.02, 1.03, 1.04)])
    pk = sp.get("premium_kind", "debit")
    if pk == "debit":            # long option: profit as VALUE rises, cut as it falls
        tp = [round(e + f*(w-e), 2) for f in (.25, .5, .75, .9)] if s == "call_spread" else [round(e*m, 2) for m in (1.4, 1.8, 2.2, 2.6)]
        return dict(basis="value", fracs=FRAC, fav="hi", adv="lo",
                    tp=tp, cl=[round(e*m, 2) for m in (.75, .5, .25, .10)])
    # credit / short premium: profit as VALUE decays (falls), cut as it rises
    cl = [round(e*m, 2) for m in (1.5, 2, 2.5, 3)] if s in ("straddle", "short_call", "short_put") else [round(e + f*(w-e), 2) for f in (.25, .5, .75, .9)]
    return dict(basis="value", fracs=FRAC, fav="lo", adv="hi",
                tp=[round(e*m, 2) for m in (.75, .5, .25, .10)], cl=cl)

def spread_rungs(sp, u_entry):
    """UNDERLYING-driven ladder for an option spread: the 20-30-30-20 rungs are STOCK prices scaled to
    the spread's own payoff geometry, and the tranche executes on the OPTION. D = distance from the entry
    underlying to the SHORT strike — the max-value CAP for a debit spread, the DANGER line for a credit
    spread. Take-profit steps the favorable direction toward that cap in quarters (R4 lands on the cap);
    the cut-loss steps the adverse direction the same distances (a credit spread's R4 cut = the short
    strike). Same shape as rungs(), basis='underlying' — plan_fires/breakeven_stop are fed the UNDERLYING
    extremes, but ladder_exec books the fill at the current option mark."""
    s = sp["structure"]; e = float(u_entry); ss = float(sp["short_strike"]); D = abs(ss - e)
    bullish = s in ("call_spread", "bull_put_spread")            # profits as the stock RISES
    sign = 1 if bullish else -1
    tp = [round(e + sign * f * D, 2) for f in (.25, .5, .75, 1.0)]     # take-profit steps toward the cap; R4 = the cap
    cl = [round(e - sign * f * D, 2) for f in (.55, .70, .85, 1.0)]    # cut-loss over the BACK HALF (room before de-risking); R4 = short strike
    return dict(basis="underlying", fracs=FRAC, fav=("hi" if bullish else "lo"),
                adv=("lo" if bullish else "hi"), tp=tp, cl=cl, spread_D=round(D, 2))

def reached(extreme_dir, level, sess_hi, sess_lo):
    """Has the session extreme reached a rung?  extreme_dir 'hi' → need sess_hi >= level; 'lo' → sess_lo <= level."""
    if extreme_dir == "hi": return sess_hi is not None and sess_hi >= level
    return sess_lo is not None and sess_lo <= level

PUSH = 0.15  # a >=15% push toward the next rung that then fails -> frontier trails to the level-1 exit price (exhaustion-out; was 0.5, too strict — suppressed ANET L3 2026-08-14)

def _beyond(x, lv, d):     # is x at-or-past level lv in direction d ('hi' up, 'lo' down)?
    return x is not None and (x >= lv if d == "hi" else x <= lv)

ARM_PROFIT = 2500          # once live P&L has PEAKED above this ...
STOP_PNL   = -1000         # ... a hard stop closes the whole position if P&L falls to here.

def profit_lock(peak_pnl, cur_pnl, arm=ARM_PROFIT, floor=STOP_PNL):
    """Profit-protection ratchet: True (close the position) once the position has been up more than
    `arm` and its current P&L has since fallen to `floor` or worse. Applies to every position."""
    return peak_pnl is not None and cur_pnl is not None and peak_pnl > arm and cur_pnl <= floor

BE_BUFFER = 0.002          # "just above entry" — the L1-banked stop locks a hair of profit, not a scratch

def be_level(entry, fav):
    """The level-0 stop: JUST ABOVE entry in the favorable direction (locks a small gain after L1)."""
    return round(entry * (1 + BE_BUFFER), 2) if fav == "hi" else round(entry * (1 - BE_BUFFER), 2)

def breakeven_stop(g, entry, now, sess_hi, sess_lo, sess_open, tp_fired):
    """GRADUATED trailing stop on the remaining balance — RATCHETS UP one profit level
    per take-profit banked (user rule, corrected 2026-08-19; buffered 2026-09-10):
      · after the 1st take-profit  → stop JUST ABOVE ENTRY (entry ± BE_BUFFER — a locked hair of profit)
      · after the 2nd take-profit  → stop RATCHETS to the R1 (1st take-profit) level — a LOCKED PROFIT
      · after the 3rd take-profit (80% out) → stop tightens to the R2 (2nd take-profit) level, so the
        final 20% runner either stops there or rides to R4.
    i.e. stop = R(n-1) once n>=2 profits are banked, else just-above-entry. Close-basis (uses `now`). Fill
    AT the stop level (the ladder has clearly traded through it); the L1 case is gap-aware.
    Returns (triggered, fill_px)."""
    if not tp_fired or now is None or entry is None:
        return (False, None)
    n = len(tp_fired)
    lvl = g["tp"][n - 2] if n >= 2 else be_level(entry, g["fav"])   # R(n-1) once 2+ banked, else just above entry
    if g["fav"] == "hi":                                    # long: stop below — trigger if price drifts back down to lvl
        if now > lvl:
            return (False, None)
        fp = lvl if n >= 2 else (lvl if (sess_hi is not None and sess_hi >= lvl) else (sess_open if sess_open is not None else lvl))
    else:                                                   # short / credit: stop above — trigger if it rises back up to lvl
        if now < lvl:
            return (False, None)
        fp = lvl if n >= 2 else (lvl if (sess_lo is not None and sess_lo <= lvl) else (sess_open if sess_open is not None else lvl))
    return (True, fp)

# ── THE R1 STAGE (Brad 2026-09-23) - between the first and second take-profit on the 20-30-30-20 auto-ladder:
#   * R1 fills 20%.
#   * If price then pushes >= 50% of the way from R1 toward R2 and falls back to R1: another 50% (of the original) exits at R1.
#   * The final 30% exits at R2 on the way back up, or stops at the MIDPOINT between R1 and entry.
#   * No 50% push and price falls back: the whole 80% balance stops at that same R1/entry midpoint.
# Replaces, for this stage only, the 15% frontier trail and the just-above-entry breakeven stop. From R2 on nothing changes.
R1_PUSH = 0.5

def r1_levels(g, entry):
    """(R1, R2, push level, midpoint stop) for the R1 stage, in the ladder's own basis (stock price or option value)."""
    R1, R2 = g["tp"][0], g["tp"][1]
    return R1, R2, R1 + R1_PUSH * (R2 - R1), (R1 + float(entry)) / 2

def r1_actions(g, entry, fpeak, now, sopen, split_done, shi=None, slo=None):
    """What the R1 stage fires this pass. Returns [(tag, what, fill_px, why)]: what = "half" (50% of the original) | "balance".
    Fills at the level (a resting order), or at the session open when the session opened beyond it (a gap)."""
    if now is None or entry is None: return []
    fav = g["fav"]; R1, R2, push, mid = r1_levels(g, entry)
    reach = lambda x, lv: x is not None and (x >= lv if fav == "hi" else x <= lv)     # favourable side of lv
    back = lambda x, lv: x is not None and (x <= lv if fav == "hi" else x >= lv)      # back through lv
    # a GAP fill (at the open) only when the whole session sat beyond the level - it never printed today; otherwise a resting order fills AT the level
    def gapfill(lv):
        never = (shi is not None and shi < lv) if fav == "hi" else (slo is not None and slo > lv)
        return round(sopen, 4) if (sopen is not None and never and ((sopen < lv) if fav == "hi" else (sopen > lv))) else round(lv, 4)
    acts = []
    if not split_done:
        if reach(fpeak, push):
            if back(now, R1):
                acts.append(("r1split", "half", gapfill(R1), f"pushed {int(R1_PUSH*100)}% toward R2 ({push:.2f}) and fell back to R1 - 50% out at R1"))
                split_done = True
        elif back(now, mid):
            return [("r1mid", "balance", gapfill(mid), f"no {int(R1_PUSH*100)}% push; back to the R1/entry midpoint {mid:.2f} - balance out")]
    if split_done and back(now, mid):
        acts.append(("r1mid", "balance", gapfill(mid), f"final 30% stopped at the R1/entry midpoint {mid:.2f}"))
    return acts

def plan_fires(g, fpeak, apeak, now, sopen, tp_fired, cl_fired, cap=4, l1=None, r1_rule=False):
    """Decide which ladder tranches fire, given the running FAVORABLE peak (fpeak), the running
    ADVERSE peak (apeak), the current mark (now), and the session open (sopen).
      Take-profit execution (the user's rule):
        - Level 1 (first tranche) fills at its rung, OR at the OPEN PRINT if the position gapped open
          past it. That price is the "level-1 exit price" (l1).
        - Levels 2+ stay STATIC: a rung the peak cleared and price still holds beyond -> fill at its OWN rung.
        - The FRONTIER tranche TRAILS: a >=PUSH push toward its rung that then pulls back to the prior rung
          fills at the LEVEL-1 EXIT PRICE (the gap open on a gap; else the original level-1 rung) -- don't
          sell into the spike.
      Cut-loss: direct stop off the adverse water mark (a stop hit intraday counts even on a bounce).
    Returns a list of (tag, rung_index, fill_px, mode)  ·  tag: take|cut  ·  mode: open|clear|trail|stop.
    Fires in rung order; stops at the first frontier tranche whose condition isn't met."""
    fav, adv = g["fav"], g["adv"]; tp, cl = g["tp"], g["cl"]
    tpf, clf = set(tp_fired), set(cl_fired); total = len(tpf) + len(clf); evs = []
    gap = _beyond(sopen, tp[0], fav)                # opened past the level-1 rung?
    if l1 is None:                                   # the "level-1 exit price" — R1's actual fill if known, else derived
        l1 = sopen if gap else tp[0]
    j = len(tpf)
    while j < 4 and total < cap:
        lv = tp[j]
        if j == 0:
            if _beyond(fpeak, lv, fav):             # level-1 target reached (gap or touch) -> exit at l1
                evs.append(("take", 0, l1, "open" if gap else "clear"))
            else: break
        elif r1_rule and j == 1:                                       # R1 STAGE: R2 is a resting take - touched = filled at R2
            if _beyond(fpeak, lv, fav): evs.append(("take", 1, lv, "clear"))
            else: break                                                # (no 15% trail here - r1_actions owns this stage)
        elif _beyond(fpeak, lv, fav) and _beyond(now, lv, fav):        # rung cleared and price still holds -> own static rung
            evs.append(("take", j, lv, "clear"))
        else:                                                          # frontier tranche didn't hold at its rung
            prev = tp[j - 1]; push = prev + PUSH * (lv - prev)         # a real ATTEMPT at rung j = pushed >= PUSH of the way toward it
            if j < 3 and _beyond(fpeak, push, fav) and _beyond(prev, now, fav):  # attempted rung j, then fell back to the prior rung -> trail to l1
                evs.append(("take", j, l1, "trail"))                   # (j<3: the final 20% runner never trails -- it rides the graduated stop)
            else: break
        total += 1; j += 1
    # once ANY take-profit level is banked (prior runs or this one), the breakeven stop replaces the cut-loss ladder
    tp_any = len(tpf) > 0 or any(t == "take" for t, *_ in evs)
    k = len(clf)
    while k < 4 and total < cap and not tp_any:
        lv = cl[k]
        if _beyond(apeak, lv, adv):
            fp = sopen if _beyond(sopen, lv, adv) else lv
            evs.append(("cut", k, fp, "stop")); total += 1; k += 1
        else: break
    return evs
