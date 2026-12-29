"""Distributional diagnostics for an event study. Report-only.

Hit rate treats a -0.1% miss and a -12% miss as the same outcome. These scores
compare the shape of the forward-return distribution, not just its sign.

Walk-forward CRPS skill
  At each scored event the forecast is the empirical distribution of returns
  that were already fully realized before that event. The signal forecast uses
  prior events of the same rule. The base forecast uses prior unconditional
  returns of the same instrument and horizon. Skill = 1 - CRPS_signal / CRPS_base.
  Positive skill means the signal distribution was closer to what happened.
  Nothing here is a pass/fail gate.

PIT
  The probability integral transform of the realized return under the
  walk-forward signal forecast. A calibrated forecast has PIT values that are
  uniform on [0, 1]. The check reports the mean, the share in each tail decile,
  and a Kolmogorov-Smirnov distance to uniform. It does not change a verdict.
"""
from __future__ import annotations

import math


def crps_empirical(samples, y):
    """CRPS of an empirical forecast (the sample values) against one realization.

    Uses the sorted O(n log n) identity. An empty sample returns None.
    """
    xs = sorted(float(x) for x in samples)
    n = len(xs)
    if n == 0 or y is None:
        return None
    y = float(y)
    term1 = sum(abs(x - y) for x in xs) / n
    # 0.5 * mean |Xi - Xj| = (1/n^2) * sum_{i=1..n} (2i - n - 1) * x_(i)   (1-based i)
    acc = 0.0
    for i, x in enumerate(xs, start=1):
        acc += (2 * i - n - 1) * x
    term2 = acc / (n * n)
    return term1 - term2


def crps_skill(signal_crps, base_crps):
    """1 - mean(signal CRPS) / mean(base CRPS). None if the base score is missing or 0."""
    if not signal_crps or not base_crps:
        return None
    ms = sum(signal_crps) / len(signal_crps)
    mb = sum(base_crps) / len(base_crps)
    if mb == 0:
        return None
    return 1.0 - ms / mb


def pit_value(samples, y):
    """Mid-rank PIT: share of the forecast strictly below y, plus half the ties."""
    xs = [float(x) for x in samples]
    n = len(xs)
    if n == 0 or y is None:
        return None
    y = float(y)
    below = sum(1 for x in xs if x < y)
    ties = sum(1 for x in xs if x == y)
    return (below + 0.5 * ties) / n


def ks_uniform(pits):
    """Kolmogorov-Smirnov distance of PIT values from Uniform(0, 1)."""
    xs = sorted(float(p) for p in pits if p is not None)
    n = len(xs)
    if n == 0:
        return None
    d = 0.0
    for i, x in enumerate(xs, start=1):
        d = max(d, abs(i / n - x), abs(x - (i - 1) / n))
    return d


def pit_summary(pits):
    xs = [float(p) for p in pits if p is not None]
    n = len(xs)
    if n == 0:
        return {"n": 0, "mean": None, "tail_low": None, "tail_high": None, "ks": None,
                "calibrated": None}
    mean = sum(xs) / n
    tail_low = sum(1 for p in xs if p <= 0.10) / n
    tail_high = sum(1 for p in xs if p >= 0.90) / n
    ks = ks_uniform(xs)
    # Descriptive only. A small sample cannot support a calibration claim, and
    # this flag is never read by a pass/fail rule.
    calibrated = bool(n >= 20 and ks is not None and ks <= 1.36 / math.sqrt(n)
                      and 0.40 <= mean <= 0.60)
    return {"n": n, "mean": round(mean, 4), "tail_low": round(tail_low, 4),
            "tail_high": round(tail_high, 4), "ks": None if ks is None else round(ks, 4),
            "calibrated": calibrated}


def walk_forward_scores(events, base, horizon, min_signal=8, min_base=30):
    """Walk-forward CRPS and PIT.

    events: iterable of (session_index, forward_return), any order.
    base: iterable of (session_index, forward_return) for the unconditional sample.
    horizon: sessions until the forward return is known. A return observed at
      index j is usable for an event at index i only when j + horizon < i,
      so the forecast never sees a window that is still open, and never sees
      the event itself.
    """
    horizon = int(horizon)
    ev = sorted((int(i), float(r)) for i, r in events if r is not None)
    base = sorted((int(i), float(r)) for i, r in base if r is not None)
    sig_crps, base_crps, pits = [], [], []
    scored = 0
    skipped = 0
    b_ptr = 0
    base_hist = []
    # prior completed event returns, added once their window has closed
    pending = []
    sig_hist = []
    e_ptr = 0
    for i, y in ev:
        while e_ptr < len(ev) and ev[e_ptr][0] + horizon < i:
            sig_hist.append(ev[e_ptr][1])
            e_ptr += 1
        while b_ptr < len(base) and base[b_ptr][0] + horizon < i:
            base_hist.append(base[b_ptr][1])
            b_ptr += 1
        if len(sig_hist) < min_signal or len(base_hist) < min_base:
            skipped += 1
            continue
        cs = crps_empirical(sig_hist, y)
        cb = crps_empirical(base_hist, y)
        pit = pit_value(sig_hist, y)
        if cs is None or cb is None or pit is None:
            skipped += 1
            continue
        sig_crps.append(cs)
        base_crps.append(cb)
        pits.append(pit)
        scored += 1
    skill = crps_skill(sig_crps, base_crps)
    return {
        "n_scored": scored,
        "n_skipped": skipped,
        "min_signal": min_signal,
        "min_base": min_base,
        "crps_signal": None if not sig_crps else round(sum(sig_crps) / len(sig_crps), 6),
        "crps_base": None if not base_crps else round(sum(base_crps) / len(base_crps), 6),
        "crps_skill": None if skill is None else round(skill, 4),
        "pit": pit_summary(pits),
        "report_only": True,
    }
