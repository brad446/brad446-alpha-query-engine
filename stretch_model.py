"""
stretch_model.py - the MA-STRETCH model as an independent, universe-wide signal (Brad 2026-09-25, for the Auto Zone).

stretch_book.py screens only what the desk holds, so it cannot be a model of its own. This is the same rule on the whole
range-close universe (web/data/rc_hist - ~330 stocks, ETFs and futures, daily closes back to 2011), with measured odds:

  STRETCH    distance of the close from its 21 / 65 / 200-day SMA; a leg is "hot" when |distance| is at or above the 95th
             percentile of its own trailing 756 sessions (today included - the house convention, no look-ahead)
  EVENT      >= 2 of the 3 legs hot on the SAME side, on a day that follows >= 10 sessions with no event (one entry per episode)
  TRADE      revert: stretched LOW -> long, stretched HIGH -> short
  HORIZON    10 sessions, fixed (no horizon shopping)
  ODDS       the name's own past episodes, shrunk toward the pooled universe on the same side (lambda = n/(n+10));
             base = the name's unconditional 10-session win rate in the trade's direction (the drift a revert must beat)
  PUBLISH    today's events whose blended win beats the base AND whose blended median is > 0 - a fade that loses to drift
             is not an edge, and is dropped with its numbers shown.

  python stretch_model.py      -> web/data/stretch_model.json (nightly, after build_rc_history.py)
"""
import json
from pathlib import Path
import numpy as np, pandas as pd

D = Path(__file__).parent; H_DIR = D / "web/data/rc_hist"; OUT = D / "web/data/stretch_model.json"
MAS, LOOK, PCT, NEED, H, GAP = (21, 65, 200), 756, 0.95, 2, 10, 10

def load(p):
    d = json.loads(p.read_text(encoding="utf-8"))
    return d["t"], pd.Series(d["c"], index=pd.to_datetime(d["dates"]), dtype=float).dropna()

def events(c):
    hi_n = pd.Series(0, index=c.index); lo_n = pd.Series(0, index=c.index)
    for m in MAS:
        dist = c / c.rolling(m).mean() - 1
        thr = dist.abs().rolling(LOOK, min_periods=LOOK).quantile(PCT)
        hot = dist.abs() >= thr
        hi_n += (hot & (dist > 0)).astype(int); lo_n += (hot & (dist < 0)).astype(int)
    state = pd.Series(np.where(lo_n >= NEED, 1, np.where(hi_n >= NEED, -1, 0)), index=c.index)   # +1 = stretched low -> long
    ev, last = [], -10**9
    for i, s in enumerate(state.values):
        if s != 0:
            if i - last > GAP: ev.append((c.index[i], int(s)))
            last = i
    return ev

rows, pool = {}, {1: [], -1: []}
for p in sorted(H_DIR.glob("*.json")):
    if p.name.startswith("_") or ".DE" in p.name: continue
    try: t, c = load(p)
    except Exception: continue
    if len(c) < LOOK + 220: continue
    fwd = c.shift(-H) / c - 1
    ev = events(c)
    past = [(d, s, float(fwd[d]) * s) for d, s in ev if pd.notna(fwd[d])]            # favourable forward return per episode
    for _, s, r in past: pool[s].append(r)
    base = {s: float(((fwd * s) > 0).mean() * 100) for s in (1, -1)}
    rows[t] = {"c": c, "ev": ev, "past": past, "base": base, "last": c.index[-1]}

pooled = {s: (float(np.mean([r > 0 for r in v]) * 100) if v else 50.0, float(np.median(v) * 100) if v else 0.0, len(v)) for s, v in pool.items()}
latest = pd.Series([r["last"] for r in rows.values()]).mode().iloc[0]      # the common last session (a futures file can carry a partial overnight bar)
ideas, dropped = [], []
for t, r in rows.items():
    if not r["ev"] or r["ev"][-1][0] != r["last"] or r["last"] != latest: continue      # an event TODAY (the latest session)
    s = r["ev"][-1][1]; own = [x for _, ss, x in r["past"] if ss == s]
    n = len(own); lam = n / (n + 10)
    pw, pm, pn = pooled[s]
    ow = float(np.mean([x > 0 for x in own]) * 100) if n else pw
    om = float(np.median(own) * 100) if n else pm
    win = lam * ow + (1 - lam) * pw; med = lam * om + (1 - lam) * pm; base = r["base"][s]
    rec = {"t": t, "dir": "long" if s == 1 else "short", "h": H, "dur": f"{H} sessions", "favw": round(win, 1), "favm": round(med, 2),
           "n": n, "n_eff": n + 10, "n_pool": pn, "base_favw": round(base, 1), "edge": round(win - base, 1), "own_w": round(ow, 1), "own_m": round(om, 2),   # n_eff: the blend = 10-episode pooled prior + n own
           "lead": f"stretched {'LOW' if s == 1 else 'HIGH'} on >=2 of 21/65/200d at the 95th pct -> revert {'up' if s == 1 else 'down'}"}
    (ideas if (win > base and med > 0) else dropped).append(rec)
ideas.sort(key=lambda x: -x["edge"])
OUT.write_text(json.dumps({"asof": str(latest.date()), "rule": __doc__.strip(), "pooled": {("long" if k == 1 else "short"): v for k, v in pooled.items()},
                           "ideas": ideas, "dropped": dropped}, indent=1), encoding="utf-8")
print(f"stretch_model: {len(rows)} names, latest {latest.date()} | pooled long win {pooled[1][0]:.0f}% med {pooled[1][1]:+.2f}% (n{pooled[1][2]}) "
      f"| short win {pooled[-1][0]:.0f}% med {pooled[-1][1]:+.2f}% (n{pooled[-1][2]})")
print(f"  today: {len(ideas)} published, {len(dropped)} dropped (no edge over drift)")
for x in ideas + dropped:
    print(f"   {'PUB ' if x in ideas else 'drop'} {x['dir']:5} {x['t']:7} win {x['favw']:.0f}% vs base {x['base_favw']:.0f}% med {x['favm']:+.2f}% own n{x['n']}")
