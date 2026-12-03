"""risk_nav.py -> live/desk/risk_nav.json : the data behind the terminal's RISK NAVIGATION tab (Brad 2026-12-02: "IBKR released a tremendous Risk tool under the
Risk Navigator section. Can we mimic the exact structure of this for our connector and account under a totally separate and new tab entitled Risk Navigation?").

The page (risk_nav_view.py) follows the layout of IBKR's TWS Risk Navigator as documented in IBKR's own guide (ibkrguides.com/traderworkstation: risk-dashboard,
risk-nav-reports, risk-nav-menus, scenario-analysis, portfolio-beta-weighting): Risk Dashboard on top (Net Liquidation, P&L, Maintenance Margin, Initial Margin,
VAR, Expected Shortfall, Average Beta, Portfolio Beta), product tabs, the report viewer with drill-down, the Portfolio Relative P&L graph, the custom scenario
editor, beta weighting and the Settings / Metrics menus. The NUMBERS are ours, not IBKR's:
  - positions, marks, underlying prices, NLV and IBKR's margin come from the read-only sync (live/positions.json, live/account.json);
  - option Greeks = Black-Scholes (equity options, r = 4%, no dividends, European) or Black-76 (futures options) on an implied vol solved from IBKR's mark;
    IBKR's own model Greeks are NOT pulled (the sync does not request option computation ticks);
  - betas / correlations = equal-weighted daily returns over the last two years vs the reference index (IBKR's stated default method), IBKR bar store;
  - VAR / Expected Shortfall = historical simulation, FULL revaluation of every position on each of the last 504 daily moves of its underlying, 1-day horizon
    (one day of time decay, implied vols held), confidence 95 / 99 / 99.5%. IBKR does not publish its VAR method in the pages we read.
  - P&L for Day per position = the trade's own daily mark record (pnl_history.json), the same figure the Cockpit uses; the dashboard P&L = book_numbers Today.
NEVER A FALSE TOTAL: a position with no usable price, history or vol is listed in `warnings` with the reason (the page's warning icon) - what is left out is said.
Nothing here places, stages or changes an order. Runs in pnl15.ps1 after pm_margin.py; reads files only (no TWS connection).
"""
import json, math
from datetime import datetime, date
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent
LIVE = BASE / "live"; DESK = LIVE / "desk"
OUT = DESK / "risk_nav.json"
META = DESK / "risk_nav_meta.json"                       # sector / industry / country per underlying (cached; yfinance looked up once per new name)
STORE = BASE / "cache" / "ibkr_bars"; FUTH = BASE / "web" / "data" / "ibkr_hist"; VXP = BASE / "data" / "vix_futures" / "vx_panel.parquet"
R = 0.04; NSCEN = 504; MIN_HIST = 60
REFS = {"SPX": "^GSPC", "NDX": "^NDX", "RUT": "^RUT"}

EQ_INDEX_FUT = {"ES", "MES", "NQ", "MNQ", "RTY", "M2K", "YM", "MYM", "N225M", "N225", "HSI", "MHI", "NKD", "FDAX", "FESX"}
VOL_ROOTS = {"VIX", "VX", "VXM"}
FX_ROOTS = {"6A", "6B", "6C", "6E", "6J", "6S", "6N", "6M", "M6E", "M6A", "M6B"}
RATE_ROOTS = {"ZB", "ZN", "ZF", "ZT", "UB", "TN", "GBL", "GBM", "GBS", "GBX", "FGBL", "FGBM", "FGBS", "R", "Z3N", "SR3"}
FUT_META = {   # root -> (name, sector, industry, country)
    "NQ": ("Nasdaq-100 futures", "Equity index", "US large cap growth", "United States"), "ES": ("S&P 500 futures", "Equity index", "US large cap", "United States"),
    "RTY": ("Russell 2000 futures", "Equity index", "US small cap", "United States"), "YM": ("Dow futures", "Equity index", "US large cap", "United States"),
    "ZS": ("Soybean futures", "Commodities", "Agriculture / grains", "United States"), "ZC": ("Corn futures", "Commodities", "Agriculture / grains", "United States"),
    "ZW": ("Wheat futures", "Commodities", "Agriculture / grains", "United States"), "KE": ("KC wheat futures", "Commodities", "Agriculture / grains", "United States"),
    "ZL": ("Soybean oil futures", "Commodities", "Agriculture / grains", "United States"), "ZM": ("Soybean meal futures", "Commodities", "Agriculture / grains", "United States"),
    "CL": ("Crude oil futures", "Commodities", "Energy", "United States"), "HO": ("Heating oil futures", "Commodities", "Energy", "United States"),
    "RB": ("RBOB gasoline futures", "Commodities", "Energy", "United States"), "NG": ("Natural gas futures", "Commodities", "Energy", "United States"),
    "GC": ("Gold futures", "Commodities", "Metals", "United States"), "SI": ("Silver futures", "Commodities", "Metals", "United States"),
    "HG": ("Copper futures", "Commodities", "Metals", "United States"), "PL": ("Platinum futures", "Commodities", "Metals", "United States"),
    "VIX": ("VIX futures", "Volatility", "Equity volatility", "United States"),
    "ZB": ("30Y Treasury bond futures", "Rates", "US Treasuries", "United States"), "ZN": ("10Y Treasury note futures", "Rates", "US Treasuries", "United States"),
    "ZF": ("5Y Treasury note futures", "Rates", "US Treasuries", "United States"), "ZT": ("2Y Treasury note futures", "Rates", "US Treasuries", "United States"),
}
# micro / mini contracts track the same index or commodity as the full-size root: history, beta and sector come from the root
FUT_ALIAS = {"MNQ": "NQ", "MES": "ES", "M2K": "RTY", "MYM": "YM", "MGC": "GC", "SIL": "SI", "MCL": "CL", "QM": "CL", "MNG": "NG", "M6E": "6E", "M6A": "6A", "M6B": "6B",
             "XC": "ZC", "XW": "ZW", "XK": "ZS", "YK": "ZS", "VXM": "VIX"}
ETF_COUNTRY = {"FXI": "China", "MCHI": "China", "KWEB": "China", "EEM": "Emerging markets", "VWO": "Emerging markets", "EWJ": "Japan", "EWZ": "Brazil",
               "INDA": "India", "EWG": "Germany", "EFA": "Developed ex-US", "VEA": "Developed ex-US", "EWY": "South Korea", "EWT": "Taiwan"}


def jl(p, d=None):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception: return d


# ───────────────────────── pricing (mirrored in the page's JS) ─────────────────────────
def ncdf(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))
def npdf(x): return math.exp(-x * x / 2) / math.sqrt(2 * math.pi)


def opt_px(model, S, K, T, v, right):
    if S <= 0: return 0.0
    if T <= 0 or v <= 0: return max(0.0, (S - K) if right == "C" else (K - S))
    sq = v * math.sqrt(T)
    if model == "b76":                                    # futures option: Black-76, discounted
        d1 = (math.log(S / K) + v * v / 2 * T) / sq; d2 = d1 - sq; df = math.exp(-R * T)
        return df * (S * ncdf(d1) - K * ncdf(d2)) if right == "C" else df * (K * ncdf(-d2) - S * ncdf(-d1))
    d1 = (math.log(S / K) + (R + v * v / 2) * T) / sq; d2 = d1 - sq
    return S * ncdf(d1) - K * math.exp(-R * T) * ncdf(d2) if right == "C" else K * math.exp(-R * T) * ncdf(-d2) - S * ncdf(-d1)


def unit_px(p, S, T=None, v=None):
    """price of ONE unit of the position's instrument (per share / per point) at underlying S"""
    if p["model"] in ("stk", "fut"): return S
    return opt_px(p["model"], S, p["K"], p["T"] if T is None else T, p["iv"] if v is None else v, p["right"])


def implied(model, S, K, T, mark, right):
    if not (S and K and T and T > 0 and mark and mark > 0): return None
    intrinsic = max(0.0, (S - K) if right == "C" else (K - S))
    if mark < intrinsic * (math.exp(-R * T) if model == "b76" else 1) - 1e-9: return None
    lo, hi = 0.005, 5.0
    f = lambda v: opt_px(model, S, K, T, v, right) - mark
    flo, fhi = f(lo), f(hi)
    if flo * fhi > 0: return None
    for _ in range(100):
        mid = (lo + hi) / 2; fm = f(mid)
        if flo * fm <= 0: hi = mid
        else: lo, flo = mid, fm
    return (lo + hi) / 2


def greeks(p):
    """per-UNIT greeks: delta (per 1 underlying point), gamma, vega (per 1 vol point), theta (per calendar day)"""
    if p["model"] in ("stk", "fut"): return 1.0, 0.0, 0.0, 0.0
    S, h = p["S"], max(p["S"] * 1e-4, 1e-6)
    up, mid, dn = unit_px(p, S + h), unit_px(p, S), unit_px(p, S - h)
    vega = (unit_px(p, S, v=p["iv"] + 0.005) - unit_px(p, S, v=max(1e-4, p["iv"] - 0.005))) / 1.0
    theta = unit_px(p, S, T=max(0.0, p["T"] - 1 / 365)) - mid
    return (up - dn) / (2 * h), (up - 2 * mid + dn) / (h * h), vega, theta


# ───────────────────────── price history ─────────────────────────
def hist_stock(sym):
    f = STORE / f"{sym}.pkl"
    if not f.exists(): return None
    try:
        df = pd.read_pickle(f)
        s = df["Close"].astype(float); s.index = pd.to_datetime(s.index).normalize()
        return s[~s.index.duplicated(keep="last")].dropna()
    except Exception: return None


def hist_fut(root):
    d = jl(FUTH / f"{root}=F.json")
    if not d or not d.get("d"): return None
    s = pd.Series(d["c"], index=pd.to_datetime(d["d"]), dtype=float)
    return s[~s.index.duplicated(keep="last")].dropna()


def ret_vx_front():
    """front-month VX settles, same contract day over day (no roll jumps) -> daily returns"""
    try: p = pd.read_parquet(VXP)
    except Exception: return None, None
    p = p[p["settle"] > 0].copy(); p["date"] = pd.to_datetime(p["date"]); p["expiry"] = pd.to_datetime(p["expiry"])
    p = p[p["expiry"] > p["date"]]
    piv = p.pivot_table(index="date", columns="contract", values="settle", aggfunc="last").sort_index()
    front = p.sort_values(["date", "expiry"]).groupby("date")["contract"].first()
    out = {}
    dates = list(piv.index)
    for i in range(1, len(dates)):
        c = front.get(dates[i - 1])
        a, b = piv.at[dates[i - 1], c] if c in piv else np.nan, piv.at[dates[i], c] if c in piv else np.nan
        if pd.notna(a) and pd.notna(b) and a > 0: out[dates[i]] = b / a - 1
    return pd.Series(out, dtype=float), str(p["date"].max().date())


# ───────────────────────── build ─────────────────────────
def main():
    posf = jl(LIVE / "positions.json", {}); acc = jl(LIVE / "account.json", {}); pm = jl(DESK / "pm_margin.json", {})
    opos = jl(DESK / "option_positions.json", []); ph = (jl(DESK / "pnl_history.json", {}) or {}).get("trades", {})
    meta = jl(META, {}) or {}
    warnings, notes = [], []
    id_of = {int(p["con_id"]): p["id"] for p in opos if not p.get("closed") and p.get("con_id")}
    fx = (acc.get("fx") or {})

    # reference index history (SPX = ^GSPC)
    ref_s = {k: hist_stock(v) for k, v in REFS.items()}
    spx = ref_s["SPX"]
    if spx is None or len(spx) < NSCEN + 1: raise SystemExit("no ^GSPC history in the IBKR bar store - Risk Navigation not built")
    sdates = spx.index[-(NSCEN + 1):]
    ref_ret = {k: (s.reindex(sdates).pct_change().iloc[1:] if s is not None else None) for k, s in ref_s.items()}

    rows, unds = [], {}
    stock_mark = {r["symbol"]: float(r["mark"]) for r in posf.get("positions", []) if r.get("sec_type") == "STK" and r.get("mark")}
    for r in posf.get("positions", []):
        st = r.get("sec_type"); sym = r.get("symbol"); q = float(r.get("qty") or 0)
        if not q: continue
        mult = float(r.get("multiplier") or 1) if st != "STK" else 1.0
        ccy = r.get("currency") or "USD"; fxu = 1.0 if ccy == "USD" else (fx.get(ccy) or {}).get("usd") if isinstance(fx.get(ccy), dict) else fx.get(ccy)
        root = "VIX" if sym in ("VIX", "VX") else sym
        tab = ("Volatility Products" if root in VOL_ROOTS else "FX" if root in FX_ROOTS else "Bonds" if root in RATE_ROOTS
               else "Equities" if st in ("STK", "OPT") or FUT_ALIAS.get(root, root) in EQ_INDEX_FUT else "Commodities")
        mark = r.get("mark"); mark = float(mark) if mark is not None else None
        pid = id_of.get(int(r["con_id"])) if r.get("con_id") else None
        exp = r.get("expiry"); T = None
        if exp:
            ed = datetime.strptime(exp, "%Y%m%d").replace(hour=16)
            T = max(0.0, (ed - datetime.now()).total_seconds() / (365 * 86400))
        p = {"id": pid, "con": r.get("con_id"), "sym": r.get("local_symbol") or sym, "und": root, "st": st, "tab": tab, "qty": q, "mult": mult,
             "px": mark, "avg": r.get("avg_cost"), "ccy": ccy, "fx": fxu, "exp": exp, "K": r.get("strike"), "right": r.get("right") if r.get("right") in ("C", "P") else None,
             "T": T, "stale": bool(r.get("mark_stale")), "first": r.get("first_fill"), "unreal_ibkr": None, "unreal_src": None}
        if fxu is None:
            warnings.append({"sym": p["sym"], "why": f"no USD rate for {ccy} - left out of every total"}); continue
        if mark is None:
            warnings.append({"sym": p["sym"], "why": "no IBKR mark - left out of every total"}); continue
        # underlying price
        if st == "STK": S, ssrc = mark, "position mark"
        elif st == "FUT": S, ssrc = mark, "position mark"
        elif r.get("und_price"): S, ssrc = float(r["und_price"]), r.get("und_src") or "IBKR"
        elif sym in stock_mark: S, ssrc = stock_mark[sym], "held stock's mark"
        else:
            h = hist_stock(sym); S, ssrc = (float(h.iloc[-1]), f"bar store close {h.index[-1].date()}") if h is not None else (None, None)
        if st == "FOP" and not r.get("und_price"):
            fm = [float(x["mark"]) for x in posf["positions"] if x.get("sec_type") == "FUT" and x.get("symbol") == sym and x.get("expiry") == exp and x.get("mark")]
            if fm: S, ssrc = fm[0], "same-month future's mark"
        if not S:
            warnings.append({"sym": p["sym"], "why": "no underlying price - left out of every total"}); continue
        p["S"] = S; p["S_src"] = ssrc
        p["model"] = "stk" if st == "STK" else "fut" if st == "FUT" else ("b76" if st == "FOP" else "bs")
        if p["model"] in ("bs", "b76"):
            iv = implied(p["model"], S, float(p["K"]), T, mark, p["right"])
            if iv is None:
                p["iv"], p["iv_src"] = None, "fallback"
            else: p["iv"], p["iv_src"] = iv, "implied from IBKR mark"
        # P&L for Day from the trade's own daily record
        dp = None; tr = ph.get(pid) if pid else None
        if tr and tr.get("days"):
            ks = sorted(tr["days"]); last = tr["days"][ks[-1]]
            dp = (last.get("pnl") or 0) - ((tr["days"][ks[-2]].get("pnl") or 0) if len(ks) > 1 else 0)
            p["pnl_day_d"] = ks[-1]
        p["pnl_day"] = dp
        p["pchg"] = (dp / (q * mult * fxu)) if (dp is not None and p.get("first") and p["first"] < (p.get("pnl_day_d") or "")) else None
        # IBKR's unrealized P&L; when the sync carried none, qty x (mark x multiplier - average cost) - the same formula reproduces IBKR's figure exactly where it has one
        if r.get("unrealized_pnl") is not None: p["unreal_ibkr"], p["unreal_src"] = r["unrealized_pnl"], "IBKR"
        elif r.get("avg_cost") is not None:
            p["unreal_ibkr"], p["unreal_src"] = q * (mark * mult - float(r["avg_cost"])) * fxu, "computed: qty x (mark x multiplier - average cost); IBKR sent none"
        rows.append(p)
        u = unds.setdefault(root, {"und": root, "tab": tab, "S": None, "S_src": None, "st": st})
        if st in ("STK", "FUT") or u["S"] is None: u["S"], u["S_src"] = S, ssrc

    # underlying history, beta, correlation, hist vol
    vx_ret, vx_last = (None, None)
    for k, u in unds.items():
        s, src = None, None
        if k in VOL_ROOTS:
            if vx_ret is None: vx_ret, vx_last = ret_vx_front()
            if vx_ret is not None:
                rr = vx_ret.reindex(sdates[1:]); src = f"CBOE VX front-month settles, same contract day to day (through {vx_last})"
                u["ret"] = rr; u["n_hist"] = int(rr.notna().sum())
            else: u["ret"] = None; u["n_hist"] = 0
        else:
            s = hist_fut(FUT_ALIAS.get(k, k)) if u["st"] in ("FUT", "FOP") else hist_stock(k)
            src = ("IBKR continuous futures (front month, roll-adjusted)" if u["st"] in ("FUT", "FOP") else "IBKR bar store (adjusted closes)") if s is not None else None
            u["ret"] = s.reindex(sdates).pct_change().iloc[1:] if s is not None else None
            u["n_hist"] = int(u["ret"].notna().sum()) if u["ret"] is not None else 0
            if s is not None and len(s) > 21: u["hv30"] = float(s.pct_change().iloc[-30:].std() * math.sqrt(252))
        if u.get("hv30") is None and u.get("ret") is not None and u["ret"].notna().sum() > 21:
            u["hv30"] = float(u["ret"].dropna().iloc[-30:].std() * math.sqrt(252))
        u["hist_src"] = src
        u["beta"], u["corr"] = {}, {}
        for rk, rr in ref_ret.items():
            if rr is None or u.get("ret") is None: continue
            j = pd.concat([u["ret"], rr], axis=1).dropna()
            if len(j) >= MIN_HIST and j.iloc[:, 1].var() > 0:
                u["beta"][rk] = float(np.cov(j.iloc[:, 0], j.iloc[:, 1])[0, 1] / j.iloc[:, 1].var())
                u["corr"][rk] = float(j.corr().iloc[0, 1])
        if u["n_hist"] < MIN_HIST:
            warnings.append({"sym": k, "why": f"only {u['n_hist']} sessions of history - beta set to 1.00 and its VAR moves are beta x SPX"})
            for rk in REFS: u["beta"].setdefault(rk, 1.0); u["corr"].setdefault(rk, None)
            u["beta_src"] = "default 1.00 (short history)"
        # fill gaps in the scenario returns with beta x SPX (counted, said)
        rr = u.get("ret"); spr = ref_ret["SPX"]
        filled = rr.isna().sum() if rr is not None else NSCEN
        rr = (rr if rr is not None else pd.Series(np.nan, index=spr.index)).copy()
        rr[rr.isna()] = spr[rr.isna()] * u["beta"].get("SPX", 1.0)
        u["ret_used"] = rr; u["filled"] = int(filled)
        if 0 < filled < NSCEN and u["n_hist"] >= MIN_HIST:
            notes.append(f"{k}: {filled} of {NSCEN} VAR days had no price - filled with beta x SPX")
        # meta
        m = meta.get(k)
        if FUT_ALIAS.get(k, k) in FUT_META or k in VOL_ROOTS:
            nm, sec, ind, ctry = FUT_META.get(FUT_ALIAS.get(k, k), (k, "Other", "Other", "United States"))
            m = {"name": ("Micro " + nm) if k in FUT_ALIAS else nm, "sector": sec, "industry": ind, "country": ctry}
        elif not m:
            m = {"name": k, "sector": "Unclassified", "industry": "Unclassified", "country": ETF_COUNTRY.get(k, "United States")}
            try:
                import yfinance as yf
                info = yf.Ticker(k).info or {}
                if info.get("quoteType") == "ETF":
                    m = {"name": info.get("shortName") or k, "sector": "ETF", "industry": info.get("category") or "ETF", "country": ETF_COUNTRY.get(k, "United States")}
                else:
                    m = {"name": info.get("shortName") or k, "sector": info.get("sector") or "Unclassified", "industry": info.get("industry") or "Unclassified",
                         "country": info.get("country") or "United States"}
                m["src"] = "yfinance profile"
            except Exception as e:
                m["src"] = f"not looked up ({type(e).__name__})"
            meta[k] = m
        u.update({"name": m["name"], "sector": m["sector"], "industry": m["industry"], "country": m["country"]})
    META.write_text(json.dumps(meta, indent=1), encoding="utf-8")

    # greeks + per-row figures; iv fallback = 30-day historical vol of the underlying
    for p in rows:
        u = unds[p["und"]]
        if p["model"] in ("bs", "b76") and p.get("iv") is None:
            p["iv"] = u.get("hv30") or 0.30; p["iv_src"] = "fallback: 30-day historical vol (mark not reachable)" if u.get("hv30") else "fallback: 30%"
            warnings.append({"sym": p["sym"], "why": f"IBKR mark {p['px']:g} not reachable by the model at underlying {p['S']:g} - vol set to {p['iv']*100:.0f}% (Greeks approximate)"})
        d, g, v, th = greeks(p)
        n = p["qty"] * p["mult"]                                  # units of underlying per 1.0 delta
        p["d1"], p["g1"], p["v1"], p["t1"] = d, g, v, th
        p["delta"] = d * n; p["gamma"] = g * n; p["vega"] = v * n * p["fx"]; p["theta"] = th * n * p["fx"]
        p["delta_usd"] = d * n * p["S"] * p["fx"]
        p["value"] = p["qty"] * p["mult"] * p["px"] * p["fx"]
        p["beta"] = u["beta"].get("SPX")

    # VAR: full revaluation per scenario, 1-day horizon, vols held
    def scen_pnl(include=None):
        tot = np.zeros(NSCEN); per = {}
        for p in rows:
            if include and p["sym"] not in include: continue
            rr = unds[p["und"]]["ret_used"].values
            n = p["qty"] * p["mult"] * p["fx"]
            base = unit_px(p, p["S"])
            if p["model"] in ("stk", "fut"): pl = n * p["S"] * rr
            else:
                T1 = max(0.0, p["T"] - 1 / 365)
                pl = np.array([n * (unit_px(p, p["S"] * (1 + x), T=T1) - base) for x in rr])
            tot += pl; per[p["und"]] = per.get(p["und"], 0) + pl
        return tot, per
    tot, per = scen_pnl()
    var, es = {}, {}
    for c in (95, 99, 99.5):
        q = np.percentile(tot, 100 - c); var[str(c)] = float(-q); es[str(c)] = float(-tot[tot <= q].mean())
    worst = np.argsort(tot)[:max(1, int(round(NSCEN * 0.01)))]

    ndx = lambda x: None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), 6)
    out = {
        "asof": datetime.now().strftime("%Y-%m-%d %H:%M"), "sync": posf.get("updated"), "account_id": acc.get("account"),
        "r": R, "nscen": NSCEN, "scen_dates": [str(d.date()) for d in sdates[1:]],
        "account": {"nlv": acc.get("nlv"), "maint": acc.get("maint_margin"), "init": acc.get("init_margin"), "excess": acc.get("excess_liquidity"),
                    "gross": acc.get("gross_position_value"), "cash": acc.get("cash"), "checked": acc.get("checked"), "connected": acc.get("connected"),
                    "segments": {k: {"maint": (v or {}).get("FullMaintMarginReq"), "init": (v or {}).get("FullInitMarginReq")} for k, v in (acc.get("segments") or {}).items()}},
        "pm": {"maint": (pm.get("tot") or {}).get("maint"), "init": (pm.get("tot") or {}).get("init"), "status": pm.get("status"), "asof": pm.get("asof")},
        "ref": {k: {"sym": REFS[k], "price": float(ref_s[k].iloc[-1]) if ref_s[k] is not None else None,
                    "ret": [ndx(x) for x in (ref_ret[k].values if ref_ret[k] is not None else [])]} for k in REFS},
        "und": {k: {kk: u.get(kk) for kk in ("und", "tab", "S", "S_src", "name", "sector", "industry", "country", "hv30", "beta", "corr", "n_hist", "hist_src", "filled", "beta_src")}
                | {"ret": [ndx(x) for x in u["ret_used"].values]} for k, u in unds.items()},
        "pos": [{k: v for k, v in p.items()} for p in rows],
        "py": {"var": var, "es": es, "delta_usd": sum(p["delta_usd"] for p in rows), "value": sum(p["value"] for p in rows),
               "worst_days": [str(sdates[1:][i].date()) for i in worst], "comp_var99": {k: float(-v[worst].mean()) for k, v in per.items()}},
        "warnings": warnings, "notes": notes,
    }
    try:
        import book_numbers as BN
        b = BN.compute(); out["bn"] = {"today": b.get("today"), "today_ref": b.get("today_ref"), "since": b.get("since")}
    except Exception as e:
        out["bn"] = {"err": str(e)}
    def clean(o):                                          # NaN / inf are not JSON: they become null (the page treats null as "not available")
        if isinstance(o, float): return o if math.isfinite(o) else None
        if isinstance(o, dict): return {k: clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)): return [clean(v) for v in o]
        if isinstance(o, (np.floating, np.integer)): return clean(o.item())
        return o
    OUT.write_text(json.dumps(clean(out), default=str, allow_nan=False), encoding="utf-8")
    print(f"risk_nav: {len(rows)} positions, {len(unds)} underlyings, VAR99 ${var['99']:,.0f} ES99 ${es['99']:,.0f}, delta$ {out['py']['delta_usd']:,.0f}, "
          f"{len(warnings)} warnings -> {OUT}")


if __name__ == "__main__":
    main()
