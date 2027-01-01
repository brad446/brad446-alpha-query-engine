"""tests_regime_gate.py - AR2 regime-gate overlay on fixtures. No network, no TWS, no writes to web/data or live/.

    python tests_regime_gate.py

The overlay scales NEW mean-reversion entry size and the stretch book's gross cap. Flag off must leave
sizing identical. Missing or stale cross-asset data must fail safe to multiplier 1.0.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

FAILS = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def _panel(n=420, seed=7, shock_from=None):
    """Synthetic 10-asset close panel on US weekdays. Optional late common-factor shock."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2018-01-02", periods=n)
    cols = ["SPX", "NDX", "EEM", "TLT", "HYG", "DXY", "USDJPY", "GOLD", "WTI", "COPPER"]
    idio = rng.normal(0, 0.01, size=(n, len(cols)))
    factor = rng.normal(0, 0.008, size=n)
    rets = idio + factor[:, None] * 0.35
    if shock_from is not None:
        rets[shock_from:] = factor[shock_from:, None] * 1.4 + rng.normal(0, 0.002, size=(n - shock_from, len(cols)))
    px = 100 * np.exp(np.cumsum(rets, axis=0))
    return pd.DataFrame(px, index=idx, columns=cols)


def main():
    try:
        import regime_gate as RG
    except ImportError as e:
        check("regime_gate imports", False, str(e))
        print(f"\n{len(FAILS)} FAILED")
        return 1

    cfg_off = RG.load_config()
    check("config flag defaults OFF", cfg_off.enabled is False, str(cfg_off.enabled))
    check("config window 63", cfg_off.window == 63, str(cfg_off.window))
    check("config start_pct 0.70", cfg_off.start_pct == 0.70, str(cfg_off.start_pct))
    check("config full_pct 0.95", cfg_off.full_pct == 0.95, str(cfg_off.full_pct))
    check("config floor 0.25", cfg_off.floor == 0.25, str(cfg_off.floor))
    check("config hysteresis on", cfg_off.hysteresis is True, str(cfg_off.hysteresis))
    check("config reentry 0.60", cfg_off.reentry_pct == 0.60, str(cfg_off.reentry_pct))
    check("config max_step_up 0.25", cfg_off.max_step_up == 0.25, str(cfg_off.max_step_up))

    # --- causality: a later bar must not rewrite an earlier multiplier ---
    px = _panel(400, seed=3)
    g1 = RG.compute_gate(px)
    px2 = px.copy()
    extra = _panel(20, seed=99)
    extra.index = pd.bdate_range(px.index[-1] + pd.Timedelta(days=1), periods=20)
    px2 = pd.concat([px2, extra])
    g2 = RG.compute_gate(px2)
    shared = g1.index.intersection(g2.index)
    same = np.allclose(g1.loc[shared, "multiplier"].values, g2.loc[shared, "multiplier"].values, equal_nan=True)
    check("no look-ahead: appending future bars leaves past multipliers unchanged", bool(same))

    g_cut = RG.compute_gate(px.iloc[:-15])
    shared2 = g_cut.index.intersection(g1.index)
    same2 = np.allclose(g_cut.loc[shared2, "multiplier"].values, g1.loc[shared2, "multiplier"].values, equal_nan=True)
    check("no look-ahead: truncating the panel leaves earlier multipliers unchanged", bool(same2))

    # value at t uses returns through t only: changing the last close changes only the last row
    px3 = px.copy()
    px3.iloc[-1] = px3.iloc[-1] * 1.08
    g3 = RG.compute_gate(px3)
    earlier = g1.index[:-1]
    check("no look-ahead: changing the last close leaves earlier multipliers unchanged",
          bool(np.allclose(g1.loc[earlier, "multiplier"].values, g3.loc[earlier, "multiplier"].values, equal_nan=True)))

    # --- bounds ---
    g = RG.compute_gate(px)
    m = g["multiplier"].dropna()
    check("multiplier stays inside [floor, 1]", bool(((m >= cfg_off.floor - 1e-12) & (m <= 1.0 + 1e-12)).all()),
          f"min {m.min()} max {m.max()}")
    check("warmup multiplier is 1.0", float(g.loc[g["state"] == "warmup", "multiplier"].iloc[0]) == 1.0)

    raw = RG.graded_multiplier(pd.Series([0.50, 0.70, 0.825, 0.95, 0.99, np.nan]), 0.70, 0.95, 0.25)
    check("at/below start_pct raw multiplier is 1.0", float(raw.iloc[0]) == 1.0 and float(raw.iloc[1]) == 1.0)
    check("at/above full_pct raw multiplier is the floor", float(raw.iloc[3]) == 0.25 and float(raw.iloc[4]) == 0.25)
    mid = 0.25 + (1.0 - 0.25) * (0.95 - 0.825) / (0.95 - 0.70)
    check("between start and full the raw multiplier is linear", abs(float(raw.iloc[2]) - mid) < 1e-12, str(raw.iloc[2]))
    check("NaN percentile leaves raw multiplier at 1.0", float(raw.iloc[5]) == 1.0)

    # --- hysteresis ---
    pct = pd.Series([0.50, 0.80, 0.96, 0.90, 0.72, 0.65, 0.58, 0.50, 0.40])
    raw_h = RG.graded_multiplier(pct, 0.70, 0.95, 0.25)
    hyst = RG.apply_hysteresis(raw_h, pct, 0.60, 0.25)
    check("cuts apply immediately", float(hyst.iloc[1]) == float(raw_h.iloc[1]) and float(hyst.iloc[2]) == 0.25)
    check("size is held while pct is above re-entry", float(hyst.iloc[3]) == 0.25 and float(hyst.iloc[5]) == 0.25,
          str(list(hyst.round(4))))
    check("re-entry starts only once pct <= 0.60", float(hyst.iloc[6]) > 0.25)
    steps = hyst.diff().dropna()
    check("re-entry rises by at most 0.25 per day", bool((steps <= 0.25 + 1e-12).all()), str(list(steps.round(4))))
    check("hysteresis never lifts the multiplier above the raw target", bool((hyst <= raw_h + 1e-12).all()))

    # --- flag off = identical sizing ---
    sized = {"blend": 0.06, "tier": "full", "brier": 0.061}
    off = RG.apply_overlay(sized, RG.entry_reading(prices=px, config=cfg_off))
    check("flag off leaves blend unchanged", off["blend"] == 0.06 and off.get("regime_multiplier", 1.0) == 1.0, str(off))
    check("flag off leaves the gross cap unchanged", RG.gross_cap(1.00, RG.entry_reading(prices=px, config=cfg_off)) == 1.00)

    on = RG.GateConfig(**{**cfg_off.__dict__, "enabled": True})
    reading = {"multiplier": 0.50, "enabled": True, "ok": True, "warning": None}
    gated = RG.apply_overlay(sized, reading)
    check("overlay scales blend after the house band", abs(gated["blend"] - 0.03) < 1e-12, str(gated))
    check("overlay does not re-tier the scaled size", gated["blend"] != 0.04 and gated["tier"] == "full", str(gated))
    check("overlay logs ungated blend beside the multiplier",
          gated.get("blend_ungated") == 0.06 and gated.get("regime_multiplier") == 0.50, str(gated))
    check("overlay never turns a skip into a trade", RG.apply_overlay({"blend": 0.0, "tier": "skip"}, reading)["blend"] == 0.0)
    check("gross cap scales with the same multiplier", RG.gross_cap(1.00, reading) == 0.50)
    check("a zero-size idea stays skipped (not a signal filter rewrite)",
          RG.scale_weight(0.0, reading) == 0.0)

    # zone_engine stretch helper: flag off identical; flag on scales q and cap
    q, cap, meta = RG.scale_stretch_entry(0.05, 1.00, reading={"multiplier": 1.0, "enabled": False, "ok": True})
    check("stretch entry helper flag off is identical", q == 0.05 and cap == 1.00 and meta["regime_multiplier"] == 1.0)
    q2, cap2, meta2 = RG.scale_stretch_entry(0.05, 1.00, reading={"multiplier": 0.50, "enabled": True, "ok": True})
    check("stretch entry helper scales size and gross cap together",
          abs(q2 - 0.025) < 1e-12 and cap2 == 0.50 and meta2["q_ungated"] == 0.05, str((q2, cap2, meta2)))

    # --- fail safe ---
    empty = RG.entry_reading(prices=pd.DataFrame(), config=on)
    check("missing prices fail safe to multiplier 1.0", empty["multiplier"] == 1.0 and empty.get("warning"), str(empty))
    stale_px = px.copy()
    stale_px.index = stale_px.index - pd.Timedelta(days=40)
    stale = RG.entry_reading(prices=stale_px, config=on, today=px.index[-1])
    check("stale prices fail safe to multiplier 1.0", stale["multiplier"] == 1.0 and stale.get("warning"), str(stale))

    # entry lag: live entries use the last completed session, not a still-forming today bar
    live = RG.entry_reading(prices=px, config=on, today=px.index[-1] + pd.Timedelta(days=1))
    check("enabled reading with fresh prices returns a multiplier in [floor, 1]",
          live["ok"] and cfg_off.floor <= live["multiplier"] <= 1.0, str(live))

    # local loader: missing stores fail safe, no network
    with tempfile.TemporaryDirectory() as t:
        miss = RG.entry_reading(root=Path(t), config=on, fetch=False)
        check("missing local stores fail safe to 1.0", miss["multiplier"] == 1.0 and miss.get("warning"), str(miss))

    # config file on disk is the default source
    disk = json.loads((BASE / "regime_gate.json").read_text(encoding="utf-8"))
    check("tracked config file defaults enabled false", disk.get("enabled") is False, str(disk.get("enabled")))

    if FAILS:
        print(f"\n{len(FAILS)} FAILED: {FAILS}")
        return 1
    print("\nall passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
