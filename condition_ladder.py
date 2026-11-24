"""condition_ladder.py - the 20/30/30/20 ladder set by each position's OWN study (Brad 2026-11-24: 'the profit loss mechanism is tied to the
expected outcome ... measured against the study and the history of each unique query and asset', replacing fixed +4/8/12/16 / -3/-6).

From the study's episodes (the same trigger on the same asset, each a path of closes in % from the trigger close, sessions 1..h) with the house
time weights (tw_model.tw):
  TAKES  T1..T4 = the favourable excursion reached by 75% / 50% / 30% / 15% of episodes within h (sell 20/30/30/20%).
  STOPS  L1 = the adverse excursion 30% of episodes reached (sell 20%); L2 = the one only 10% reached (thesis failed: sell the rest).
  PACE   at session ceil(h/2), a position behind the study's 25th-percentile path exits (behind schedule).
  TIME   exit the balance at h.
  CHECK  leave-one-out replay on the same episodes: condition ladder vs the fixed 4/8/12/16 ladder vs holding to h (closes only).
Floors: a rung closer than 0.4 x the study's median one-session move is pushed out to it, so noise does not trigger it.
"""
import math
import numpy as np
import tw_model as TW

Q_TAKE = (0.25, 0.50, 0.70, 0.85)       # quantiles of the favourable excursion: reached by 75/50/30/15% of episodes
Q_STOP = (0.30, 0.10)                   # quantiles of the adverse excursion: 30% / 10% of episodes reached it
FR = (0.2, 0.3, 0.3, 0.2)


def wq(vals, wts, q):
    o = sorted(zip(vals, wts)); tot = sum(w for _, w in o); acc = 0.0
    for v, w in o:
        acc += w
        if acc >= q * tot: return v
    return o[-1][0]


def paths(eps, sg, h):
    """[(date, [fav% day1..h])] for episodes with a full window, signed so + is in the trade's favour."""
    out = []
    for e in eps:
        p = e[1:h + 1]
        if len(p) == h and all(x is not None for x in p): out.append((e[0], [x * sg for x in p]))
    return out


def levels(P):
    """take / stop levels (% in the trade's favour, stops negative) + the pace line, from signed paths."""
    if len(P) < 8: return None
    w = [TW.tw(d) for d, _ in P]
    mfe = [max(p) for _, p in P]; mae = [min(p) for _, p in P]
    step = float(np.median([abs(p[0]) for _, p in P])) * 0.4
    tk, last = [], 0.0
    for q in Q_TAKE:
        v = max(wq(mfe, w, q), last + step, step)              # q-quantile of the best favourable close = reached by (1 - q) of episodes
        tk.append(round(v, 2)); last = v
    l1 = min(wq(mae, w, Q_STOP[0]), -step); l2 = min(wq(mae, w, Q_STOP[1]), l1 - step)
    h = len(P[0][1]); mid = math.ceil(h / 2)
    pace = wq([p[mid - 1] for _, p in P], w, 0.25)
    med = [round(wq([p[d] for _, p in P], w, 0.5), 2) for d in range(h)]
    return dict(tk=tk, l1=round(l1, 2), l2=round(l2, 2), mid=mid, pace=round(pace, 2), median_path=med, n=len(P))


def run(path, lv, h):
    """one episode through a ladder (closes only); returns % of position earned."""
    sold, pnl, ti, l1d = 0.0, 0.0, 0, False
    for d, x in enumerate(path, 1):
        while ti < 4 and x >= lv["tk"][ti]: pnl += FR[ti] * lv["tk"][ti]; sold += FR[ti]; ti += 1
        if sold >= .999: return pnl
        if not l1d and x <= lv["l1"]: q = min(.2, 1 - sold); pnl += q * x; sold += q; l1d = True      # closes only: a stop fills at the close that fired it (QC 2026-11-24: filling at the level was look-ahead)
        if x <= lv["l2"]: return pnl + (1 - sold) * x
        if lv.get("mid") and d == lv["mid"] and x < lv["pace"]: return pnl + (1 - sold) * x
    return pnl + (1 - sold) * path[-1]


def check(P):
    """leave-one-out: each episode run through levels built from the OTHER episodes; vs fixed 4/8/12/16 / -3/-6, vs hold."""
    cond, fixed, hold, w = [], [], [], []
    FIX = dict(tk=[4, 8, 12, 16], l1=-3, l2=-6, mid=None, pace=None)
    for i, (d, p) in enumerate(P):
        lv = levels(P[:i] + P[i + 1:])
        if not lv: continue
        cond.append(run(p, lv, len(p))); fixed.append(run(p, FIX, len(p))); hold.append(p[-1]); w.append(TW.tw(d))
    if not cond: return None
    st = lambda v: dict(avg=round(float(np.average(v, weights=w)), 2), win=round(100 * float(np.average([x > 0 for x in v], weights=w))))
    return dict(n=len(cond), condition=st(cond), fixed_4_8_12_16=st(fixed), hold=st(hold))
