"""payoff_route.py - the SIZE-OF-MOVE second route for the trade-idea feeds (Brad 2026-11-29: "if we have a 55% chance vs 52% on a buy
signal it might not qualify ... what if a high enough % of those upmoves are statistically significant?"  ->  "build option 2 with 1,
ledger only first").

The house odds test (tw_model.truth: +5 pts over the weighted base, one-sided p < 0.10) only counts HOW OFTEN a signal finished the right
way. This module asks the size question two ways, for a signal that FAILED the odds test:
  option 1  MEDIAN  - the signal's time-weighted median favourable move vs the same statistic on random dates (the Query Machine's payoff test,
                      qcPayoff, adapted to the house weights).
  option 2  SIZE    - split the outcomes: is the average WIN bigger than a normal win, and is the average LOSS smaller than a normal loss?
                      Both time-weighted, each vs the same statistic on random dates.
RANDOM DATES (the null): n dates drawn from the name's own sessions, MATCHED TO THE SIGNAL'S ERA MIX (as many from 2026, from Tariffs->2025,
from Apr 2023->Tariffs and from earlier as the signal has), so the 10/8/6/1 weights compare like-for-like and a signal that simply sits in the
2026 tape is not credited for the tape. Draws keep the feed's own episode spacing (`gap`). Two-sided p, seeded from the idea, so the same
study gives the same p.
PASS (second route): the odds test failed, the signal still wins at least as often as normal (edge >= 0, Brad's 55-vs-52 case) and its
time-weighted median is favourable, AND
  median route: option-1 p < 0.10 with the signal above the random dates, or
  size route:   average win bigger at p < 0.10, the average loss NOT significantly worse (loss p >= 0.10 or smaller than normal),
                and the whole time-weighted average above the random dates' (bigger losses must not cancel the bigger wins).
LEDGER ONLY: passes go to web/data/payoff_route_<feed>.json -> idea_feeds LEDGER_ONLY -> the idea ledger. No size, no card, no Flash, no
funnel, no Testing Hub. Promotion needs Brad after the forward record says it pays (day-one placebo rates: CLAUDE.md, SECOND ROUTE).
"""
import json, math, zlib
from datetime import datetime
from pathlib import Path

import numpy as np

import tw_model as TWM

DATA = Path(__file__).resolve().parent / "web" / "data"
SIMS = 1000
P_MAX = 0.10
ERAS = [10, 8, 6, 1]                     # tw_model weights, newest first


def _seed(s):
    return zlib.crc32(s.encode()) & 0xFFFFFFFF


def _wmed_rows(V, W):
    """weighted median of each row of V (S x n) with weights W (S x n)."""
    o = np.argsort(V, axis=1)
    v = np.take_along_axis(V, o, 1); w = np.take_along_axis(W, o, 1)
    cw = np.cumsum(w, 1); half = cw[:, -1:] * 0.5
    k = (cw < half).sum(1)
    return v[np.arange(len(V)), np.minimum(k, V.shape[1] - 1)]


def _wmean_mask(V, W, M):
    s = (W * M).sum(1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(s > 0, (W * V * M).sum(1) / np.where(s > 0, s, 1), np.nan)


def _p2(sims, obs):
    sims = sims[np.isfinite(sims)]
    if len(sims) < 100 or obs is None or not np.isfinite(obs): return None, None
    hi = int((sims >= obs).sum()); lo = int((sims <= obs).sum())
    return float(min(1.0, 2 * (min(hi, lo) + 1) / (len(sims) + 1))), float(np.median(sims))


def _wstat(fav, w, mask=None):
    if mask is not None: fav, w = fav[mask], w[mask]
    return float((fav * w).sum() / w.sum()) if len(fav) and w.sum() > 0 else None


def route(sig, pool, sg, gap=0, seed="", odds_failed=True):
    """sig / pool = [(date 'YYYY-MM-DD', % price move over the horizon)] for the signal's episodes and for every session of the name at the same
    horizon; sg = +1 long / -1 short; gap = the feed's episode spacing (a draw keeps dates > gap sessions apart within an era).
    -> dict(n, win, base, edge, med, med_cmp, med_p, avg_win, win_cmp, win_p, avg_loss, loss_cmp, loss_p, exp, exp_cmp, routes, passes) or None."""
    if not sig or not pool: return None
    sd = [str(d)[:10] for d, _ in sig]; sv = np.array([v for _, v in sig], float) * sg
    sw = np.array([TWM.tw(d) for d in sd], float)
    pd_ = [str(d)[:10] for d, _ in pool]; pv = np.array([v for _, v in pool], float) * sg
    pw = np.array([TWM.tw(d) for d in pd_], float)
    ok = np.isfinite(pv); pv, pw = pv[ok], pw[ok]
    n = len(sv)
    if n < 2 or len(pv) < 2 * n: return None
    # observed (time-weighted, favourable to the trade)
    win = float(sw[sv > 0].sum() / sw.sum() * 100)
    base = float(pw[pv > 0].sum() / pw.sum() * 100)
    med = TWM.wpct(list(sv), list(sw), .5)
    aw = _wstat(sv, sw, sv > 0); al = _wstat(sv, sw, sv <= 0); ex = _wstat(sv, sw)
    # era-matched draws
    rng = np.random.default_rng(_seed(seed))
    cols_v, cols_w = [], []
    for e in ERAS:
        k = int((sw == e).sum())
        if not k: continue
        P = pv[pw == e]; L = len(P)
        Lr = L - (k - 1) * gap                                    # uniform non-overlapping k-subsets: sample k of Lr, then spread by i * gap
        if Lr < 2 * k: return None                                # the era cannot hold k fresh, spaced dates: no test
        pick = np.sort(np.argpartition(rng.random((SIMS, Lr)), k - 1, axis=1)[:, :k], axis=1) + np.arange(k) * gap
        cols_v.append(P[pick]); cols_w.append(np.full((SIMS, k), float(e)))
    V = np.concatenate(cols_v, 1); W = np.concatenate(cols_w, 1)
    med_p, med_cmp = _p2(_wmed_rows(V, W), med)
    win_p, win_cmp = _p2(_wmean_mask(V, W, V > 0), aw) if aw is not None else (None, None)
    loss_p, loss_cmp = _p2(_wmean_mask(V, W, V <= 0), al) if al is not None else (None, None)
    exp_cmp = float(np.median((V * W).sum(1) / W.sum(1)))
    edge = round(win) - round(base)
    gate = odds_failed and edge >= 0 and med > 0
    routes = []
    if gate and med_p is not None and med_p < P_MAX and med > med_cmp: routes.append("median")
    loss_worse = loss_p is not None and loss_p < P_MAX and al < loss_cmp
    # size route also needs the whole average to beat random dates: a volatile state (stretched lows) makes BOTH wins and losses bigger,
    # and a bigger-wins read that bigger losses cancel is not an edge (placebo check 2026-11-29)
    if gate and win_p is not None and win_p < P_MAX and aw > win_cmp and not loss_worse and ex is not None and ex > exp_cmp: routes.append("size")
    r2 = lambda x, d=2: None if x is None else round(float(x), d)
    return dict(n=n, win=round(win), base=round(base), edge=edge, med=r2(med), med_cmp=r2(med_cmp), med_p=r2(med_p, 4),
                avg_win=r2(aw), win_cmp=r2(win_cmp), win_p=r2(win_p, 4), avg_loss=r2(al), loss_cmp=r2(loss_cmp), loss_p=r2(loss_p, 4),
                exp=r2(ex), exp_cmp=r2(exp_cmp), routes=routes, passes=bool(routes))


def read(r):
    """one plain line for a ledger row / page."""
    s = f"{r['win']}% vs {r['base']}% normal ({r['edge']:+d} pts, fails the odds test); median {r['med']:+.2f}% vs {r['med_cmp']:+.2f}% (p {r['med_p']:.3f})"
    if r.get("avg_win") is not None and r.get("win_p") is not None: s += f"; avg win {r['avg_win']:+.2f}% vs {r['win_cmp']:+.2f}% (p {r['win_p']:.3f})"
    if r.get("avg_loss") is not None and r.get("loss_p") is not None: s += f"; avg loss {r['avg_loss']:+.2f}% vs {r['loss_cmp']:+.2f}% (p {r['loss_p']:.3f})"
    return s + " -> " + (" + ".join(r["routes"]) + " route" if r["routes"] else "no pass")


class Collector:
    """one per feed run: add() each failed-odds horizon that passes, write() keeps the best horizon per name + direction (largest
    expectancy over random dates) and drops any name the feed already lists on the odds route."""
    def __init__(self, feed, label):
        self.feed, self.label, self.rows, self.tested, self.passed = feed, label, {}, 0, 0

    def add(self, t, direction, h, signal, r, px=None, extra=None):
        self.tested += 1
        if not r or not r["passes"]: return
        self.passed += 1
        k = (t, direction); score = (r["exp"] or 0) - (r["exp_cmp"] or 0)
        if k not in self.rows or score > self.rows[k]["score"]:
            self.rows[k] = dict(t=t, dir=direction, h=int(h), signal=signal, px=px, score=round(score, 3),
                                win=r["win"], base=r["base"], n=r["n"], med=r["med"], edge=r["edge"], routes=r["routes"],
                                test=r, read=read(r), **(extra or {}))

    def write(self, asof, listed=()):
        listed = set(listed)
        ideas = sorted((v for k, v in self.rows.items() if f"{k[0]}|{k[1]}" not in listed), key=lambda x: -x["score"])
        out = {"asof": str(asof)[:10], "feed": self.feed, "label": self.label, "built": datetime.now().strftime("%Y-%m-%d %H:%M"),
               "rule": "fails the odds test; edge >= 0 and median favourable; median vs era-matched random dates p < 0.10, OR avg win bigger p < 0.10 "
                       "with the avg loss not significantly worse. Time-weighted 10/8/6/1. LEDGER ONLY - no size, no desk route.",
               "tested": self.tested, "passed_horizons": self.passed, "ideas": ideas}
        (DATA / f"payoff_route_{self.feed}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
        print(f"payoff route ({self.label}): {len(ideas)} second-route idea(s); {self.passed} of {self.tested} failed-odds horizons passed -> payoff_route_{self.feed}.json")
        return out
