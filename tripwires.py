# Spot/ratio tripwires for LADDER-EXEMPT positions that need a guardrail not tied to noisy Yahoo option marks.
# Triggers off the UNDERLYING (reliable spot), flattens + books the exit when a level is breached.
#   - MA naked short straddle: flatten if MA spot exits the breakeven band [lo, hi]  (undefined-risk guardrail)
#   - SPY/XLU pair: flatten BOTH legs on the ratio stop (+2%), ratio target (-4%), or the time exit
# Run AFTER remark_options.py in the hourly update (uses remark's option mark for the straddle fill).
#   C:/Python314/python.exe tripwires.py [--dry]
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, argparse
from datetime import datetime
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
from order_log import append_order

ap = argparse.ArgumentParser(); ap.add_argument("--dry", action="store_true"); a = ap.parse_args()
D = r"C:/Users/bsul/Documents/weighted_ad/"; TS = datetime.now().strftime("%Y-%m-%d %H:%M")
pos = json.load(open(D + "web/data/option_positions.json", encoding="utf-8"))
mk  = json.load(open(D + "web/data/option_marks.json", encoding="utf-8"))
pl  = json.load(open(D + "production_list.json", encoding="utf-8"))
byid = {p["id"]: p for p in pos}
acted = []

def spot(t):
    try:
        h = yf.Ticker(t).history(period="1d"); return round(float(h["Close"].iloc[-1]), 2) if len(h) else None
    except Exception:
        return None

def flatten(p, fill, why):
    q = int(p.get("shares") or p.get("contracts") or 0)
    if q <= 0: return
    struct = p["structure"]; is_opt = p.get("contracts") is not None
    mult = float(p.get("mult", 100 if is_opt else 1)); pk = p.get("premium_kind", "debit")
    entry = float(p.get("entry_prem", 0))
    if struct == "long_equity":   rl = round((fill - entry) * mult * q)   # mult=1 for equities, contract $/pt for futures
    elif struct == "short_index": rl = round((entry - fill) * mult * q)
    else:                          rl = round(((entry - fill) if pk == "credit" else (fill - entry)) * mult * q)
    unit = "ct" if is_opt else "sh"
    kind = "options" if is_opt else ("equity" if struct == "long_equity" else "index")
    acted.append(f"{p['id']}: TRIPWIRE {why} · close {q}{unit} @ {fill} = {rl:+}")
    print(("DRY " if a.dry else "") + acted[-1])
    if not a.dry:
        p["realized"] = round(float(p.get("realized", 0))) + rl
        p["contracts" if is_opt else "shares"] = 0
        p["closed"] = True; p["note"] = p.get("note", "") + f" | TRIPWIRE {why} {TS}."
        if p["id"] in mk:
            mk[p["id"]]["contracts"] = 0
            mk[p["id"]]["mark"] = float(mk[p["id"]].get("entry", fill))   # mark=entry -> open_pnl 0, pnl = realized only
        append_order(ts=TS, id=p["id"], sym=p["sym"], action="cut", side=p.get("side", "Long"), qty=q, unit=unit,
                     px=fill, kind=kind, detail=f"TRIPWIRE {why} @ {fill}", usd=round(fill * mult * q), realized=rl, status="filled")
        pl["positions"][p["id"]] = {"size": "closed", "since": pl["positions"].get(p["id"], {}).get("since", ""), "note": p["note"][:150]}

def trim_leg(p, tr, fill, why):     # partial trim of one pair leg (stock), books realized, logs, closes at 0
    tr = min(int(tr), int(p.get("shares") or 0))
    if tr <= 0: return
    struct = p["structure"]; entry = float(p.get("entry_prem", 0)); q = int(p.get("shares") or 0)
    _mult = float(p.get("mult", 1)); rl = round(((fill - entry) if struct == "long_equity" else (entry - fill)) * _mult * tr)
    newq = q - tr
    acted.append(f"{p['id']}: {why} · trim {tr}sh @ {fill} = {rl:+} → {newq} left")
    print(("DRY " if a.dry else "") + acted[-1])
    if not a.dry:
        if not p.get("orig_qty"): p["orig_qty"] = q     # capture established size for the Desk "% left"
        p["realized"] = round(float(p.get("realized", 0))) + rl; p["shares"] = newq
        if p["id"] in mk: mk[p["id"]]["contracts"] = newq
        kind = "future" if p.get("asset_class") == "future" else ("equity" if struct == "long_equity" else "index")
        append_order(ts=TS, id=p["id"], sym=p["sym"], action=("trim" if newq > 0 else "cut"), side=p.get("side", "Long"),
                     qty=tr, unit=("ct" if p.get("asset_class") == "future" else "sh"), px=fill, kind=kind, detail=why, usd=round(fill * _mult * tr), realized=rl, status="filled")
        if newq <= 0:
            p["closed"] = True; p["note"] = p.get("note", "") + f" | {why} {TS}."
            pl["positions"][p["id"]] = {"size": "closed", "since": pl["positions"].get(p["id"], {}).get("since", ""), "note": p["note"][:150]}

def _futpx(p):
    """Current price on the POSITION's basis: pinned futures -> fresh yfinance (front);
    auto-marked -> the IBKR mark (refreshed by mark_futures_ibkr just before tripwires)."""
    if p.get("no_auto_mark"):
        return spot(p["ticker"])
    m = mk.get(p["id"], {})
    return m.get("mark")

def sell_futs(p, qty, fill, why):
    """Partial (or full) SELL of a long/short futures position — books realized, logs, closes at 0."""
    q0 = int(p.get("shares") or 0); qty = min(int(qty), q0)
    if qty <= 0: return
    mult = float(p.get("mult", 1)); entry = float(p.get("entry_prem", 0))
    rl = round(((fill - entry) if p["structure"] == "long_equity" else (entry - fill)) * mult * qty)
    newq = q0 - qty
    acted.append(f"{p['id']}: TRIPWIRE {why} · sell {qty}ct @ {fill} = {rl:+}")
    print(("DRY " if a.dry else "") + acted[-1])
    if not a.dry:
        if not p.get("orig_qty"): p["orig_qty"] = q0    # capture established size for the Desk "% left"
        p["realized"] = round(float(p.get("realized", 0))) + rl; p["shares"] = newq
        if p["id"] in mk: mk[p["id"]]["contracts"] = newq
        append_order(ts=TS, id=p["id"], sym=p["sym"], action=("trim" if newq > 0 else "cut"), side=p.get("side", "Long"),
                     qty=qty, unit="ct", px=fill, kind="future", detail=why, usd=round(fill * mult * qty), realized=rl, status="filled")
        if newq <= 0:
            p["closed"] = True; p["note"] = p.get("note", "") + f" | {why} {TS}."
            if p["id"] in mk: mk[p["id"]]["mark"] = float(mk[p["id"]].get("entry", fill))
            pl["positions"][p["id"]] = {"size": "closed", "since": pl["positions"].get(p["id"], {}).get("since", ""), "note": p["note"][:150]}

def trim_spread(p, qty, fill, why):     # partial buy-back (credit) / sell (debit) of an option spread; books realized, logs
    q0 = int(p.get("contracts") or 0); qty = min(int(qty), q0)
    if qty <= 0: return
    mult = float(p.get("mult", 100)); entry = float(p.get("entry_prem", 0)); credit = p.get("premium_kind") == "credit"
    rl = round(((entry - fill) if credit else (fill - entry)) * mult * qty)
    newq = q0 - qty
    acted.append(f"{p['id']}: {why}  {'cover' if credit else 'sell'} {qty}ct @ {fill} = {rl:+}")
    print(("DRY " if a.dry else "") + acted[-1])
    if not a.dry:
        if not p.get("orig_qty"): p["orig_qty"] = q0
        p["realized"] = round(float(p.get("realized", 0))) + rl; p["contracts"] = newq
        if p["id"] in mk: mk[p["id"]]["contracts"] = newq
        append_order(ts=TS, id=p["id"], sym=p["sym"], action=("trim" if newq > 0 else "cut"), side=p.get("side", "Short"),
                     qty=qty, unit="ct", px=fill, kind="spread", detail=why, usd=round(fill * mult * qty), realized=rl, status="filled")
        if newq <= 0:
            p["closed"] = True; p["note"] = p.get("note", "") + f" | {why} {TS}."
            pl["positions"][p["id"]] = {"size": "closed", "since": pl["positions"].get(p["id"], {}).get("since", ""), "note": p["note"][:150]}

# --- MA naked short straddle: breakeven-band spot guardrail ---
ma = byid.get("ma_straddle")
if ma and not ma.get("closed") and ma.get("spot_trip"):
    s = spot(ma["ticker"]); lo, hi = ma["spot_trip"]["lo"], ma["spot_trip"]["hi"]
    if s is None:
        print("MA spot unavailable — skipped")
    elif s <= lo or s >= hi:
        fill = float(mk.get("ma_straddle", {}).get("mark", ma["entry_prem"]))   # book at the current straddle mark
        flatten(ma, fill, f"MA {s} beyond breakeven [{lo}/{hi}]")
    else:
        print(f"MA spot {s} inside [{lo}/{hi}] — OK")

# --- RUT floor (IWM Nov20 300/285 bull put spread): SINGLE stop — close < 295.4 = full exit ---
rut = byid.get("iwm_rut_floor")
if rut and not rut.get("closed") and not rut.get("pending") and rut.get("spot_trip"):
    s = spot(rut["ticker"]); lo = rut["spot_trip"]["lo"]
    if s is None:
        print("RUT (IWM) spot unavailable — skipped")
    elif s < lo:
        fill = float(mk.get("iwm_rut_floor", {}).get("mark", rut["entry_prem"]))   # book at the current spread mark
        flatten(rut, fill, f"RUT floor: IWM close {s} < {lo} (RUT ~2982) — full exit")
    else:
        print(f"RUT floor: IWM {s} >= {lo} — OK")

# --- SPY/XLU pair: ratio stop / target / time exit (flatten BOTH legs) ---
spyl, xlul = byid.get("spy_short_pair"), byid.get("xlu_long_pair")
if spyl and not spyl.get("closed"):
    sp, xl = spot("SPY"), spot("XLU"); ratio = round(sp / xl, 4) if (sp and xl) else None
    r_stop, r_tgt, texit = spyl.get("ratio_stop"), spyl.get("ratio_target"), spyl.get("time_exit")
    why = None
    if ratio is not None and r_stop and ratio >= r_stop:   why = f"ratio {ratio} >= stop {r_stop}"
    elif ratio is not None and r_tgt and ratio <= r_tgt:   why = f"ratio {ratio} <= target {r_tgt}"
    elif texit and TS[:10] >= texit:                       why = f"time exit {texit}"
    if why:
        if sp: flatten(spyl, sp, "SPY/XLU " + why)
        if xl and xlul: flatten(xlul, xl, "SPY/XLU " + why)
    elif ratio is not None:
        print(f"SPY/XLU ratio {ratio} — stop {r_stop} / target {r_tgt} / exit {texit} — OK")

# --- XLE/TAN pair: 20/30/30/20 TAKE-PROFIT ladder on the ratio (trim BOTH legs each rung) ---
xle, tan = byid.get("xle_long_pair"), byid.get("tan_short_pair")
if xle and tan and xle.get("pair_ladder") and not xle.get("closed") and not xle.get("pending"):
    sx, st = spot("XLE"), spot("TAN")
    if sx and st:
        ratio = round(sx / st, 4)
        e_ratio = round(float(xle["entry_prem"]) / float(tan["entry_prem"]), 4)     # from the actual fill VWAPs
        rhi = max(xle.get("ratio_run_hi") or ratio, ratio)                          # favorable water mark (long the ratio)
        tp = [round(e_ratio * (1 + pc / 100.0), 4) for pc in xle.get("tp_pct", [1, 2, 3, 4])]
        fr = xle.get("fracs", [20, 30, 30, 20]); nf = int(xle.get("tp_fired_pair", 0))
        ox, ot = int(xle.get("orig_qty") or 0), int(tan.get("orig_qty") or 0)
        k = nf
        while k < 4 and rhi >= tp[k]:                                               # take-profit tranches on the ratio run-high
            trim_leg(xle, round(fr[k] / 100 * ox), sx, f"XLE/TAN R{k+1} take {fr[k]}% · ratio {tp[k]}")
            trim_leg(tan, round(fr[k] / 100 * ot), st, f"XLE/TAN R{k+1} take {fr[k]}% · ratio {tp[k]}")
            k += 1
        stop_lvl = e_ratio if k > 0 else round(e_ratio * (1 + xle.get("stop_pct", -2) / 100.0), 4)  # breakeven after a take, else -2%
        if ratio <= stop_lvl and int(xle.get("shares") or 0) > 0:
            flatten(xle, sx, f"XLE/TAN balance stop · ratio {ratio} ≤ {stop_lvl}")
            flatten(tan, st, f"XLE/TAN balance stop · ratio {ratio} ≤ {stop_lvl}")
        if not a.dry:
            xle["tp_fired_pair"] = k; xle["ratio_run_hi"] = rhi
        print(f"XLE/TAN ratio {ratio} (entry {e_ratio}) · run-hi {rhi} · rungs {tp} · {k}/4 taken · stop {stop_lvl}")
    else:
        print("XLE/TAN spot unavailable — skipped")

# --- Protective BUY-STOPS: cover the ENTIRE short if price >= buy_stop (COIN, SI, …) ---
for _bid, _bp in list(byid.items()):
    if _bp.get("closed") or not _bp.get("buy_stop"):
        continue
    _isfut = _bp.get("asset_class") == "future" or str(_bp.get("ticker", "")).endswith("=F")
    _bpx = _futpx(_bp) if _isfut else spot(_bp["ticker"])
    _bs = float(_bp["buy_stop"])
    if not _bpx:
        print(f"{_bid}: price unavailable — skipped"); continue
    if _bpx >= _bs and int(_bp.get("shares") or _bp.get("contracts") or 0) > 0:
        flatten(_bp, _bpx, f"{_bp['ticker']} buy-stop: {_bpx} >= {_bs} — cover full short")
    else:
        print(f"{_bid}: {_bpx} < buy-stop {_bs} — OK")

# --- SELL-STOPS (any long with a sell_stop): sell full, or down to stop_keep, if price <= sell_stop ---
for _sid, _p in list(byid.items()):
    if _p.get("closed") or not _p.get("sell_stop"):
        continue
    _isfut = _p.get("asset_class") == "future" or str(_p.get("ticker", "")).endswith("=F")
    _s = _futpx(_p) if _isfut else spot(_p["ticker"])
    _ss = float(_p["sell_stop"]); _keep = int(_p.get("stop_keep", 0))
    if not _s:
        print(f"{_sid}: price unavailable — skipped"); continue
    if _p.get("trail_stop"):                       # trailing stop: ratchet up under new highs, never down
        _hwm = max(float(_p.get("trail_hwm", _s)), _s)
        _new = round(_hwm - float(_p.get("trail_offset", 0)), 3)
        if _new > _ss: _ss = _new
        if not a.dry:
            _p["trail_hwm"] = round(_hwm, 3); _p["sell_stop"] = _ss
        print(f"{_sid}: trail hwm {round(_hwm,3)} - off {_p.get('trail_offset')} -> stop {_ss}")
    if _s <= _ss and int(_p.get("shares") or 0) > _keep:
        _n = int(_p["shares"]) - _keep
        sell_futs(_p, _n, _s, f"{_p['ticker']} sell-stop ({_ss}): {_s} <= {_ss} — sell {_n}" + (f", keep {_keep}" if _keep else " (full)"))
    else:
        print(f"{_sid}: {_s} > sell-stop {_ss} — OK")

# --- EWC (SPY/EWC ratio pair) cut-loss ladder: R1 -3% trim 30% both legs, R2 -6% FULL STOP ---
ewc = byid.get("spyewc_ewc_long"); spyh = byid.get("spyewc_spy_short")
if ewc and ewc.get("cut_ladder") and not ewc.get("closed"):
    es = spot("EWC"); ss = spot("SPY")
    if not es:
        print("EWC spot unavailable — skipped")
    else:
        e_ent = float(ewc["entry_prem"]); r1 = round(e_ent * 0.97, 2); r2 = round(e_ent * 0.94, 2)
        nf = len(ewc.get("cl_fired", []))
        if es <= r2 and int(ewc.get("shares") or 0) > 0:                  # 2nd rung = FULL STOP
            flatten(ewc, es, f"EWC cut R2 (-6% {r2}): FULL STOP {es}")
            if spyh and ss and not spyh.get("closed") and int(spyh.get("shares") or 0) > 0:
                flatten(spyh, ss, f"EWC cut R2 (-6%): full stop SPY hedge {ss}")
        elif es <= r1 and nf < 1 and int(ewc.get("shares") or 0) > 0:     # 1st rung = trim 30%
            trim_leg(ewc, round(0.30 * int(ewc.get("orig_qty") or ewc["shares"])), es, f"EWC cut R1 (-3% {r1}): trim 30%")
            if spyh and ss:
                trim_leg(spyh, round(0.30 * int(spyh.get("orig_qty") or spyh["shares"])), ss, f"EWC cut R1 (-3%): trim 30% SPY hedge")
            if not a.dry:
                ewc["cl_fired"] = ewc.get("cl_fired", []) + [1]
        else:
            print(f"EWC {es} > R1 {r1} — OK (rungs fired {nf})")

# --- RATIO-PAIR 20-30-30-20 ladder on the RATIO's move: TP +4/8/12/16%, cut -3/-6/-9/-12% ---
_PAIRS = [("XLE/TAN", "tan_long_xt", "xle_short_xt"), ("SPY/XLI", "xli_long_sx", "spy_short_sx"),
          ("GLD/GDX", "gld_long_gg", "gdx_short_gg"), ("XHB/SPY", "xhb_long_xs", "spy_short_xs"),
          ("MTUM/RSP", "mtum_dep", "rsp_dep"), ("SMH/QQQE", "smh_dep", "qqqe_dep"),
          ("SI/GC", "sigc_si_long", "sigc_gc_short"), ("KEZ/ZWZ", "kczw_zw_short", "kczw_ke_long"),
          ("VXX/VXZ", "kd_vxx_vxz_b", "kd_vxx_vxz_a"), ("SPY/TLT", "kd_spy_vs_tlt_a", "kd_spy_vs_tlt_b"),
          ("SPY/XLE", "sxe_t15_spy", "sxe_t15_xle"), ("MSTR/IBIT", "mi_t15_mstr", "mi_t15_ibit"), ("XLK/XLP", "kp_t15_xlk", "kp_t15_xlp"),
          ("SPHB/SPLV", "sphb_splv_sphb", "sphb_splv_splv"),
          ("XLY/XLP", "xlyxlp_d28_xly", "xlyxlp_d28_xlp"), ("GLD/GDXJ", "gldgdxj_d28_gld", "gldgdxj_d28_gdxj"), ("TLT/SPY", "tltspy_d28_tlt", "tltspy_d28_spy"),
          ("GLD/SLV", "gldslv_d29_gld", "gldslv_d29_slv"), ("IWF/IWD", "iwfiwd_d02_iwf", "iwfiwd_d02_iwd"), ("SPY/RSP", "spyrsp_d02_spy", "spyrsp_d02_rsp")]   # Brad 2026-09-29 override, $200k/leg   # Weekly Spreads override (Brad 2026-09-28)   # Testing-15 deploys (deploy_at.py)
_TP, _CL, _FR = [4, 8, 12, 16], [-3, -6, -9, -12], [20, 30, 30, 20]
# PER-PAIR LEVELS (Brad 2026-09-29, GLD/SLV: "the pair does not move like a regular trade... a $200k weight would at best create a
#   $20k profit or -5k loss"): tp/cl in ratio %, fr = 20/30/30/20 tranche %, stop_idx = the cut index that flattens the balance.
_PAIR_LEVELS = {"GLD/SLV": {"tp": [2.5, 5, 7.5, 10], "cl": [-2.5], "fr": [20, 30, 30, 20], "stop_idx": 0}}
def _trim_pair(lp, sp, lspot, sspot, frac, why):
    for leg, fp in ((lp, lspot), (sp, sspot)):
        if not leg.get("orig_qty"): leg["orig_qty"] = int(leg.get("shares") or 0)
        tr = round(frac / 100 * int(leg["orig_qty"]))
        if tr > 0: trim_leg(leg, tr, fp, why)
for _pn, _lid, _sid in _PAIRS:
    _lp, _sp = byid.get(_lid), byid.get(_sid)
    if not _lp or not _sp or _lp.get("closed") or _sp.get("closed"): continue
    _ls, _ss = spot(_lp["ticker"]), spot(_sp["ticker"])
    if not _ls or not _ss:
        print(f"{_pn}: spot unavailable — skipped"); continue
    _rent = float(_lp["entry_prem"]) / float(_sp["entry_prem"])
    _lm, _sm = mk.get(_lid, {}), mk.get(_sid, {})
    _lhi, _slo = (_lm.get("run_hi") or _ls), (_sm.get("run_lo") or _ss)   # favorable extremes: long high / short low
    _llo, _shi = (_lm.get("run_lo") or _ls), (_sm.get("run_hi") or _ss)   # adverse extremes
    _rpeak = ((_lhi / _slo) / _rent - 1) * 100                            # best favorable ratio move since entry (arms TPs)
    _rtrough = ((_llo / _shi) / _rent - 1) * 100                          # worst adverse ratio move (arms cuts)
    _rnow = ((_ls / _ss) / _rent - 1) * 100
    _tpf, _clf = set(_lp.get("pair_tp_fired", [])), set(_lp.get("pair_cl_fired", []))
    _did = False
    _PL = _PAIR_LEVELS.get(_pn, {}); _TPp, _CLp, _FRp, _SIDX = _PL.get("tp", _TP), _PL.get("cl", _CL), _PL.get("fr", _FR), _PL.get("stop_idx", 1)
    for _i, _lv in enumerate(_TPp):                            # take-profits arm off the favorable PEAK, fill at market — only while still in the money
        if _i not in _tpf and not _clf and _rpeak >= _lv and _rnow > 0:
            _trim_pair(_lp, _sp, _ls, _ss, _FRp[_i], f"{_pn} ratio peaked +{_rpeak:.1f}% >= R{_i+1} (+{_lv}%): take {_FRp[_i]}% both legs @ mkt (now {_rnow:+.1f}%)")
            _tpf.add(_i); _did = True
    for _i, _lv in enumerate(_CLp):                            # cuts arm off the adverse TROUGH (only if no TP banked)
        if _i not in _clf and not _tpf and _rtrough <= _lv:
            if _i >= _SIDX:                                          # L2 STOP-OUT (Brad 2026-09-22): a stock that reaches cut level 2 is an AUTOMATIC stop-out of the BALANCE - no L3/L4 tranches
                _why = f"{_pn} ratio troughed {_rtrough:.1f}% <= L{_i+1} ({_lv}%): STOP-OUT at L{_i+1} - flatten the balance, both legs @ mkt"
                trim_leg(_lp, int(_lp.get("shares") or 0), _ls, _why); trim_leg(_sp, int(_sp.get("shares") or 0), _ss, _why)
                _clf.update(range(len(_CLp))); _did = True; break
            _trim_pair(_lp, _sp, _ls, _ss, _FRp[_i], f"{_pn} ratio troughed {_rtrough:.1f}% <= L{_i+1} ({_lv}%): cut {_FR[_i]}% both legs @ mkt")
            _clf.add(_i); _did = True
    # profit RATCHET on the balance (user rule 2026-09-10): once a TP is banked, protect the remainder —
    #   after L1 -> stop JUST ABOVE entry (+0.2%);  after L2 -> stop at R1 (+4%);  after L3 -> stop at R2 (+8%)
    _n = len(_tpf)
    if _n >= 1 and not _clf and int(_lp.get("shares") or 0) > 0 and int(_sp.get("shares") or 0) > 0:
        _stop_lv = _TPp[_n - 2] if _n >= 2 else 0.2             # R(n-1)% once 2+ banked, else +0.2% just above entry
        if _rnow <= _stop_lv:
            _why = f"{_pn} RATCHET STOP: ratio back to {_rnow:+.1f}% <= +{_stop_lv}% ({_n} TP banked, stop at {'R'+str(_n-1) if _n>=2 else 'just above entry'}) — flatten balance @ mkt"
            trim_leg(_lp, int(_lp.get("shares") or 0), _ls, _why)
            trim_leg(_sp, int(_sp.get("shares") or 0), _ss, _why)
            _did = True
    if _did and not a.dry:
        _lp["pair_tp_fired"], _lp["pair_cl_fired"] = sorted(_tpf), sorted(_clf)
    elif not _did:
        print(f"{_pn}: now {_rnow:+.1f}% peak {_rpeak:+.1f}% trough {_rtrough:+.1f}% — OK (tp {sorted(_tpf)} cl {sorted(_clf)})")

# --- OPTION-SPREAD 20-30-30-20 profit ladder (+ premium-preserving debit cut) ---
# credit spreads take profit as the mark decays (% of credit captured); debit spreads as the mark gains.
# TPs arm off the mark's favorable water mark (run_lo credit / run_hi debit) and fill at market.
_SPREAD = ("bull_put_spread", "bear_call_spread", "call_spread", "put_spread")
_SFR = [20, 30, 30, 20]
for _sp in pos:
    if _sp.get("closed") or _sp.get("structure") not in _SPREAD:
        continue
    if _sp.get("hold_to_expiry"):                                   # Brad 2026-10-12 (ZC-01): rides to expiry - no TP ladder / exhaustion-out; brief STOPS only
        continue
    _sid = _sp["id"]; _ent = float(_sp.get("entry_prem") or 0); _m = mk.get(_sid, {}); _mark = _m.get("mark")
    if _mark is None or _ent <= 0 or int(_sp.get("contracts") or 0) <= 0:
        continue
    _cr = _sp.get("premium_kind") == "credit"
    if _cr:
        _peak = (_ent - (_m.get("run_lo") or _mark)) / _ent * 100   # % of credit captured at best
        _adv = (_mark - _ent) / _ent * 100; _tp_lv = [25, 50, 75, 90]
    else:
        _peak = ((_m.get("run_hi") or _mark) - _ent) / _ent * 100   # % debit gain at best
        _adv = (_ent - _mark) / _ent * 100; _tp_lv = [25, 50, 75, 100]
    _tpf = set(_sp.get("tp_fired", [])); _did = False
    for _i, _lv in enumerate(_tp_lv):                               # take-profit, only while still favorable (adverse < 25%)
        if _i not in _tpf and _peak >= _lv and _adv < 25:
            if not _sp.get("orig_qty"): _sp["orig_qty"] = int(_sp.get("contracts") or 0)
            _tr = round(_SFR[_i] / 100 * int(_sp["orig_qty"]))
            if _tr > 0:
                trim_spread(_sp, _tr, _mark, f"{_sid} {'credit' if _cr else 'debit'} spread {_peak:.0f}% captured >= TP{_i+1} ({_lv}%): take {_SFR[_i]}% @ mkt")
                _tpf.add(_i); _did = True
    if not _cr and not _tpf and _adv >= 60:                         # debit spread bleeding out with no profit banked -> preserve premium
        trim_spread(_sp, int(_sp.get("contracts") or 0), _mark, f"{_sid} debit spread down {_adv:.0f}%: cut to preserve premium")
        _did = True
    # EXHAUSTION-OUT (user rule, ANET 2026-09-10): after a TP is banked, if the mark pushed ABOVE the last
    # banked level (toward the next TP) then REVERTED back below it (failed to advance), flatten the WHOLE
    # remaining balance AT that last-banked profit level. i.e. 100% out at P_n: the tranche on the way up +
    # the balance on the failed continuation. Fills at the profit level (resting stop caught it there).
    _nb = len(_tpf)
    if _nb >= 1 and not _did and int(_sp.get("contracts") or 0) > 0:
        _lv0 = _tp_lv[_nb - 1]                                       # last banked take-profit level (%)
        _cur_lv = ((_ent - _mark) / _ent * 100) if _cr else ((_mark - _ent) / _ent * 100)   # current favorable %
        if _peak > _lv0 + 0.5 and _cur_lv < _lv0:                    # rallied past P_n toward the next TP, then failed back below it
            _dp = 4 if _sp.get("asset_class") == "future_option" else 2   # RB-style FOPs quote in fractions of a cent
            _px0 = round(_ent * (1 - _lv0 / 100), _dp) if _cr else round(_ent * (1 + _lv0 / 100), _dp)
            trim_spread(_sp, int(_sp.get("contracts") or 0), _px0,
                        f"{_sid} EXHAUSTION-OUT: peaked +{_peak:.0f}% past P{_nb} ({_lv0}%) then failed back to {_cur_lv:+.0f}% - flatten balance @ P{_nb} {_px0}")
            _did = True
    if _did and not a.dry:
        _sp["tp_fired"] = sorted(_tpf)

if not a.dry and acted:
    json.dump(pos, open(D + "web/data/option_positions.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(mk,  open(D + "web/data/option_marks.json", "w", encoding="utf-8"), indent=1)
    pl["updated"] = TS; json.dump(pl, open(D + "production_list.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"\n{'DRY — ' if a.dry else ''}tripwires: {len(acted)} action(s)")
