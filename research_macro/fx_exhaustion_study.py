"""
fx_exhaustion_study.py - DOLLAR-EXHAUSTION FADE test (Brad 2026-09-29, after the dollar hit new 65-session highs 2+ sd over its
200-day on EUR/CHF/NZD/MXN). The FX dollar study only tests the dollar-STRENGTH side; this tests the TEF side: fade the stretched dollar.

Rules (pre-declared, dollar-direction terms, same features/despike/de-overlap as fx_dollar_study.py):
  E1_stretch_high   new 65-session USD-direction high AND z200 >= 2.0 AND 21d USD-direction change >= 85th pct (trailing 3y)
  E2_stretch        z200 >= 1.5 AND 21d change >= 85th pct (no new-high condition - a looser, robustness version)
  E3_surge          5d USD-direction change >= 95th pct AND z200 >= 1.5 (a sharp surge on an already stretched dollar)
Trade = FADE (dollar weakens). Win = the USD-direction forward return is NEGATIVE. Base = that pair's own share of all days on
which the dollar weakened over the same horizon (2004+). Horizons 5 / 10 / 21 sessions; de-overlapped (>= 5 sessions apart);
since-2025 split; drift flag when the base is > 60%. Research only - sized by the house Brier rule (tw_model; Brier only since 2026-11-02).
Out: research_macro/fx_exhaustion.json
"""
import json, sys
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import fx_dollar_study as F
import tw_model as TWM                                      # house desk size (Brier only since 2026-11-02)

RULES = {"E1_stretch_high": "new 65-session USD high AND >= 2.0 sd over the 200d AND 21d USD move >= 85th pct",
         "E2_stretch": ">= 1.5 sd over the 200d AND 21d USD move >= 85th pct",
         "E3_surge": "5d USD move >= 95th pct AND >= 1.5 sd over the 200d"}

def masks(f):
    return {"E1_stretch_high": f.hi65.astype(bool) & (f.z200 >= 2.0) & (f.pct21_tr >= 0.85),
            "E2_stretch": (f.z200 >= 1.5) & (f.pct21_tr >= 0.85),
            "E3_surge": (f.pct5_tr >= 0.95) & (f.z200 >= 1.5)}

def fade_stats(f, ev, start):
    sl = f.loc[start:]; evs = ev.reindex(sl.index).fillna(False); out = {}
    for h in F.HORIZONS:
        col = -sl[f"fwd{h}"]                                  # FADE: + when the dollar weakens
        base = col.dropna(); e = col[evs].dropna()
        d = {"n": int(len(e)), "base_win": round(float((base > 0).mean() * 100), 1), "base_med": round(float(base.median() * 100), 3)}
        if len(e):
            d.update({"win": round(float((e > 0).mean() * 100), 1), "med": round(float(e.median() * 100), 3),
                      "mean": round(float(e.mean() * 100), 3), "p10": round(float(e.quantile(.1) * 100), 2)})
            d["edge"] = round(d["win"] - d["base_win"], 1)
        out[f"{h}d"] = d
    return out

def main():
    import zone_engine as Z
    close = F.fetch()
    today = pd.Timestamp(datetime.now().date())
    rows, firing = [], []
    for name, tk, sign, grp, veh in F.INSTR:
        if tk not in close.columns or grp == "cross": continue
        px, _ = F.despike(close[tk])
        if len(px) < 600: continue
        f = F.features(px, sign)
        last = f.iloc[-1]
        M = masks(f)
        for rk, m in M.items():
            ev = F.deoverlap(m.fillna(False).astype(bool))
            full = fade_stats(f, ev, F.EVENT_START); rec = fade_stats(f, ev, "2025-01-01")
            on_today = bool(m.iloc[-1]) and f.index[-1] >= today - pd.Timedelta(days=4)
            r = {"id": f"{name}:{rk}", "instrument": name, "group": grp, "rule": rk, "firing_today": on_today,
                 "full": full, "since_2025": rec, "last_events": [str(d.date()) for d in ev[ev].index[-4:]],
                 "now": {"z200": round(float(last.z200), 2), "pct21": round(float(last.pct21_tr * 100), 1) if pd.notna(last.pct21_tr) else None,
                         "pct5": round(float(last.pct5_tr * 100), 1) if pd.notna(last.pct5_tr) else None, "hi65": bool(last.hi65)}}
            h = full["10d"]
            if h.get("n", 0) >= 10 and h.get("win") is not None:
                x = {"sym": name, "dir": "short" if sign > 0 else "long", "h": 10, "win": h["win"], "n": h["n"], "med": h["med"], "base": h["base_win"]}
                kq, kf = Z.kelly_q(x["win"], x["n"], x["med"]); bq, _, why = Z.brier_q({**x, "sym": "NONE"})
                _hs = TWM.blend_size(x["win"], x["base"], x["n"], max(x["med"], 0))     # the house desk size: Brier only, no floor, house band (2026-11-02)
                r["sizing_10d"] = {"kelly_f": round(kf, 3), "kelly_q": round(kq * 100, 2), "brier": round(_hs["brier"] * 100, 2),
                                   "blend": round(_hs["blend"] * 100, 2), "why": why}      # BRIER ONLY (Brad 2026-11-02, 'switch to Brier'): the desk size = the house band on Brier alone; Kelly is shown for reference only
            rows.append(r)
            if on_today: firing.append(r)
    out = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "rules": RULES,
           "method": "FADE of a stretched dollar; win = USD-direction forward return < 0; base = same pair, all days, same horizon; 2004+; de-overlapped >= 5 sessions",
           "rows": rows, "firing_today": [r["id"] for r in firing]}
    (HERE / "fx_exhaustion.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"{len(rows)} rule x pair tests | firing today: {', '.join(out['firing_today']) or 'none'}")
    for r in sorted(rows, key=lambda r: (not r["firing_today"], r["instrument"])):
        s, q = r["full"]["10d"], r["since_2025"]["10d"]
        if not s.get("n"): continue
        tag = "FIRING" if r["firing_today"] else "      "
        sz = r.get("sizing_10d", {})
        print(f"{tag} {r['id']:26} 10d n{s['n']:>3} fade win {s.get('win')} vs base {s['base_win']} (edge {s.get('edge')}) med {s.get('med')}% p10 {s.get('p10')}% "
              f"| 5d {r['full']['5d'].get('win')}/{r['full']['5d']['base_win']} 21d {r['full']['21d'].get('win')}/{r['full']['21d']['base_win']} "
              f"| since-25 n{q.get('n')} {q.get('win')}/{q.get('base_win')} | Brier size {sz.get('blend')}% (K {sz.get('kelly_q')} f {sz.get('kelly_f')}, B {sz.get('brier')})")

if __name__ == "__main__":
    main()
