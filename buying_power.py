"""buying_power.py -> live/desk/buying_power.json + the terminal Risk tab's "Buying power & margin regime" section (Brad 2026-10-24:
"establish the portfolio margin buying power for the account and be as granular as possible to determine the why and how for the account's
capabilities and current balances in cash and margin").

Three views of the SAME live book, side by side, position by position:
  1. IBKR's own numbers (live_sync.py: account summary + the -S securities / -C commodities segments) - the truth.
  2. A RULE-BASED reconstruction (Reg T / IBKR house strategy rules): long stock 25% maint / 50% Reg T initial, short stock 30% maint
     (min $5 a share) / 50% initial, long options paid in full (no loan value), covered calls = the stock's requirement, put / call spreads
     = their max loss, naked short options = premium + max(20% x S - OTM, 10% x strike-or-S). If it matches IBKR's maintenance, the
     account is on rule-based (Reg T) margin.
  3. The PORTFOLIO MARGIN model (pm_margin.py: TIMS stress per class + IBKR's concentration test, initial = 110% of maintenance) -
     what IBKR would charge the same book on a PM account.
Capacity = how much more could be held: under the current regime (IBKR's intraday buying power, the overnight Reg T SMA limit) and under
PM (available funds / the requirement per $ of exposure by product type, and the single-name concentration ceiling). Read-only: nothing here
changes the account; switching to Portfolio Margin is Brad's application in IBKR's Client Portal.
"""
import json
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
LIVE = BASE / "live"
OUT = LIVE / "desk" / "buying_power.json"

LONG_M, SHORT_M, REGT_I = 0.25, 0.30, 0.50
PM_INIT_X = 1.10
PM_RATE = {"Broad-based index ETF (SPY, QQQ, IWF/IWD)": 0.08, "Small-cap index ETF (IWM, IJR)": 0.10,
           "Single stock / sector, commodity, bond or other ETF": 0.15}
CONC = 0.30                                         # IBKR concentration test: the two riskiest names moved 30%


def jl(p, d=None):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception: return d


def regime_of(gap_rb, gap_pm):
    """which rebuild IBKR's securities maintenance matches. IBKR does not report the margin type over the API, so this is inferred, and it needs a clear winner: on a small
    options book the two can land close together in total while disagreeing name by name (2026-11-07: rule-based 0.4% away, PM model 4.2% away, CAT 34.0k vs 28.0k, MU 5.0k vs 10.4k)."""
    rb, pm = (abs(gap_rb) if gap_rb is not None else None), (abs(gap_pm) if gap_pm is not None else None)
    if rb is not None and rb <= 5 and (pm is None or rb + 1 <= pm): return "REG T (rule-based)"
    if pm is not None and pm <= 15 and (rb is None or pm + 1 <= rb): return "PORTFOLIO MARGIN"
    return "UNCLEAR - neither reconstruction matches" if not ((rb is not None and rb <= 5) or (pm is not None and pm <= 15)) else "UNCLEAR - both reconstructions are this close"


def rule_based(positions):
    """per underlying: (rows, maint, regt_init, notes) under Reg T / IBKR house strategy rules"""
    by = {}
    for p in positions:
        if p["sec_type"] in ("STK", "OPT"): by.setdefault(p["symbol"], []).append(p)     # futures: futures_rows()
    out = []
    for sym, ps in sorted(by.items()):
        stk = next((p for p in ps if p["sec_type"] == "STK"), None)
        opts = [p for p in ps if p["sec_type"] == "OPT"]
        S = (stk or {}).get("mark") or next((p.get("und_price") for p in opts if p.get("und_price")), None)
        maint = init = 0.0; why = []
        if stk:
            q, mv = stk["qty"], abs(stk.get("market_value") or 0)
            if q > 0: m, i = LONG_M * mv, REGT_I * mv; why.append(f"long stock {q:g} sh ${mv:,.0f}: 25% maint / 50% Reg T")
            else:
                m = max(SHORT_M * mv, 5.0 * abs(q)); i = REGT_I * mv; why.append(f"short stock {abs(q):g} sh ${mv:,.0f}: 30% maint / 50% Reg T")
            maint += m; init += i
        shares_free = max(0.0, (stk or {}).get("qty") or 0)              # long shares available to cover short calls
        calls = sorted([p for p in opts if p["right"] == "C"], key=lambda p: p["strike"])
        puts = sorted([p for p in opts if p["right"] == "P"], key=lambda p: p["strike"])
        for side in (calls, puts):
            longs = [[p, p["qty"]] for p in side if p["qty"] > 0]
            for p in [p for p in side if p["qty"] < 0]:
                n = abs(p["qty"]); mult = float(p.get("multiplier") or 100); K = p["strike"]; prem = abs(p.get("market_value") or 0) / n
                while n > 0:
                    if p["right"] == "C" and shares_free >= mult:            # covered call: the stock carries it
                        k = min(n, int(shares_free // mult)); shares_free -= k * mult; n -= k
                        why.append(f"short {k:g} {K:g} call covered by stock: no extra"); continue
                    # a long option of the same type & expiry protects it -> spread = max loss (0 when the long is the better strike)
                    lg = next((l for l in longs if l[1] > 0 and l[0]["expiry"] == p["expiry"]), None)
                    if lg:
                        k = min(n, lg[1]); lg[1] -= k; n -= k
                        width = (K - lg[0]["strike"]) if p["right"] == "P" else (lg[0]["strike"] - K)
                        r = max(0.0, width) * mult * k; maint += r; init += r
                        why.append(f"{'put' if p['right'] == 'P' else 'call'} spread {k:g}x short {K:g} / long {lg[0]['strike']:g}: max loss ${r:,.0f}"); continue
                    otm = max(0.0, (K - S) if p["right"] == "C" else (S - K)) if S else 0.0
                    base = S if p["right"] == "C" else K
                    r = (prem + max(0.20 * (S or 0) - otm, 0.10 * (base or 0)) * mult) * n if S else prem * n
                    maint += r; init += r; why.append(f"naked short {n:g} {K:g} {'call' if p['right'] == 'C' else 'put'}: premium + 20%/10% rule ${r:,.0f}"); n = 0
            for l, left in longs:
                if left > 0: why.append(f"long {left:g} {l['strike']:g} {'call' if l['right'] == 'C' else 'put'}: paid in full, no loan value")
        out.append({"und": sym, "spot": S, "gross": sum(abs(p.get("market_value") or 0) for p in ps), "maint": round(maint, 2),
                    "regt_init": round(init, 2), "why": why, "lines": len(ps)})
    return out


FUT_RATES = BASE / "backtest" / "fut_maint_rates.json"            # IBKR's published per-contract futures margins (browser read, Brad 2026-10-26)
EXCH_PREF = ["CBOT", "CME", "COMEX", "NYMEX", "NYBOT", "ICEUS", "CFE", "HKFE", "EUREX", "ICEEU", "ICEEUSOFT", "IPE", "SGX", "OSE.JPN", "MONEP"]


def _fx(ccy):
    """USD per unit of a futures currency (Yahoo spot; None when unavailable - the row then stays in its own currency, outside the totals)"""
    if ccy in (None, "", "USD"): return 1.0
    try:
        import urllib.request
        r = urllib.request.urlopen(urllib.request.Request(f"https://query1.finance.yahoo.com/v8/finance/chart/{ccy}USD=X?range=5d&interval=1d",
                                                          headers={"User-Agent": "Mozilla/5.0"}), timeout=10)
        return float(json.loads(r.read())["chart"]["result"][0]["meta"]["regularMarketPrice"])
    except Exception: return None


def futures_rows(positions):
    """FUTURES at IBKR's published OVERNIGHT MAINTENANCE rate per contract (short rate for shorts) - the same under Reg T and Portfolio
    Margin, because futures are margined on exchange SPAN / IBKR house rates in the commodities segment either way. Futures OPTIONS have
    no per-contract rate (SPAN scans them with the underlying), so they are listed and left to the residual vs IBKR's segment total."""
    R = (jl(FUT_RATES, {}) or {}); rates = R.get("rates", {})
    by_cls = {}
    for k, v in rates.items(): by_cls.setdefault(v["class"], []).append(v)
    out, fx_cache = [], {}
    for p in positions:
        if p["sec_type"] not in ("FUT", "FOP"): continue
        sym = p["symbol"]; q = p["qty"] or 0
        if p["sec_type"] == "FOP":
            out.append({"und": f'{p.get("local_symbol") or sym}', "fut": True, "gross": abs(p.get("market_value") or 0), "maint": None, "regt_init": None,
                        "pm_req": None, "pm_range": "SPAN (scan)", "why": [f'{"short" if q < 0 else "long"} {abs(q):g} futures option on {sym}: SPAN-scanned with its '
                        f'underlying - no published per-contract rate; inside the residual vs IBKR\'s commodities-segment total'], "lines": 1}); continue
        cand = sorted(by_cls.get(sym, []), key=lambda v: EXCH_PREF.index(v["exchange"]) if v["exchange"] in EXCH_PREF else 99)
        if not cand:
            out.append({"und": p.get("local_symbol") or sym, "fut": True, "gross": abs(p.get("market_value") or 0), "maint": None, "regt_init": None,
                        "pm_req": None, "pm_range": "-", "why": [f"{sym}: not in IBKR's published table ({R.get('asof', 'no file')})"], "lines": 1}); continue
        v = cand[0]; ccy = v["currency"]
        if ccy not in fx_cache: fx_cache[ccy] = _fx(ccy)
        fx = fx_cache[ccy]
        m_u = v["short_overnight_maint"] if q < 0 and v.get("short_overnight_maint") else v["overnight_maint"]
        i_u = v["short_overnight_init"] if q < 0 and v.get("short_overnight_init") else v["overnight_init"]
        m = abs(q) * m_u * (fx or 0) if fx else None; i = abs(q) * i_u * (fx or 0) if fx else None
        note = f' ({ccy} {m_u:,.0f} x {fx:.4f})' if ccy != "USD" and fx else (f" ({ccy} - no FX rate, outside the totals)" if not fx else "")
        out.append({"und": p.get("local_symbol") or sym, "fut": True, "gross": abs(p.get("market_value") or 0),
                    "maint": round(m, 2) if m is not None else None, "regt_init": round(i, 2) if i is not None else None,
                    "pm_req": round(m, 2) if m is not None else None, "pm_range": f'SPAN {v["exchange"]}',
                    "why": [f'{"short" if q < 0 else "long"} {abs(q):g} {v["exchange"]} {sym} at IBKR overnight maint ${m_u:,.0f} / init ${i_u:,.0f} per contract{note}'],
                    "lines": 1})
    return out, R.get("asof")


def build():
    A = jl(LIVE / "account.json", {}) or {}; P = (jl(LIVE / "positions.json", {}) or {}).get("positions", [])
    PM = jl(LIVE / "desk" / "pm_margin.json", {}) or {}
    s = A.get("summary") or {}; seg = A.get("segments") or {}; sec, com, flags = seg.get("S", {}), seg.get("C", {}), seg.get("flags", {})
    g = lambda k, d=None: s.get(k, A.get({"NetLiquidation": "nlv", "MaintMarginReq": "maint_margin", "InitMarginReq": "init_margin",
                                          "ExcessLiquidity": "excess_liquidity", "BuyingPower": "buying_power", "TotalCashValue": "cash",
                                          "GrossPositionValue": "gross_position_value"}.get(k, "_"), d))
    nlv = g("NetLiquidation") or 0
    rows = rule_based(P)
    pm_cls = {c["und"]: c for c in PM.get("classes", [])}
    for r in rows:
        c = pm_cls.get(r["und"]) or {}
        r["pm_req"] = c.get("req"); r["pm_range"] = c.get("range"); r["pm_group"] = c.get("group")
    rb_m = sum(r["maint"] for r in rows); rb_i = sum(r["regt_init"] for r in rows)
    frows, fut_asof = futures_rows(P)
    f_m = sum(r["maint"] or 0 for r in frows); f_i = sum(r["regt_init"] or 0 for r in frows)
    ib_m, ib_i = g("MaintMarginReq") or 0, g("InitMarginReq") or 0
    # the PM model's SECURITIES leg, None when it could not price the book (never $0): its total also carries the commodities segment, which IBKR's securities figure does not
    pm_t = PM.get("tot") or {}; pm_m, pm_i = pm_t.get("sec_maint"), pm_t.get("sec_init")
    # REGIME: IBKR's maintenance vs each reconstruction
    # the regime test compares SECURITIES margin only: futures sit in the commodities segment on SPAN under either regime
    # (2026-10-26: KE / CT / ZW / ZB futures + a GC option added $50k of -C margin and the total no longer matched either rebuild)
    ib_ms = sec.get("MaintMarginReq", ib_m); fut_m, fut_i = com.get("MaintMarginReq") or 0, com.get("InitMarginReq") or 0
    gap_rb = (ib_ms - rb_m) / ib_ms * 100 if ib_ms else None; gap_pm = (ib_ms - pm_m) / ib_ms * 100 if ib_ms and pm_m is not None else None
    regime = regime_of(gap_rb, gap_pm)
    elv_s = sec.get("EquityWithLoanValue") or g("EquityWithLoanValue") or 0
    el_c = com.get("ExcessLiquidity") or 0
    sma = g("SMA") or 0
    af_s = sec.get("AvailableFunds") or g("AvailableFunds") or 0
    af_pm = elv_s - pm_i if pm_i is not None else None; el_pm = elv_s - pm_m + el_c if pm_m is not None else None
    short_mv = sum(abs(p.get("market_value") or 0) for p in P if p["sec_type"] == "STK" and p["qty"] < 0)
    long_mv = sum(abs(p.get("market_value") or 0) for p in P if p["sec_type"] == "STK" and p["qty"] > 0)
    opt_mv = sum(p.get("market_value") or 0 for p in P if p["sec_type"] in ("OPT", "FOP"))
    settled = {}
    for part in str(flags.get("SettledCashByDate", "")).split(";"):
        if ":" in part:
            d, v = part.split(":", 1)
            try: settled[f"{d[:4]}-{d[4:6]}-{d[6:]}"] = float(v)
            except Exception: pass
    cap_now = {"intraday_bp": g("BuyingPower"), "intraday_x": round((g("BuyingPower") or 0) / af_s, 2) if af_s else None,
               "overnight_stock": round(2 * sma, 0), "overnight_premium": round(min(sma, af_s), 0), "sma": sma, "avail_funds": af_s,
               "excess_liq": g("ExcessLiquidity")}
    ib_is = sec.get("InitMarginReq", ib_i)
    cap_pm = {"avail_funds": round(af_pm, 0) if af_pm is not None else None, "excess_liq": round(el_pm, 0) if el_pm is not None else None,
              "freed": round(ib_is - pm_i, 0) if pm_i is not None else None,
              "by_type": [{"type": t, "maint_rate": r, "init_rate": round(r * PM_INIT_X, 4), "capacity": round(af_pm / (r * PM_INIT_X), 0) if af_pm is not None else None} for t, r in PM_RATE.items()],
              "single_name_ceiling": round(af_pm / (CONC * PM_INIT_X), 0) if af_pm is not None else None}
    rec = {"asof": A.get("checked"), "account": A.get("account"), "regime": regime,
           "ibkr": {"nlv": nlv, "nlv_s": sec.get("NetLiquidation"), "nlv_c": com.get("NetLiquidation"), "cash": g("TotalCashValue"),
                    "cash_s": sec.get("TotalCashValue"), "cash_c": com.get("TotalCashValue"), "settled": settled, "accrued": g("AccruedCash"),
                    "elv": g("EquityWithLoanValue"), "elv_s": elv_s, "regt_equity": g("RegTEquity"), "prev_elv": g("PreviousDayEquityWithLoanValue"),
                    "gross": g("GrossPositionValue"), "maint": ib_m, "init": ib_i, "maint_s": ib_ms, "fut_maint": fut_m, "fut_init": fut_i, "regt_margin": g("RegTMargin"), "sma": sma,
                    "avail": g("AvailableFunds"), "avail_s": af_s, "avail_c": com.get("AvailableFunds"), "excess": g("ExcessLiquidity"),
                    "excess_c": el_c, "bp": g("BuyingPower"), "cushion": g("Cushion"), "leverage_s": sec.get("Leverage"),
                    "whatif_pm": flags.get("WhatIfPMEnabled"), "trading_type": flags.get("TradingType-S"), "day_trading": flags.get("DayTradingStatus-S")},
           "book": {"long_stock": round(long_mv, 2), "short_stock": round(short_mv, 2), "options_net": round(opt_mv, 2),
                    "debit_balance": round(min(0.0, g("TotalCashValue") or 0), 2)},
           "rule_based": {"maint": round(rb_m, 0), "regt_init": round(rb_i, 0), "gap_vs_ibkr_pct": round(gap_rb, 1) if gap_rb is not None else None},
           "pm": {"maint": pm_m, "init": pm_i, "tims": pm_t.get("sec_tims"), "conc": pm_t.get("conc"), "conc_top": pm_t.get("conc_top"),
                  "gap_vs_ibkr_pct": round(gap_pm, 1) if gap_pm is not None else None, "asof": PM.get("asof"),
                  "status": PM.get("status"), "not_stressed": PM.get("not_stressed") or []},
           "rows": sorted(rows, key=lambda r: -r["maint"]), "cap_now": cap_now, "cap_pm": cap_pm,
           # FUTURES at IBKR's published maintenance rates (same under Reg T and PM); residual = IBKR's commodities-segment margin minus the
           # outright rates = futures-option SPAN charges and SPAN spread credits (e.g. KE/ZW inter-commodity)
           "futures": {"rows": sorted(frows, key=lambda r: -(r["maint"] or 0)), "maint": round(f_m, 0), "init": round(f_i, 0), "rates_asof": fut_asof,
                       "ibkr_maint": fut_m, "ibkr_init": fut_i, "residual_maint": round(fut_m - f_m, 0), "residual_init": round(fut_i - f_i, 0)},
           "totals": {"rule_based_maint": round(rb_m + f_m, 0), "regt_init": round(rb_i + f_i, 0), "pm_maint": pm_t.get("maint"),
                      "pm_init": pm_t.get("init"), "ibkr_maint": ib_m, "ibkr_init": ib_i}}
    OUT.write_text(json.dumps(rec, indent=1, default=str), encoding="utf-8")
    return rec


def _m(x, d=0): return "-" if x is None else f"${x:,.{d}f}"


def html(rec=None):
    R = rec or jl(OUT) or build(); I = R["ibkr"]; pm = R["pm"]; rb = R["rule_based"]; cn = R["cap_now"]; cp = R["cap_pm"]
    st = lambda k, v, sub="": f'<div class="hstat"><span class="s">{k}</span><span class="v">{v}</span><span class="s">{sub}</span></div>'
    reg_col = "#3fb68b" if R["regime"].startswith("PORTFOLIO") else "#d4a24e"
    sett = " &middot; ".join(f"{d}: {_m(v)}" for d, v in sorted(I["settled"].items())) or "-"
    rows = "".join(
        f'<tr><td><b>{r["und"]}</b></td><td class="r">{_m(r["gross"])}</td><td class="r">{_m(r["maint"])}</td><td class="r">{_m(r["regt_init"])}</td>'
        f'<td class="r">{_m(r["pm_req"])}</td><td class="r">{r.get("pm_range") or "-"}</td>'
        f'<td class="r" style="color:#3fb68b">{_m((r["maint"] - r["pm_req"]) if r.get("pm_req") is not None else None)}</td>'
        f'<td style="font-size:11px;color:var(--muted);white-space:normal;min-width:260px;text-align:left">{"; ".join(r["why"])}</td></tr>' for r in R["rows"])
    F = R.get("futures") or {}; T = R.get("totals") or {}; fut_block = ""
    if F.get("rows"):
        frows = "".join(
            f'<tr><td><b>{r["und"]}</b></td><td class="r">{_m(r["gross"])}</td><td class="r">{_m(r["maint"])}</td><td class="r">{_m(r["regt_init"])}</td>'
            f'<td class="r">{_m(r["pm_req"])}</td><td class="r">{r.get("pm_range") or "-"}</td><td class="r">{"$0" if r.get("maint") is not None else "-"}</td>'
            f'<td style="font-size:11px;color:var(--muted);white-space:normal;min-width:260px;text-align:left">{"; ".join(r["why"])}</td></tr>' for r in F["rows"])
        fut_block = (f'<tr><td colspan="8" style="padding-top:10px"><b>Futures - IBKR overnight maintenance rate per contract</b> <span style="font-size:11px;color:var(--muted)">'
                     f'(the same under Reg T and Portfolio Margin: futures are margined on exchange SPAN / IBKR house rates in the commodities segment; the '
                     f'"Reg T initial" column holds the futures overnight INITIAL; rates read from IBKR&#39;s published table {F.get("rates_asof")})</span></td></tr>' + frows +
                     f'<tr><td>Residual vs IBKR</td><td></td><td class="r">{_m(F.get("residual_maint"))}</td><td class="r">{_m(F.get("residual_init"))}</td>'
                     f'<td class="r">{_m(F.get("residual_maint"))}</td><td></td><td></td><td style="font-size:11px;color:var(--muted);white-space:normal;text-align:left">'
                     f'IBKR commodities segment {_m(F.get("ibkr_maint"))} maint / {_m(F.get("ibkr_init"))} init minus the outright rates above = futures-option '
                     f'SPAN charges plus SPAN spread credits (negative = credits, e.g. a KE/ZW inter-commodity spread)</td></tr>'
                     f'<tr><td><b>Futures subtotal</b></td><td></td><td class="r"><b>{_m(F.get("ibkr_maint"))}</b></td><td class="r"><b>{_m(F.get("ibkr_init"))}</b></td>'
                     f'<td class="r"><b>{_m(F.get("ibkr_maint"))}</b></td><td></td><td class="r"><b>$0</b></td><td style="font-size:11px;text-align:left">outright rates {_m(F.get("maint"))} maint / {_m(F.get("init"))} init + residual</td></tr>'
                     f'<tr><td><b>ACCOUNT TOTAL</b></td><td></td><td class="r"><b>{_m(rb["maint"] + (F.get("ibkr_maint") or 0))}</b></td><td class="r"><b>{_m(rb["regt_init"] + (F.get("ibkr_init") or 0))}</b></td>'
                     f'<td class="r"><b>{_m(pm["maint"] + (F.get("ibkr_maint") or 0) if pm["maint"] is not None else None)}</b></td><td></td><td class="r" style="color:#3fb68b"><b>{_m(rb["maint"] - pm["maint"] if pm["maint"] is not None else None)}</b></td>'
                     f'<td style="font-size:11px;white-space:normal;text-align:left">IBKR actual (both segments): maint {_m(I["maint"])} / init {_m(I["init"])}</td></tr>')
    pm_gap = f'({pm["gap_vs_ibkr_pct"]:+.1f}% below IBKR)' if pm.get("gap_vs_ibkr_pct") is not None else "(not priced)"
    rb_gap = f'({rb["gap_vs_ibkr_pct"]:+.1f}%)' if rb.get("gap_vs_ibkr_pct") is not None else ""
    ns = pm.get("not_stressed") or []
    pm_warn = (f'<div class="d" style="font-size:11.5px;margin-bottom:10px;color:#f85149"><b>The Portfolio Margin model could not price {len(ns)} position(s), so it reports no figure:</b> '
               + "; ".join(f'{x["sym"]}: {x["why"]}' for x in ns) + '</div>') if ns else ""
    cap_rows = "".join(f'<tr><td>{c["type"]}</td><td class="r">{c["maint_rate"] * 100:.0f}% / {c["init_rate"] * 100:.1f}%</td><td class="r">{_m(c["capacity"])}</td></tr>' for c in cp["by_type"])
    return f'''<div class="panel" style="margin:12px 0;padding:14px 16px;background:var(--panel);border:1px solid var(--line);border-radius:12px">
<style>.bpcap td{{white-space:normal}}.bpcap td.r{{white-space:nowrap}}.bpcap table{{table-layout:auto}}</style><h3 style="margin:0 0 4px">Buying power &amp; margin regime <span style="font-size:12px;font-weight:700;color:{reg_col};margin-left:8px">IBKR is margining this account on: {R["regime"]}</span></h3>
<div class="d" style="font-size:11.5px;margin-bottom:10px">Account {R["account"]} &middot; IBKR sync {R["asof"]} &middot; PM model {pm["asof"]}. IBKR's securities maintenance {_m(I.get("maint_s", I["maint"]))} (plus futures on SPAN {_m(I.get("fut_maint"))} maint / {_m(I.get("fut_init"))} initial in the commodities segment) vs
the rule-based (Reg T) rebuild {_m(rb["maint"])} {rb_gap} and the Portfolio Margin model's securities {_m(pm["maint"])} {pm_gap}. The regime is inferred from those two gaps: IBKR does not report the margin type over the API.
IBKR flags WhatIfPMEnabled = {I["whatif_pm"]}; trading permissions {I["trading_type"]}.</div>{pm_warn}
<div style="display:flex;flex-wrap:wrap;gap:22px;margin-bottom:12px">
{st("Net liquidation", _m(I["nlv"]), f'securities {_m(I["nlv_s"])} &middot; commodities {_m(I["nlv_c"])}')}
{st("Cash", _m(I["cash"]), f'incl. {_m(R["book"]["short_stock"])} short-sale proceeds &middot; debit balance {_m(abs(R["book"]["debit_balance"]))}')}
{st("Equity with loan value", _m(I["elv"]), f'securities {_m(I["elv_s"])} (excludes option values)')}
{st("Maint / init margin (IBKR)", f'{_m(I["maint"])} / {_m(I["init"])}', f'{I["maint"] / I["nlv"] * 100:.1f}% of NLV' if I["nlv"] else "")}
{st("Reg T initial (overnight test)", _m(I["regt_margin"]), f'SMA {_m(I["sma"])}')}
{st("Excess liquidity", _m(I["excess"]), f'cushion {I["cushion"] * 100:.1f}% &middot; commodities {_m(I["excess_c"])}' if I["cushion"] else "")}
{st("IBKR buying power", _m(I["bp"]), f'{cn["intraday_x"]}x securities available funds (intraday)')}
</div>
<div class="d" style="font-size:11.5px;margin:-4px 0 10px">Settled cash by date: {sett}. Long stock {_m(R["book"]["long_stock"])} is fully paid (no margin loan, no debit interest);
the short-sale proceeds sit in cash as collateral for the {_m(R["book"]["short_stock"])} of shorts. Options net {_m(R["book"]["options_net"])}.</div>
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px;margin-bottom:12px" class="bpcap">
<div><b>Capacity today ({R["regime"]})</b><table class="t" style="width:100%;font-size:12px;margin-top:4px">
<tr><td>Intraday marginable stock (IBKR buying power)</td><td class="r">{_m(cn["intraday_bp"])}</td></tr>
<tr><td>Held overnight: new marginable stock, long or short (2 x SMA at 50% Reg T)</td><td class="r">{_m(cn["overnight_stock"])}</td></tr>
<tr><td>Option premium / anything paid in full (min of SMA, available funds)</td><td class="r">{_m(cn["overnight_premium"])}</td></tr>
<tr><td>Loss the book can take before a maintenance call (excess liquidity)</td><td class="r">{_m(cn["excess_liq"])}</td></tr></table></div>
<div><b>Capacity on Portfolio Margin (model)</b><table class="t" style="width:100%;font-size:12px;margin-top:4px">
<tr><td>Available funds (securities ELV - PM initial {_m(pm["init"])})</td><td class="r">{_m(cp["avail_funds"])}</td></tr>
<tr><td>Freed vs today's IBKR initial</td><td class="r" style="color:#3fb68b">{_m(cp["freed"])}</td></tr>
{cap_rows}
<tr><td>Single-name ceiling (concentration test, 30% move x 110%)</td><td class="r">{_m(cp["single_name_ceiling"])}</td></tr></table></div></div>
<b>Why: requirement by underlying</b>
<div style="overflow-x:auto"><table class="t" style="width:100%;font-size:12px;margin-top:4px"><tr><th>Underlying</th><th class="r">Gross</th><th class="r">Rule-based maint</th>
<th class="r">Reg T initial</th><th class="r">PM (TIMS)</th><th class="r">PM range</th><th class="r">PM saves</th><th style="text-align:left">How the rule-based figure is built</th></tr>{rows}
<tr><td><b>Securities subtotal</b></td><td></td><td class="r"><b>{_m(rb["maint"])}</b></td><td class="r"><b>{_m(rb["regt_init"])}</b></td><td class="r"><b>{_m(pm["tims"])}</b></td><td></td>
<td class="r" style="color:#3fb68b"><b>{_m(rb["maint"] - pm["tims"] if pm["tims"] is not None else None)}</b></td><td style="font-size:11px;white-space:normal;min-width:260px;text-align:left">IBKR securities segment: maint {_m(I.get("maint_s", I["maint"]))}, Reg T initial {_m(I["regt_margin"])}. PM concentration
test {_m(pm["conc"])} on {", ".join(pm["conc_top"] or [])} (binds only if above TIMS); PM initial = 110% of maintenance.</td></tr>{fut_block}</table></div>
<div class="d" style="font-size:11px;margin-top:8px">Rule-based rates are IBKR's published Reg T / house strategy rules; IBKR adds house surcharges on some volatile names, so a gap of a few
percent is expected. The PM column is our TIMS model (pm_margin.py) - IBKR's own PM figure becomes visible once the account is on Portfolio Margin. Desk limits
(7% NAV per trade, TEF 10% single asset) bind long before any of these capacities.</div></div>'''


if __name__ == "__main__":
    r = build()
    print(f"buying_power: regime {r['regime']} | IBKR securities maint {r['ibkr']['maint_s']:,.0f} (total {r['ibkr']['maint']:,.0f}) vs rule-based {r['rule_based']['maint']:,.0f} "
          f"({r['rule_based']['gap_vs_ibkr_pct']}%) vs PM securities {r['pm']['maint'] if r['pm']['maint'] is not None else 'not priced'} ({r['pm']['gap_vs_ibkr_pct']}%) | PM available funds {r['cap_pm']['avail_funds']}")
