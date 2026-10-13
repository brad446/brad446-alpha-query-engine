"""tw_model.py - the house TIME-WEIGHTED analog model + truth test (Brad 2026-10-12), shared by the primary feeds.

Every historical analog counts by WHEN it happened: 2026-01-01+ = 10, Tariffs (2025-04-01) = 8, 2023-04-01 = 6, earlier = 1.
Win rate, median, p25/p75 AND the unconditional base rate use the same weights, so edge-over-base is like-for-like. The
effective n (Kish) shrinks on purpose - recency = regime capture (Brad). An idea PASSES when its win-rate edge over the
weighted base is >= +5 pts AND the one-sided p < 0.10 on the effective n.
daily_testing.py / weekly_testing.py carry inline copies of the same constants; range_close.py imports this module.
"""
import math

TW = [("2026-01-01", 10), ("2025-04-01", 8), ("2023-04-01", 6)]
TW_PRE = 1
EDGE_MIN, P_MAX = 5, 0.10
TW_LABEL = "weights 1 / 6 / 8 / 10 - pre-Apr 2023 / Apr 2023 to Tariffs / Tariffs to 2025 / 2026 to now"


def tw(dt):
    dt = str(dt)[:10]
    for d0, w in TW:
        if dt >= d0:
            return w
    return TW_PRE


def wpct(vals, wts, q):
    o = sorted(zip(vals, wts)); tot = sum(w for _, w in o); acc = 0.0
    for v, w in o:
        acc += w
        if acc >= q * tot:
            return v
    return o[-1][0]


def wstats(vals, wts, sg):
    """weighted read of outcomes signed for the trade (sg = +1 long / -1 short):
    (favm, favw, p25, p75 on the RAW price move, effective n)."""
    tot = sum(wts); fav = [v * sg for v in vals]
    favw = sum(w for v, w in zip(fav, wts) if v > 0) / tot * 100
    return (wpct(fav, wts, .5), favw, wpct(vals, wts, .25), wpct(vals, wts, .75), tot * tot / sum(w * w for w in wts))


def truth(favw, bfw, neff):
    """(passes, edge pts, one-sided p) - edge >= EDGE_MIN pts over the weighted base and p < P_MAX on the effective n."""
    z = (favw - bfw) / 100 / math.sqrt(max(bfw / 100 * (1 - bfw / 100), 1e-9) / max(neff, 1e-9))
    p = 0.5 * math.erfc(z / math.sqrt(2))
    edge = round(favw) - round(bfw)
    return (edge >= EDGE_MIN and p < P_MAX), edge, p


def blend_size(win, base, n, med, nav=1_250_000):
    """desk Kelly + Brier Blend (house constants): returns dict(kelly, brier, blend) as fractions of NAV; 0 = no trade."""
    p = (win / 100 * n + 12.5) / (n + 25); b = min(med, 8) / 3
    f = p - (1 - p) / b if b > 0 else -1
    kq = min(max(f / 4, .035), .075) if f > 0 else 0.0
    e = (win - base) / 100 * n / (n + 25)
    bq = min(max(1.32 * e * b, .01), .075) if e > 0 and b > 0 else 0.0
    bl = (kq + bq) / 2 if kq > 0 and bq > 0 else 0.0
    return dict(kelly=round(kq, 4), brier=round(bq, 4), blend=round(bl, 4), kelly_f=round(f, 3))
