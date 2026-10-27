"""
fut_base.py - long-history BASE-RATE series for futures (Brad 2026-09-28: "use IBKR for that critical data"; chose IBKR + validated depth).

  WHY   Base rates (the Auto Zone's Brier q, study bases) need the same long history the studies are measured on. IBKR is the authority,
        but its continuous-futures history is short and, before ~2025, zero-volume (checked 2026-09-28: every root is 0-100% zero-volume
        before 2024-25). Those old prices are good for metals (silver 1.00, gold 0.97-0.99 yearly return correlation vs Yahoo) and poor
        for energy/grains (natural gas 2017-19 ~0.0).
  RULE  1. IBKR continuous is used from its REAL-VOLUME start (the first date after which <= 2% of bars have zero volume).
        2. The deeper Yahoo continuous (=F, 2009+) is prepended ONLY when it matches IBKR inside that real window: daily return
           correlation >= 0.98 AND <= 2% of days more than 1% apart. Stitched on RETURNS (IBKR is back-adjusted, Yahoo is not - levels
           differ); the Yahoo part keeps its unadjusted roll gaps (small for metals).
        3. A root that fails keeps IBKR's real window only and is flagged SHORT - a base over ~1-2 years is one regime, not a base.
  OUT   web/data/fut_base/<ROOT>=F.json {dates, c (chain-linked index), ibkr_real_start, validated, corr, mismatch, depth_from, note}
        zone_engine.base_rate() prefers these over rc_hist for '=F' symbols. Nothing else reads them (rc_hist closes are unchanged).
  python fut_base.py            (nightly, after build_rc_history)
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd

D = Path(__file__).parent; sys.path.insert(0, str(D))
OUT = D / "web/data/fut_base"; OUT.mkdir(exist_ok=True)
CORR_MIN, MISMATCH_MAX, ZERO_MAX = 0.98, 2.0, 0.02

def real_start(vol):
    z = (vol <= 0).astype(float).values
    tail_share = np.cumsum(z[::-1])[::-1] / np.arange(len(z), 0, -1)       # share of zero-volume bars from each date to the end
    ok = np.where(tail_share <= ZERO_MAX)[0]
    return vol.index[ok[0]] if len(ok) else None

def main():
    import ib_fetch as F, yfinance as yf
    import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
    roots = [r for r in F._CONT_EXCH]
    ib, _ = F.connect(client_id=42)
    ibk = {}
    try:
        for r in roots:
            try:
                x = F.hist_cont(ib, r, F._CONT_EXCH[r], "15 Y", "1 day")
                if x is not None and len(x): x.index = pd.DatetimeIndex(x.index).normalize(); ibk[r] = x
            except Exception:
                pass
            ib.sleep(0.1)
    finally:
        ib.disconnect()
    rows = []
    for r, x in ibk.items():
        rs = real_start(x["Volume"])
        if rs is None: rows.append((r, "no real-volume window")); continue
        ic = x["Close"][x.index >= rs].dropna()
        try:
            y = yf.download(r + "=F", start="2009-01-01", auto_adjust=False, progress=False)["Close"]
            y = (y.iloc[:, 0] if hasattr(y, "columns") else y).dropna(); y.index = pd.DatetimeIndex(y.index).normalize()
        except Exception:
            y = pd.Series(dtype=float)
        j = pd.concat([ic.rename("i"), y.rename("y")], axis=1, join="inner").dropna()
        corr = mism = None; valid = False
        if len(j) > 120:
            ri, ry = j.i.pct_change().dropna(), j.y.pct_change().dropna()
            corr = float(ri.corr(ry)); mism = float(((ri - ry).abs() > 0.01).mean() * 100)
            valid = corr >= CORR_MIN and mism <= MISMATCH_MAX
        ret = ic.pct_change().dropna()
        if valid:
            ret = pd.concat([y[y.index < rs].pct_change().dropna(), ret])
        ret = ret[~ret.index.duplicated(keep="last")].sort_index()
        c = (1 + ret).cumprod() * 100
        rec = {"sym": r + "=F", "dates": [d.strftime("%Y-%m-%d") for d in c.index], "c": [round(float(v), 5) for v in c.values],
               "ibkr_real_start": rs.strftime("%Y-%m-%d"), "validated": valid, "corr": None if corr is None else round(corr, 4),
               "mismatch_pct": None if mism is None else round(mism, 2), "depth_from": c.index[0].strftime("%Y-%m-%d"),
               "note": ("IBKR from its real-volume start + Yahoo before it (validated on the overlap)" if valid else
                        "IBKR real-volume window only - Yahoo failed validation or is missing; SHORT base, one regime")}
        (OUT / f"{r}=F.json").write_text(json.dumps(rec, separators=(",", ":")), encoding="utf-8")
        rows.append((r, f"real {rec['ibkr_real_start']} | corr {rec['corr']} mismatch {rec['mismatch_pct']}% | {'VALIDATED' if valid else 'SHORT'} | base from {rec['depth_from']} ({len(c)} days)"))
    for r, s in rows: print(f"{r:4} {s}")

if __name__ == "__main__":
    main()
