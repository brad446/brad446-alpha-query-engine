"""
ratio_regime.py - let the DATA dictate fade vs momentum for every ratio spread, regime by regime (Brad 2026-10-04: "let the data dictate
if its a fade or a momentum trade... create stop points: Nov 21, April 23, Oct 30 23, Trump election 24, Tariff 25 (April), March 1 26").

  EVENT     a ratio in pairs.csv STRETCHED: the Spread Lab z-score zc (pairs_study.metrics: mean over the 21/65/200d MAs of the distance-to-MA
            z-scored on a trailing 756-day window - rebuilt here causally, day by day) at >= +1 (rich) or <= -1 (cheap). In-state days are
            de-overlapped to one event per 21 sessions (the pair time rung).
  OUTCOME   the ratio's move over the next 21 sessions. MOMENTUM = it kept going in the stretch's direction (rich -> up, cheap -> down);
            FADE = it reversed. Only events whose 21-session window has fully elapsed are counted.
  WINDOWS   'stop points' = regime starts, each window runs from its start to today: all history (2019+, the z needs ~3y), Nov-21, Apr-23,
            Oct-30-23, Trump election (2024-11-05), Tariffs (2025-04-02), War (2026-03-01). Each window's BASE = the share of ALL days in that
            window whose 21-session move went the same way - so a window's own drift is never mistaken for an edge.
  VERDICT   for today's stretch side (rich or cheap), on events of the SAME side: the most recent window with >= 10 events is the regime
            window. MOMENTUM or FADE when that window's edge over its base is >= 5 points with p < 0.10 (binomial) and the median signed move
            agrees; else NO EDGE. Sign flips across windows are reported, not hidden. Sizing: house Kelly + adapted Brier on the regime
            window -> Blend (both must see an edge).
  OUT       web/data/ratio_regime.json   (python ratio_regime.py; reads web/data/pair_universe.json written by pairs_study.py)
"""
import json, math, sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import binomtest

D = Path(__file__).resolve().parent; sys.path.insert(0, str(D))
import zone_engine as Z

MAS, ZLOOK, H, MIN_N, EDGE_PTS, P_MAX = [21, 65, 200], 756, 21, 10, 5.0, 0.10
WINDOWS = [("All (2019+)", None), ("Nov-21", "2021-11-01"), ("Apr-23", "2023-04-01"), ("Oct-30-23", "2023-10-30"),
           ("Election-24", "2024-11-05"), ("Tariffs-25", "2025-04-02"), ("War-26", "2026-03-01")]


def load_pairs():
    out = []
    for line in (D / "pairs.csv").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        p = [x.strip() for x in line.split(",")]
        if len(p) >= 2 and p[0] and p[1]:
            out.append((p[0], p[1], p[2] if len(p) > 2 else f"{p[0]}/{p[1]}", p[3] if len(p) > 3 else ""))
    return out


def zc_series(r: pd.Series) -> pd.Series:
    zs = []
    for m in MAS:
        dist = r / r.rolling(m).mean() - 1
        mu, sd = dist.rolling(ZLOOK, min_periods=252).mean(), dist.rolling(ZLOOK, min_periods=252).std()
        zs.append((dist - mu) / sd)
    return pd.concat(zs, axis=1).mean(axis=1, skipna=False)


def window_stats(r, zc, fwd, side, start):
    """events of `side` (+1 rich / -1 cheap) in the window -> momentum hit rate vs the window's own base."""
    idx = r.index; m = pd.Series(True, index=idx) if start is None else pd.Series(idx >= pd.Timestamp(start), index=idx)
    state = (zc >= 1) if side > 0 else (zc <= -1)
    ev, last = [], -10**9
    for i, (flag, ok) in enumerate(zip(state.values, m.values)):
        if flag and ok and i - last > H and not np.isnan(fwd.iloc[i]):
            ev.append(i); last = i
    allf = fwd[m & fwd.notna() & zc.notna()]
    if len(allf) < 40:
        return None
    mom_base = ((allf * side) > 0).mean() * 100               # share of all window days whose 21d move went the stretch's way
    if not ev:
        return {"n": 0, "mom_base": round(mom_base, 1)}
    sm = fwd.iloc[ev] * side                                   # signed move: + = momentum, - = fade
    k = int((sm > 0).sum()); n = len(ev); mw = k / n * 100
    p_m = binomtest(k, n, mom_base / 100).pvalue
    return {"n": n, "mom_win": round(mw, 1), "mom_base": round(mom_base, 1), "fade_win": round(100 - mw, 1), "fade_base": round(100 - mom_base, 1),
            "med_signed": round(float(sm.median()) * 100, 2), "p": round(p_m, 3), "first": str(idx[ev[0]].date()), "last": str(idx[ev[-1]].date())}


def size(win, base, n, med):
    kq, _ = Z.kelly_q(win, n, med)
    e = (win - base) / 100 * n / (n + 25); b = min(med, 8) / 3
    bq = 0.0 if (e <= 0 or b <= 0) else min(max(Z.BRIER_C * e * b, Z.BMIN), Z.BMAX)
    return round(kq * 100, 2), round(bq * 100, 2), round(((kq + bq) / 2 if kq > 0 and bq > 0 else 0.0) * 100, 2)


def main():
    u = json.loads((D / "web/data/pair_universe.json").read_text(encoding="utf-8"))
    dates = pd.to_datetime(u["dates"]); px = {k: pd.Series(v, index=dates, dtype="float64") for k, v in u["px"].items()}
    rows = []
    for a, b, label, group in load_pairs():
        if a not in px or b not in px:
            continue
        r = (px[a] / px[b]).replace([np.inf, -np.inf], np.nan).dropna()
        if len(r) < ZLOOK + 300:
            continue
        zc = zc_series(r); fwd = r.shift(-H) / r - 1
        zl = zc.dropna()
        if zl.empty:
            continue
        z_now = float(zl.iloc[-1]); side = 1 if z_now >= 1 else (-1 if z_now <= -1 else 0)
        row = {"pair": f"{a}/{b}", "label": label, "group": group, "asof": str(r.index[-1].date()), "zc": round(z_now, 2),
               "state": {1: "rich", -1: "cheap", 0: "neutral"}[side], "windows": {}}
        for s in (1, -1):
            row["windows"]["rich" if s > 0 else "cheap"] = {name: window_stats(r, zc, fwd, s, st) for name, st in WINDOWS}
        verdict = {"call": "NEUTRAL (|zc| < 1)"} if side == 0 else None
        if side != 0:
            ws = row["windows"]["rich" if side > 0 else "cheap"]
            reg = next(((nm, ws[nm]) for nm, _ in reversed(WINDOWS) if ws.get(nm) and ws[nm].get("n", 0) >= MIN_N), None)
            if reg is None:
                verdict = {"call": "NO EDGE (too few episodes in every window)"}
            else:
                nm, w = reg; edge_m = w["mom_win"] - w["mom_base"]
                call = "NO EDGE"
                if edge_m >= EDGE_PTS and w["p"] < P_MAX and w["med_signed"] > 0:
                    call = "MOMENTUM"
                elif -edge_m >= EDGE_PTS and w["p"] < P_MAX and w["med_signed"] < 0:
                    call = "FADE"
                signs = {k: (round(float(v["mom_win"] - v["mom_base"]), 1) if v and v.get("n", 0) >= MIN_N else None) for k, v in ws.items()}
                flips = sorted({("M" if x > 0 else "F") for x in signs.values() if x is not None and abs(x) >= EDGE_PTS})
                verdict = {"call": call, "regime_window": nm, "edge_pts": round(edge_m if call != "FADE" else -edge_m, 1), "p": w["p"], "n": w["n"],
                           "edge_by_window": signs, "consistent": len(flips) <= 1}
                if call in ("MOMENTUM", "FADE"):
                    win = w["mom_win"] if call == "MOMENTUM" else w["fade_win"]; base = w["mom_base"] if call == "MOMENTUM" else w["fade_base"]
                    med = abs(w["med_signed"]); k, br, bl = size(win, base, w["n"], med)
                    long_leg = (a if (side > 0) == (call == "MOMENTUM") else b); short_leg = b if long_leg == a else a
                    verdict.update(trade=f"long {long_leg} / short {short_leg}", win=win, base=base, med=med, kelly=k, brier=br, blend=bl)
        row["verdict"] = verdict
        rows.append(row)
    # POOLED by family x window: across every stretch event of every ratio in the family (both sides), did stretches keep going or snap
    # back, vs the families' own base? Answers 'is this a fade market or a momentum market' with enough episodes to mean something.
    pooled = {}
    for fam in sorted({x["group"] for x in rows} | {"ALL"}):
        fr = [x for x in rows if fam == "ALL" or x["group"] == fam]
        pooled[fam] = {}
        for name, _ in WINDOWS:
            n = k = 0; base_sum = 0.0
            for x in fr:
                for sd in ("rich", "cheap"):
                    w = x["windows"][sd].get(name)
                    if w and w.get("n"):
                        n += w["n"]; k += round(w["mom_win"] / 100 * w["n"]); base_sum += w["mom_base"] / 100 * w["n"]
            if n:
                pb = base_sum / n; p = binomtest(k, n, pb).pvalue
                pooled[fam][name] = {"n": n, "mom_win": round(k / n * 100, 1), "mom_base": round(pb * 100, 1), "edge": round(k / n * 100 - pb * 100, 1),
                                     "p": round(p, 4), "regime": ("MOMENTUM" if k / n > pb and p < P_MAX and k / n * 100 - pb * 100 >= 3 else
                                                                   "FADE" if k / n < pb and p < P_MAX and pb * 100 - k / n * 100 >= 3 else "mixed")}
    out = {"generated": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), "asof": u.get("asof"), "horizon": H, "windows": WINDOWS, "pooled": pooled,
           "rule": {"min_n": MIN_N, "edge_pts": EDGE_PTS, "p_max": P_MAX}, "rows": rows}
    (D / "web/data/ratio_regime.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    st = [x for x in rows if x["state"] != "neutral"]
    calls = [x for x in st if x["verdict"]["call"] in ("MOMENTUM", "FADE")]
    print("POOLED (all stretch events, both sides) - momentum win vs base, by family and window:")
    for fam, ws in pooled.items():
        print(f"  {fam[:18]:18} " + " | ".join(f"{nm} {v['regime'][:4]} {v['edge']:+.1f} n{v['n']}" for nm, v in ws.items()))
    print(f"ratio_regime: {len(rows)} ratios | {len(st)} stretched today | {len(calls)} with a data-dictated call (asof {u.get('asof')})")
    for x in sorted(st, key=lambda x: -abs(x["zc"])):
        v = x["verdict"]
        print(f"  {x['pair']:12} {x['state']:5} zc {x['zc']:+.2f} -> {v['call']:9} " + (
            f"[{v['regime_window']} n{v['n']} edge {v['edge_pts']:+.1f} p {v['p']}] by window {v['edge_by_window']}" +
            (f" | {v['trade']} win {v['win']} vs {v['base']} med {v['med']:+.2f}% K {v['kelly']} B {v['brier']} BLEND {v['blend']}%" if v.get("trade") else "")
            if v.get("regime_window") else ""))


if __name__ == "__main__":
    main()
