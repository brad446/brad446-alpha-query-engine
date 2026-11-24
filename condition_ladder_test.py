"""condition_ladder_test.py - which exit rule should the 20/30/30/20 ladder use? (Brad 2026-11-24: 'yes run that test')

PRE-REGISTERED (this docstring and the rule list were committed before any result):
TEST SET  every distinct idea in backtest/live/unusual_strategy.json (the Nov 23 15:00 run; each has its own direction and window h) with at least
          12 full-window episodes in backtest/live/unusual_episodes.json. Closes only (the live ladder fires on intraday highs/lows).
RULES (sizes 20/30/30/20, L1 sells 20%, L2 the rest, time exit at h; condition levels are LEAVE-ONE-OUT from the study's other episodes,
       house time weights)
  A  fixed      takes +4/8/12/16%, stops -3/-6%                         (today's house rule)
  B  hold       hold to h
  C  cond_v1    takes at the 25/50/70/85th pct of the favourable excursion, stops at the 30th/10th pct of the adverse one, pace exit at h/2
  D  cond_high  takes at the 50/65/80/90th pct, stops 30th/10th, no pace exit
  E  cond_hp    as D plus the pace exit
  F  stops_only stops 30th/10th pct, no takes, time exit
  G  sigma      takes at 0.5/1/1.5/2 sd of the study's h-session return, stops at 0.6/1.2 sd (the futures/ratio rule, applied to everything)
SCORE     per idea the time-weighted average return per episode for each rule; across ideas: mean, median, share of ideas where the rule beats
          hold and beats fixed, paired t-test vs hold and vs fixed (ideas overlap in time and asset: the t-stats are optimistic), and the same
          on episodes since 2025-01-01 only.
DECISION  a rule replaces the fixed ladder only if it beats BOTH hold and fixed on the mean across ideas, in the full sample AND since 2025.
"""
import json, math, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import tw_model as TW
import condition_ladder as CL

S = json.loads((ROOT / "backtest/live/unusual_strategy.json").read_text(encoding="utf-8"))
E = json.loads((ROOT / "backtest/live/unusual_episodes.json").read_text(encoding="utf-8"))["eps"]


def lv_cond(P, qt, qs, pace):
    w = [TW.tw(d) for d, _ in P]
    mfe = [max(p) for _, p in P]; mae = [min(p) for _, p in P]
    step = float(np.median([abs(p[0]) for _, p in P])) * 0.4
    tk, last = [], 0.0
    for q in qt:
        v = max(CL.wq(mfe, w, q), last + step, step); tk.append(v); last = v
    l1 = min(CL.wq(mae, w, qs[0]), -step); l2 = min(CL.wq(mae, w, qs[1]), l1 - step)
    h = len(P[0][1]); mid = math.ceil(h / 2)
    return dict(tk=tk, l1=l1, l2=l2, mid=mid if pace else None, pace=CL.wq([p[mid - 1] for _, p in P], w, .25) if pace else None)


def lv_sigma(P):
    sd = float(np.std([p[-1] for _, p in P])) or 1.0
    return dict(tk=[sd * k for k in (.5, 1, 1.5, 2)], l1=-.6 * sd, l2=-1.2 * sd, mid=None, pace=None)


NOTAKE = [1e9] * 4
RULES = {
    "A_fixed": lambda P: dict(tk=[4, 8, 12, 16], l1=-3, l2=-6, mid=None, pace=None),
    "B_hold": None,
    "C_cond_v1": lambda P: lv_cond(P, (.25, .5, .7, .85), (.30, .10), True),
    "D_cond_high": lambda P: lv_cond(P, (.5, .65, .8, .9), (.30, .10), False),
    "E_cond_hp": lambda P: lv_cond(P, (.5, .65, .8, .9), (.30, .10), True),
    "F_stops_only": lambda P: {**lv_cond(P, (.5, .65, .8, .9), (.30, .10), False), "tk": NOTAKE},
    "G_sigma": lv_sigma,
}

ideas = S.get("ideas") or S.get("trades") or S.get("rows") or []
res = {k: [] for k in RULES}; res_r = {k: [] for k in RULES}; used = 0; seen = set()
for i in ideas:
    t, lens, d, h = i.get("t"), i.get("lens"), i.get("dir"), i.get("h")
    if not (t and lens and d and h) or (t, lens, d, h) in seen: continue
    seen.add((t, lens, d, h))
    P = CL.paths(E.get(f"{t}|{lens}") or [], 1 if d == "long" else -1, int(h))
    if len(P) < 12: continue
    used += 1
    out = {k: [] for k in RULES}; wts = []
    for j, (dt, p) in enumerate(P):
        rest = P[:j] + P[j + 1:]
        for k, f in RULES.items():
            out[k].append(p[-1] if f is None else CL.run(p, f(rest), len(p)))
        wts.append(TW.tw(dt))
    rec = [j for j, (dt, _) in enumerate(P) if dt >= "2025-01-01"]
    for k in RULES:
        res[k].append(float(np.average(out[k], weights=wts)))
        res_r[k].append(float(np.mean([out[k][j] for j in rec])) if len(rec) >= 3 else np.nan)


def summary(R, label):
    print(f"\n== {label} ==")
    hold, fix = np.array(R["B_hold"]), np.array(R["A_fixed"])
    ok = ~np.isnan(hold)
    print(f"{'rule':14}{'mean':>8}{'median':>8}{'beats hold':>12}{'t vs hold':>10}{'beats fixed':>12}{'t vs fixed':>11}")
    out = {}
    for k in RULES:
        v = np.array(R[k])[ok]; dh = v - hold[ok]; df = v - fix[ok]
        th = dh.mean() / (dh.std(ddof=1) / math.sqrt(len(dh))) if dh.std() > 0 else 0
        tf = df.mean() / (df.std(ddof=1) / math.sqrt(len(df))) if df.std() > 0 else 0
        out[k] = dict(mean=round(v.mean(), 3), median=round(float(np.median(v)), 3), beats_hold=round(float(np.mean(dh > 0)) * 100), t_hold=round(th, 2),
                      beats_fixed=round(float(np.mean(df > 0)) * 100), t_fixed=round(tf, 2))
        print(f"{k:14}{v.mean():>8.3f}{np.median(v):>8.3f}{np.mean(dh > 0) * 100:>11.0f}%{th:>10.2f}{np.mean(df > 0) * 100:>11.0f}%{tf:>11.2f}")
    return out


print(f"ideas tested: {used} (of {len(seen)} distinct)")
full = summary(res, "all episodes, time-weighted, % per trade")
recent = summary(res_r, "episodes since 2025-01-01, unweighted")
win = [k for k in RULES if k not in ("A_fixed", "B_hold") and full[k]["mean"] > max(full["A_fixed"]["mean"], full["B_hold"]["mean"])
       and recent[k]["mean"] > max(recent["A_fixed"]["mean"], recent["B_hold"]["mean"])]
verdict = ("REPLACE the fixed ladder with " + ", ".join(win)) if win else "NO rule beats both hold and fixed in both samples - keep the fixed ladder"
print("\nVERDICT:", verdict)
(ROOT / "reports/condition_ladder_test_2026-11-24.json").write_text(json.dumps(dict(ideas=used, full=full, since_2025=recent, verdict=verdict), indent=1), encoding="utf-8")
