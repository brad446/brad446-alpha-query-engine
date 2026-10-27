"""
hyperscaler_credit.py — Hyperscaler Credit Lens (data builder for the Advisor "Credit Lens" tab)
==============================================================================================
Brad (2026-09-16), off a desk note: hyperscaler CDS widening is NOT a dealer-inventory story (bank
CDS sits flat ~40bp while banks are the biggest IG issuers) — the market is repricing a debt-financed
AI capex cycle: rising leverage, negative FCF, uncertain payback on depreciating assets.

Quoted single-name CDS lives on Bloomberg/Markit — not in any feed we have — so the lens is FOUR layers:
  1. REPORTED CDS ledger (manual): web/data/cds_levels.json, appended with cds_add.py from desk notes.
  2. EQUITY-IMPLIED credit (auto, daily): Merton distance-to-default per name off market cap, total debt
     and 60-day realized vol (5-year horizon, 40% recovery) → an implied spread in bp + a 1-year history.
     Mega-cap cushions make MSFT/GOOGL read ~0 — that is the point: their CDS widening is a capex-payback
     repricing, not solvency. ORCL is where equity already prices credit.
  3. FUNDAMENTALS (quarterly, auto): capex, operating CF, FCF, capex/OCF, total debt, cash, net debt,
     interest coverage — the "debt-financed capex" thesis as numbers over time.
  4. MARKET CONTEXT (auto): IG / HY credit proxies (LQD/IEF, HYG/IEF), bank equity RS (XLF/SPY) vs the
     hyperscaler equal-weight RS — the note's divergence — plus 30-day put skew per name (snapshot,
     accumulated into a history file so a track builds).
Composite: per-name "credit stress" z-score (implied spread vs own 1y, skew vs own history, capex/OCF).
Writes web/data/hyper_credit.json (+ hyper_credit_hist.json accumulator). Nightly, before advisor.py.
"""
import json, math, sys, warnings
from datetime import date
from pathlib import Path
from statistics import NormalDist
import numpy as np, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

WEB = Path(__file__).resolve().parent / "web"; D = WEB / "data"
NAMES = {"MSFT": "Microsoft", "AMZN": "Amazon", "GOOGL": "Alphabet", "META": "Meta", "ORCL": "Oracle"}
CTX = ["LQD", "IEF", "HYG", "XLF", "SPY"]
T_YR, RF, LGD, VOL_WIN = 5.0, 0.04, 0.60, 60
TODAY = date.today().isoformat()
N = NormalDist()


def _first(df, keys):
    if df is None or getattr(df, "empty", True): return None
    for k in keys:
        if k in df.index: return df.loc[k]
    return None


def merton(mcap, debt, vol_e):
    """(distance-to-default, implied spread bp) — 5y horizon, simple asset-vol mapping σA ≈ σE·E/A."""
    if not debt or debt <= 0 or not mcap or mcap <= 0 or not vol_e or vol_e <= 0: return None, 0.0
    A = mcap + debt; sa = vol_e * mcap / A
    dd = (math.log(A / debt) + (RF - 0.5 * sa ** 2) * T_YR) / (sa * math.sqrt(T_YR))
    pdf = N.cdf(-dd); sp = -math.log(max(1e-12, 1 - LGD * pdf)) / T_YR * 1e4
    return round(dd, 2), round(sp, 1)


def skew30(tk, spot):
    """30-day put skew: IV(90% put) − IV(ATM), vol points. Snapshot from the live chain."""
    try:
        exps = tk.options
        if not exps: return None
        exp = min(exps, key=lambda e: abs((pd.Timestamp(e) - pd.Timestamp.today()).days - 30))
        ch = tk.option_chain(exp)
        def iv_near(df, k):
            r = df.iloc[(df.strike - k).abs().argsort()[:1]]; v = float(r.impliedVolatility.iloc[0]); return v if 0 < v < 5 else None
        p90 = iv_near(ch.puts, spot * 0.90); atm = iv_near(ch.puts, spot)
        return round(100 * (p90 - atm), 1) if (p90 and atm) else None
    except Exception:
        return None


print("Hyperscaler Credit Lens: fetching prices...")
px = yf.download(list(NAMES) + CTX, period="15mo", interval="1d", progress=False, auto_adjust=True, group_by="ticker", threads=True)
def closes(t):
    s = px[t]["Close"] if isinstance(px.columns, pd.MultiIndex) else px["Close"]
    return s.dropna()

per, comp = {}, []
for t, nm in NAMES.items():
    tk = yf.Ticker(t); c = closes(t)
    try: shares = float(tk.fast_info.shares)
    except Exception: shares = float(tk.info.get("sharesOutstanding") or 0)
    qbs, qcf, qis = tk.quarterly_balance_sheet, tk.quarterly_cashflow, tk.quarterly_income_stmt
    debt_s = _first(qbs, ["Total Debt"]); cash_s = _first(qbs, ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"])
    capex_s = _first(qcf, ["Capital Expenditure"]); ocf_s = _first(qcf, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"]); fcf_s = _first(qcf, ["Free Cash Flow"])
    ebit_s = _first(qis, ["Operating Income", "EBIT"]); int_s = _first(qis, ["Interest Expense", "Interest Expense Non Operating"])
    # quarterly table (oldest → newest), $B
    qs = []
    if debt_s is not None:
        for dt_ in sorted(debt_s.index):
            def g(s):
                try: v = s.loc[dt_] if (s is not None and dt_ in s.index) else None; return round(float(v) / 1e9, 1) if v is not None and not pd.isna(v) else None
                except Exception: return None
            qs.append({"q": pd.Timestamp(dt_).strftime("%Y-%m"), "debt": g(debt_s), "cash": g(cash_s), "capex": (abs(g(capex_s)) if g(capex_s) is not None else None),
                       "ocf": g(ocf_s), "fcf": g(fcf_s)})
    def ttm(s):
        try: return float(s.dropna().iloc[:4].sum()) / 1e9
        except Exception: return None
    capex_ttm = abs(ttm(capex_s) or 0) if capex_s is not None else None; ocf_ttm = ttm(ocf_s); fcf_ttm = ttm(fcf_s)
    debt = float(debt_s.dropna().iloc[0]) / 1e9 if debt_s is not None else None
    cash = float(cash_s.dropna().iloc[0]) / 1e9 if cash_s is not None else None
    ebit_ttm = ttm(ebit_s); int_ttm = abs(ttm(int_s) or 0) if int_s is not None else None
    int_cov = round(ebit_ttm / int_ttm, 1) if (ebit_ttm and int_ttm) else None
    # daily implied-spread history (1y): mcap_t = shares × close_t, debt stepped by quarter, 60d realized vol
    lr = np.log(c).diff(); vol = lr.rolling(VOL_WIN).std() * math.sqrt(252)
    dstep = None
    if debt_s is not None:
        dstep = pd.Series({pd.Timestamp(k): float(v) / 1e9 for k, v in debt_s.dropna().items()}).sort_index()
    hist_d, hist_sp, hist_dd = [], [], []
    for dt_, close in c.tail(252).items():
        v = vol.get(dt_); mcap_t = shares * float(close) / 1e9
        dbt = float(dstep[dstep.index <= dt_].iloc[-1]) if (dstep is not None and (dstep.index <= dt_).any()) else (float(dstep.iloc[0]) if dstep is not None else None)
        dd_, sp_ = merton(mcap_t, dbt, float(v) if v is not None and not pd.isna(v) else None)
        hist_d.append(dt_.strftime("%Y-%m-%d")); hist_sp.append(sp_); hist_dd.append(dd_)
    spot = float(c.iloc[-1]); mcap = shares * spot / 1e9; vol60 = float(vol.iloc[-1]) if not pd.isna(vol.iloc[-1]) else None
    dd, sp = merton(mcap, debt, vol60)
    sk = skew30(tk, spot)
    per[t] = {"name": nm, "spot": round(spot, 2), "mcap": round(mcap), "debt": round(debt) if debt is not None else None,
              "cash": round(cash) if cash is not None else None, "net_debt": round(debt - cash) if (debt is not None and cash is not None) else None,
              "capex_ttm": round(capex_ttm) if capex_ttm is not None else None, "ocf_ttm": round(ocf_ttm) if ocf_ttm is not None else None,
              "fcf_ttm": round(fcf_ttm) if fcf_ttm is not None else None,
              "capex_ocf": round(capex_ttm / ocf_ttm, 2) if (capex_ttm is not None and ocf_ttm) else None,
              "int_cov": int_cov, "vol60": round(100 * vol60) if vol60 else None, "dd": dd, "spread_bp": sp, "skew": sk,
              "q": qs, "hist": {"d": hist_d, "spread": hist_sp, "dd": hist_dd}}
    print(f"  {t:5} mcap ${mcap:,.0f}B debt ${debt or 0:,.0f}B FCF ${fcf_ttm or 0:,.0f}B capex ${capex_ttm or 0:,.0f}B vol {100*(vol60 or 0):.0f}% DD {dd} spread {sp}bp skew {sk}")

# ── accumulate the daily snapshot (skew / spread / dd) so a track builds over time ──────────────
HF = D / "hyper_credit_hist.json"
hist = json.loads(HF.read_text(encoding="utf-8")) if HF.exists() else {}
hist[TODAY] = {t: {"skew": per[t]["skew"], "spread": per[t]["spread_bp"], "dd": per[t]["dd"]} for t in per}
HF.write_text(json.dumps(hist, separators=(",", ":")), encoding="utf-8")

# ── market context (1y, rebased 100): IG / HY proxies, bank RS, hyperscaler equal-weight RS ────────
def reb(s): s = s.dropna().tail(252); return [round(float(v) / float(s.iloc[0]) * 100, 2) for v in s], [i.strftime("%Y-%m-%d") for i in s.index]
ig, dts = reb(closes("LQD") / closes("IEF")); hy, _ = reb(closes("HYG") / closes("IEF")); banks, _ = reb(closes("XLF") / closes("SPY"))
hew = sum((closes(t) / closes(t).iloc[0]) for t in NAMES) / len(NAMES); hyper, _ = reb(hew / (closes("SPY") / closes("SPY").iloc[0]))
avg_sp = [round(float(np.mean([per[t]["hist"]["spread"][i] for t in per if i < len(per[t]["hist"]["spread"])])), 1) for i in range(min(len(per[t]["hist"]["spread"]) for t in per))]
ctx = {"d": dts, "ig": ig, "hy": hy, "banks_rs": banks, "hyper_rs": hyper, "hyper_spread_avg": avg_sp, "spread_d": per["ORCL"]["hist"]["d"]}

# ── composite credit stress per name (z vs own history where we have it) ────────────────────────
def z(v, arr):
    a = [x for x in arr if x is not None]
    if v is None or len(a) < 20: return 0.0
    sd = float(np.std(a)); return round((v - float(np.mean(a))) / sd, 2) if sd > 1e-9 else 0.0
sk_hist = {t: [hist[d].get(t, {}).get("skew") for d in sorted(hist)] for t in per}
for t, p in per.items():
    zs = z(p["spread_bp"], p["hist"]["spread"]); zk = z(p["skew"], sk_hist[t])
    zc = round(min(3.0, max(-3.0, ((p["capex_ocf"] or 0) - 0.5) / 0.25)), 2)    # capex at 50% of OCF = neutral, each +25pt = +1σ
    zf = 1.0 if (p["fcf_ttm"] is not None and p["fcf_ttm"] < 0) else 0.0
    stress = round((zs + zk + zc + zf) / 4, 2)
    p["stress"] = {"z_spread": zs, "z_skew": zk, "z_capex": zc, "fcf_neg": zf, "score": stress}
    comp.append({"tk": t, "name": p["name"], "score": stress})
comp.sort(key=lambda r: -r["score"])

# ── reported CDS ledger (manual) ───────────────────────────────────────────────────────────────
CF = D / "cds_levels.json"
cds = json.loads(CF.read_text(encoding="utf-8")) if CF.exists() else []
cds.sort(key=lambda r: (r.get("date", ""), r.get("name", "")))

tot_capex = sum(p["capex_ttm"] or 0 for p in per.values()); tot_fcf = sum(p["fcf_ttm"] or 0 for p in per.values()); tot_debt = sum(p["debt"] or 0 for p in per.values())
out = {"asof": TODAY, "names": list(NAMES), "per": per, "ctx": ctx, "composite": comp, "cds": cds,
       "totals": {"capex_ttm": round(tot_capex), "fcf_ttm": round(tot_fcf), "debt": round(tot_debt)},
       "method": {"horizon_yr": T_YR, "rf": RF, "lgd": LGD, "vol_win": VOL_WIN, "hist_days": len(hist)}}
(D / "hyper_credit.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
print(f"Saved: hyper_credit.json  ·  five-name ttm capex ${tot_capex:,.0f}B / FCF ${tot_fcf:,.0f}B / debt ${tot_debt:,.0f}B  ·  stress rank: " +
      ", ".join(f"{r['tk']} {r['score']:+.2f}" for r in comp) + f"  ·  reported CDS rows: {len(cds)}  ·  snapshot days: {len(hist)}")
