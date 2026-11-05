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


# HOUSE BAND (Brad 2026-10-17, adopted from the Risk Briefing; replaces the 3.5-7.5% Kelly clamp): the Blend = average of quarter-Kelly
# f/4 and the adapted Brier 1.32 x e x b, each CAPPED at 7.5% as before but with the FLOORS REMOVED (they made a skip impossible), both > 0, picks a size tier at 1x: < 1% skip | 1-3% -> 2% | 3-5% -> 4% | >= 5% -> 6%;
# 7% NAV is the hard cap for any single trade (adds / overrides included). The Portfolio Margin dial multiplies these once the PM account is live.
BAND_SKIP, BAND_CAP = .01, .07
BAND = [(.01, .02), (.03, .04), (.05, .06)]          # (Blend from, size)
def house_size(blend_raw):
    """tier size (fraction of NAV) for an unclamped Blend; 0 = no trade."""
    if blend_raw < BAND_SKIP: return 0.0
    s = 0.0
    for lo, sz in BAND:
        if blend_raw >= lo: s = sz
    return min(s, BAND_CAP)
def tier_name(sz): return {0.0: "skip", .02: "probe", .04: "standard", .06: "full"}.get(round(sz, 2), f"{sz*100:.0f}%")
def blend_size(win, base, n, med, nav=1_250_000):
    """desk sizing (house band). BRIER ONLY since 2026-11-02 (Brad: 'switch to Brier'): blend_raw = the Brier estimate (edge over the name's base
    x payoff, small-sample shrink, capped 7.5%), blend = its house-band TIER SIZE to trade (fraction of NAV, 0 = no trade). The field keeps the
    name 'blend' because ~20 readers use it as 'the desk size'. kelly is still computed - for reference only, it no longer gates or sizes.
    Why: Auto Zone twin books Sep 25 - Oct 9 - the 118 ideas Kelly took that Brier refused lost $298k (49% win); the 107 Brier took that the
    Kelly+Brier Blend refused made $45k (58% win); on shared ideas the size made no difference."""
    p = (win / 100 * n + 12.5) / (n + 25); b = min(med, 8) / 3
    f = p - (1 - p) / b if b > 0 else -1
    kq = min(f / 4, .075) if f > 0 else 0.0
    e = (win - base) / 100 * n / (n + 25)
    bq = min(1.32 * e * b, .075) if e > 0 and b > 0 else 0.0
    raw = bq if bq > 0 else 0.0                                      # BRIER ONLY (Brad 2026-11-02, 'switch to Brier'): the desk size = the house band on Brier alone; Kelly is shown for reference only
    sz = house_size(raw)
    return dict(kelly=round(kq, 4), brier=round(bq, 4), blend_raw=round(raw, 4), blend=sz, tier=tier_name(sz), kelly_f=round(f, 3))


# RECENCY FOCUS (Brad 2026-11-05, "apply the recency focus" to every feed - the Query Machine's Focus > button, Nov 3): the idea's own
# episodes split at FOCUS_START (Brad's Oct 30 2023 stop point) into RECENT and OLDER, each judged UNWEIGHTED against ITS OWN period's
# normal (every session of that period), so recent bull drift is never counted as edge. Net change = recent edge - older edge, tested
# two-proportion (approximate, each period's normal treated as known) - same arithmetic as query_machine.py compareHtml. Display only:
# the house test above still decides pass / size.
FOCUS_START, FOCUS_LABEL = "2023-10-30", "Oct 30 2023"
FOCUS_MIN_N = 5


def focus(ev, base, sg, start=FOCUS_START):
    """ev / base = [(date, % move)] for the signal's episodes and for every session (same horizon); sg = +1 long / -1 short.
    -> dict(recent={n, win, base, edge, med, tested, p}, older={...}, change, p_change, read) or None."""
    def side(rows, brows):
        if not rows or not brows: return None
        n = len(rows); win = sum(1 for _, v in rows if v * sg > 0) / n * 100
        bw = sum(1 for _, v in brows if v * sg > 0) / len(brows) * 100
        ok, edge, p = truth(win, bw, n)
        fav = sorted(v * sg for _, v in rows)
        return dict(n=n, win=round(win), base=round(bw), edge=edge, med=round(fav[n // 2] if n % 2 else (fav[n // 2 - 1] + fav[n // 2]) / 2, 2),
                    tested=bool(ok), p=round(p, 3))
    s = str(start)[:10]
    R = side([x for x in ev if str(x[0])[:10] >= s], [x for x in base if str(x[0])[:10] >= s])
    O = side([x for x in ev if str(x[0])[:10] < s], [x for x in base if str(x[0])[:10] < s])
    if R is None and O is None: return None
    out = dict(start=s, label=FOCUS_LABEL if s == FOCUS_START else s, recent=R, older=O, change=None, p_change=None)
    if R and O:
        d = R["edge"] - O["edge"]; out["change"] = d
        if min(R["n"], O["n"]) >= FOCUS_MIN_N:            # a change is only TESTED with 5+ episodes on each side (n1 at 100% has no variance)
            pa, pb = (O["win"] / 100 * O["n"] + 1) / (O["n"] + 2), (R["win"] / 100 * R["n"] + 1) / (R["n"] + 2)   # Agresti-adjusted for the s.e.
            se = math.sqrt(pa * (1 - pa) / O["n"] + pb * (1 - pb) / R["n"]) * 100
            out["p_change"] = round(min(1.0, math.erfc(abs(d) / se / math.sqrt(2))), 3) if se > 0 else None
    if not R: out["read"] = "no episodes since " + out["label"]
    elif R["tested"]: out["read"] = "recent passes on its own"
    elif R["edge"] >= EDGE_MIN: out["read"] = "recent agrees (untested)"
    elif R["edge"] <= -EDGE_MIN: out["read"] = "recent disagrees"
    else: out["read"] = "recent shows no edge"
    if out["p_change"] is not None and out["p_change"] < P_MAX:
        out["read"] += " - pattern changed (p " + f"{out['p_change']:.2f})"
    return out


def focus_txt(f):
    """one-line plain read for cards / briefs."""
    if not f: return ""
    R, O = f.get("recent"), f.get("older")
    s = f"Since {f['label']}: "
    s += (f"{R['win']}% vs {R['base']}% normal ({R['edge']:+d} pts, n{R['n']})" if R else "no episodes")
    if O: s += f" | before: {O['win']}% vs {O['base']}% ({O['edge']:+d} pts, n{O['n']})"
    if f.get("change") is not None:
        s += f" | net {f['change']:+d} pts" + (f" (p {f['p_change']:.2f})" if f.get("p_change") is not None else " (too few episodes to test the change)")
    return s + " - " + f["read"]
