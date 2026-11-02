"""
macro_dials.py - data for the terminal's MACRO tab (Brad 2026-09-29: "what about our macro dials? Aussie v USD, Euro etc").
Runs in every P&L pass (pnl15.ps1 :15/:45 and hourly_update.ps1 :00/:30) -> web/data/macro_dials.json; macro_view.py renders it.

  FX      every pair of research_macro/fx_dollar_study.py, read in DOLLAR-DIRECTION terms with that study's own features
          (despiked Yahoo closes, today's live bar included): stretch vs the 200d in sd (the dial), 5d / 21d dollar move,
          the 21d move's trailing-3y percentile, 21/65-session extremes. Attached: the dollar-STRENGTH ideas passing today
          (fx_dollar_ideas.json) and the dollar-exhaustion FADE rules firing today (fx_exhaustion.json) with win vs base.
  RATES   live US yields from the CBOE indexes (^IRX 13w, ^FVX 5y, ^TNX 10y, ^TYX 30y): level, 1d / 5d / 21d change (bp),
          stretch vs the 200d in sd, 21d-change percentile, 65-session extremes; curves 3m10y and 5s30s.
  GLOBAL  the nightly global_rates_study current setups (US 2y spliced with IBKR futures, DE / UK / JP curves), shown with their asof.
"""
import json, sys, warnings
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
warnings.filterwarnings("ignore")
D = Path(__file__).parent; RM = D / "research_macro"; sys.path.insert(0, str(RM))
import fx_dollar_study as F
sys.path.insert(0, str(D)); sys.argv = sys.argv[:1]
import zone_engine as Z
import tw_model as TWM                                      # house desk size (Brier only since 2026-11-02)
OUT = D / "web/data/macro_dials.json"
YIELDS = [("US 3m", "^IRX"), ("US 5y", "^FVX"), ("US 10y", "^TNX"), ("US 30y", "^TYX")]
GLOBAL_KEYS = ["US 2y yield", "DE 2y yield", "DE 10y yield", "UK 10y yield", "JP 10y yield", "AU 10y yield", "US 2s10s", "US 10s30s", "DE 2s10s", "DE 10s30s",
               "UK 5s20s", "JP 10s30s", "UK 10y - Bund 10y spread", "US 10y - Bund 10y spread"]   # IT-Bund (ETF-implied) left out 2026-09-29: level read -2.1bp (a real BTP-Bund is ~+80-150) - proxy level unreliable

def _j(p):
    try: return json.loads(p.read_text(encoding="utf-8"))
    except Exception: return {}

def main():
    fx_t = [t for _, t, *_ in F.INSTR]; y_t = [t for _, t in YIELDS]
    raw = yf.download(fx_t + y_t, period="6y", progress=False, auto_adjust=False, threads=True)["Close"]
    ideas = _j(RM / "fx_dollar_ideas.json"); exh = _j(RM / "fx_exhaustion.json")
    strong = {}
    for i in ideas.get("ideas", []):
        if i.get("passes_gate") and any(w in (i.get("triggered_on") or []) for w in ("close", "intraday")):
            m = i.get("median_fwd_pct"); m10 = m.get("10") if isinstance(m, dict) else None
            bl = 0.0
            if m10 is not None:
                kq, kf = Z.kelly_q(i["win_pct"], i["n"], m10); bq, _, _w = Z.brier_q({"sym": "NONE", "dir": "long", "h": 10, "win": i["win_pct"], "n": i["n"], "med": m10, "base": i["base_win_pct"]})
                bl = round(TWM.blend_size(i["win_pct"], i["base_win_pct"], i["n"], max(m10, 0))["blend"] * 100, 2)   # house desk size: Brier only, no floor, house band                    # BRIER ONLY (Brad 2026-11-02, 'switch to Brier'): the desk size = the house band on Brier alone; Kelly is shown for reference only
            strong.setdefault(i["instrument"], []).append({"rule": i["id"].split(":")[1], "win": i["win_pct"], "base": i["base_win_pct"], "n": i["n"],
                                                            "med10": m10, "regime": i.get("regime_flag", ""), "blend": bl})
    fade = {}
    for r in exh.get("rows", []):
        if r.get("firing_today"):
            s = r["full"]["10d"]; s21 = r["full"]["21d"]
            fade.setdefault(r["instrument"], []).append({"rule": r["rule"], "win": s.get("win"), "base": s.get("base_win"), "n": s.get("n"), "med": s.get("med"),
                                                          "win21": s21.get("win"), "base21": s21.get("base_win"), "blend": (r.get("sizing_10d") or {}).get("blend", 0.0)})
    fx = []
    for name, tk, sign, grp, veh in F.INSTR:
        if tk not in raw.columns: continue
        px, _ = F.despike(raw[tk])
        if len(px) < 260: continue
        f = F.features(px, sign); r = f.iloc[-1]; prev = px.iloc[-2]
        fx.append({"name": name, "group": grp, "sign": sign, "asof": str(px.index[-1].date()), "price": round(float(r.px), 5),
                   "chg1d_pct": round(float((r.px / prev - 1) * 100), 2), "usd_ret5": round(float(r.ret5 * 100), 2), "usd_ret21": round(float(r.ret21 * 100), 2),
                   "pct21": round(float(r.pct21_tr * 100)) if pd.notna(r.pct21_tr) else None, "z200": round(float(r.z200), 2),
                   "above": {w: bool(r[f"d_ma{w}"] > 0) for w in (21, 65, 200)},
                   "ext": [x for x, k in (("new 65d USD high", "hi65"), ("new 21d USD high", "hi21"), ("new 65d USD low", "lo65"), ("new 21d USD low", "lo21")) if bool(r[k])][:1],
                   "strength": sorted(strong.get(name, []), key=lambda x: -(x["win"] - x["base"]))[:2],
                   "fade": sorted(fade.get(name, []), key=lambda x: -((x["win"] or 0) - (x["base"] or 0)))})
    rates = {}
    for lab, tk in YIELDS:
        if tk not in raw.columns: continue
        y = raw[tk].dropna()
        if len(y) < 260: continue
        rates[lab] = y
    rrows = []
    def rate_row(lab, y, kind):
        ch21 = y.diff(21); pct = ch21.rolling(756, min_periods=252).rank(pct=True).iloc[-1]
        z = (y.iloc[-1] - y.rolling(200).mean().iloc[-1]) / y.rolling(200).std().iloc[-1]
        return {"name": lab, "kind": kind, "asof": str(y.index[-1].date()), "level": round(float(y.iloc[-1]), 3),
                "chg1d_bp": round(float((y.iloc[-1] - y.iloc[-2]) * 100), 1), "chg5_bp": round(float((y.iloc[-1] - y.iloc[-6]) * 100), 1),
                "chg21_bp": round(float(ch21.iloc[-1] * 100), 1), "pct21": round(float(pct * 100)) if pd.notna(pct) else None, "z200": round(float(z), 2),
                "ext": [x for x, c in (("new 65d high", y.iloc[-1] >= y.tail(65).max()), ("new 65d low", y.iloc[-1] <= y.tail(65).min())) if c]}
    for lab, y in rates.items(): rrows.append(rate_row(lab, y, "yield"))
    for lab, a, b in (("US 3m10y", "US 10y", "US 3m"), ("US 5s30s", "US 30y", "US 5y")):
        if a in rates and b in rates:
            rrows.append(rate_row(lab, (rates[a] - rates[b]).dropna(), "curve"))
    gl = []
    g = _j(RM / "global_rates_ideas.json")
    seen = set()
    for i in g.get("ideas", []):
        inst = i.get("instrument"); cs = i.get("current_setup") or {}
        if inst in seen or inst not in GLOBAL_KEYS or not cs: continue
        seen.add(inst)
        gl.append({"name": inst, "kind": i.get("kind"), "asof": cs.get("asof"), "level": cs.get("level"), "unit": cs.get("unit"),
                   "ch5": cs.get("ch5"), "ch21": cs.get("ch21"), "pct21": cs.get("pct_ch21_2y"), "vs_ma200": cs.get("vs_ma200"),
                   "ext": [x for x, k in (("65d high", "at_65_high"), ("65d low", "at_65_low"), ("21d high", "at_21_high"), ("21d low", "at_21_low")) if cs.get(k)][:1],
                   "passing": [f"{x['direction']} {x['win']}% vs {x['base']}% (n{x['n']}, {x['primary_horizon']}d)" for x in g["ideas"]
                               if x.get("instrument") == inst and x.get("pass")][:2]})
    out = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "fx": fx, "rates": rrows, "global": gl,
           "sources": {"fx_ideas": (ideas.get("meta") or {}).get("generated"), "fx_exhaustion": exh.get("generated"), "global_rates": g.get("generated")}}
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"macro_dials: {len(fx)} FX, {len(rrows)} US rates/curves, {len(gl)} global -> {OUT.name}")

if __name__ == "__main__":
    main()
