"""Honest event-study statistics for one query.

Brad's flow: a query flags unusual days, weeks, or months in one asset or a
ratio, then we measure what happened next. This module does the measuring.

    python study_stats.py --demo
    python study_stats.py --symbol QQQ --down 3
    python study_stats.py --symbol QQQ/SPY --ma 65 --below 3
    python study_stats.py --catalog
    python study_stats.py --catalog --json catalog_honest.json
    python study_stats.py --symbol QQQ --rank 5 --tail 5 --side bottom
    python study_stats.py --symbol CL=F --z 63 --above 2

The same rules are ported in web/study_panel.js for the Query Machine page.
Keep the two together: tests_study_stats.py checks both.

What "an edge" means here
  All History has at least 10 non-overlapping episodes, the hit rate beats that
  window's own base rate by 5 points or more, the later holdout has the same
  sign, the Benjamini-Hochberg q across every window and horizon in THIS
  question is at or under 0.20, and every regime with at least 10 episodes
  shows that same direction. Anything short of that is not called an edge.
  A sample under 10 episodes is a small sample, full stop.

Holdout
  Discover on sessions before 2023-01-01 and validate on sessions from that
  date on, the same split ma_stretch_lab uses. A regime that does not sit on
  both sides of that date is split 60/40 in time instead, and the report says so.

Multiple testing
  q is the Benjamini-Hochberg adjustment used in ma_stretch_lab.group_tests
  (step-up, q <= 0.20). It is applied to the discovery-sample p-values of every
  window and every horizon in the question. It does not know about other questions.

Episodes
  Signal days within the episode gap are one event. Events closer than the
  horizon are then dropped so two forward windows cannot overlap. The count
  left is the effective n. An episode is assigned by its event date: a forward
  window that crosses into the next regime still belongs to the regime of the event.

Lookahead
  A fixed percent move uses only the closes it names. A percentile rank uses
  only the returns up through that day (the same rule as the Query Machine's
  return-rank condition). A z-score uses the prior window only, not the day
  being tested and not the future. A week or a month counts only once it has
  closed.
"""
import argparse
import json
import math
import random
import sys
from datetime import date, timedelta
from pathlib import Path

import regimes as regimes_mod

HERE = Path(__file__).resolve().parent

# House bar and the stretch-lab gates. MIN_N is the Query Machine's ENG.MIN_EP.
# N_OOS and Q_MAX are ma_stretch_lab's out-of-sample floor and BH cutoff.
SPLIT = "2023-01-01"
EDGE = 5.0
Q_MAX = 0.20
MIN_N = 10
N_OOS = 8
MIN_BASE = 30
ALPHA_Z = 1.6448536269514722   # standard normal 95th percentile: a 90% two-sided interval
# 90% two-sided t critical values, df = 1..200 (scipy.stats.t.ppf(0.95, df), 4 d.p.).
# The same list lives in web/study_panel.js. Past df 200 the normal z is used.
_T90 = [float(x) for x in (
    "6.3138,2.9200,2.3534,2.1318,2.0150,1.9432,1.8946,1.8595,1.8331,1.8125,1.7959,1.7823,1.7709,1.7613,"
    "1.7531,1.7459,1.7396,1.7341,1.7291,1.7247,1.7207,1.7171,1.7139,1.7109,1.7081,1.7056,1.7033,1.7011,"
    "1.6991,1.6973,1.6955,1.6939,1.6924,1.6909,1.6896,1.6883,1.6871,1.6860,1.6849,1.6839,1.6829,1.6820,"
    "1.6811,1.6802,1.6794,1.6787,1.6779,1.6772,1.6766,1.6759,1.6753,1.6747,1.6741,1.6736,1.6730,1.6725,"
    "1.6720,1.6716,1.6711,1.6706,1.6702,1.6698,1.6694,1.6690,1.6686,1.6683,1.6679,1.6676,1.6672,1.6669,"
    "1.6666,1.6663,1.6660,1.6657,1.6654,1.6652,1.6649,1.6646,1.6644,1.6641,1.6639,1.6636,1.6634,1.6632,"
    "1.6630,1.6628,1.6626,1.6624,1.6622,1.6620,1.6618,1.6616,1.6614,1.6612,1.6611,1.6609,1.6607,1.6606,"
    "1.6604,1.6602,1.6601,1.6599,1.6598,1.6596,1.6595,1.6594,1.6592,1.6591,1.6590,1.6588,1.6587,1.6586,"
    "1.6585,1.6583,1.6582,1.6581,1.6580,1.6579,1.6578,1.6577,1.6575,1.6574,1.6573,1.6572,1.6571,1.6570,"
    "1.6569,1.6568,1.6568,1.6567,1.6566,1.6565,1.6564,1.6563,1.6562,1.6561,1.6561,1.6560,1.6559,1.6558,"
    "1.6557,1.6557,1.6556,1.6555,1.6554,1.6554,1.6553,1.6552,1.6551,1.6551,1.6550,1.6549,1.6549,1.6548,"
    "1.6547,1.6547,1.6546,1.6546,1.6545,1.6544,1.6544,1.6543,1.6543,1.6542,1.6541,1.6541,1.6540,1.6540,"
    "1.6539,1.6539,1.6538,1.6538,1.6537,1.6537,1.6536,1.6536,1.6535,1.6535,1.6534,1.6534,1.6533,1.6533,"
    "1.6532,1.6532,1.6531,1.6531,1.6530,1.6530,1.6530,1.6529,1.6529,1.6528,1.6528,1.6527,1.6527,1.6527,"
    "1.6526,1.6526,1.6525,1.6525"
).split(",")]

NOTE = (
    "Episodes are signal days collapsed within the episode gap, then spaced so the forward windows do not overlap. "
    "The count left is the effective n. An episode is counted in the regime of its event date, even when the forward "
    "window runs into the next regime. Sessions before the first regime are in All History only. "
    "Hit rate is the share of episodes that finished up. The 90% interval on the hit rate is a Wilson interval. "
    "Edge is that hit rate minus the window's own base rate, in points of hit rate, not in the price's units. "
    "The base rate is every session in the window (those windows overlap; it describes a normal session, it is not "
    "an independent sample). The holdout forms the idea on the earlier part of the sample and checks the sign on the "
    "later part: before 2023-01-01 when both sides have episodes, otherwise the first 60% of that window. "
    "q is Benjamini-Hochberg across every window and horizon in this question, on the discovery-sample p-values. "
    "It does not include other questions. Under 10 episodes is a small sample and is not an edge. "
    "A positive edge that clears is a long candidate. A negative edge that clears is a short candidate. "
    "If direction does not clear but the forward range of the close path does, that is a neutral candidate: "
    "a reliably narrower range points to a premium-selling spread, a reliably wider range to a long-volatility structure. "
    "No strike is chosen. The event itself is not a trade."
)


def t_crit(df):
    if df is None or df < 1:
        return None
    if df <= len(_T90):
        return _T90[df - 1]
    return ALPHA_Z


def rdigits(x, d):
    """Half-up rounding. None stays None. Matches the page."""
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    if x != x or math.isinf(x):
        return None
    sign = 1.0 if x >= 0 else -1.0
    # 1e-8 keeps a binary value like 1.005 from rounding the wrong way. The page uses the same nudge.
    return sign * math.floor(abs(x) * (10 ** d) + 0.5 + 1e-8) / (10 ** d)


def median(xs):
    a = sorted(xs)
    n = len(a)
    if not n:
        return None
    if n % 2:
        return a[n // 2]
    return (a[n // 2 - 1] + a[n // 2]) / 2.0


def decluster(indexes, cooldown):
    """Keep an index only when it is more than `cooldown` sessions after the last one kept.

    The Query Machine's episode rule and its horizon rule are both `i - last > gap`.
    """
    kept, last = [], None
    for i in indexes:
        if last is None or i - last > cooldown:
            kept.append(i)
            last = i
    return kept


def wilson(k, n, z=ALPHA_Z):
    """Wilson interval for a proportion. Returns fractions, or (None, None)."""
    if not n:
        return (None, None)
    p = k / n
    z2 = z * z
    den = 1.0 + z2 / n
    centre = (p + z2 / (2.0 * n)) / den
    half = z * math.sqrt(p * (1.0 - p) / n + z2 / (4.0 * n * n)) / den
    return (max(0.0, centre - half), min(1.0, centre + half))


def mean_ci(xs):
    n = len(xs)
    if n < 2:
        return (None, None)
    m = sum(xs) / n
    var = sum((x - m) ** 2 for x in xs) / (n - 1)
    if var < 0:
        return (None, None)
    se = math.sqrt(var / n)
    tc = t_crit(n - 1)
    return (m - tc * se, m + tc * se)


# Lanczos log-gamma, the same coefficients as web/_worker.js binomP, so the
# two-sided binomial p matches the Query Machine (scipy's binomtest, "minlike").
_LG = [676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61503916999185,
       12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7]


def _lgam(x):
    if x < 0.5:
        return math.log(math.pi / math.sin(math.pi * x)) - _lgam(1 - x)
    x -= 1
    a = 0.99999999999980993
    t = x + 7.5
    for i, g in enumerate(_LG):
        a += g / (x + i + 1)
    return 0.5 * math.log(2 * math.pi) + (x + 0.5) * math.log(t) - t + math.log(a)


def binom_p(k, n, p):
    """Two-sided binomial p. p is clamped off 0 and 1 so a 0% or 100% base still yields a test."""
    if not n:
        return None
    if p is None:
        return None
    p = min(max(float(p), 1e-6), 1.0 - 1e-6)
    def lpmf(j):
        return (_lgam(n + 1) - _lgam(j + 1) - _lgam(n - j + 1)
                + j * math.log(p) + (n - j) * math.log(1 - p))
    d = lpmf(k)
    limit = d + math.log(1 + 1e-7)
    s = 0.0
    for j in range(n + 1):
        lj = lpmf(j)
        if lj <= limit:
            s += math.exp(lj)
    return min(1.0, s)


def bh_q(pvals):
    """Benjamini-Hochberg q, same step-up as ma_stretch_lab.group_tests.

    None entries are not tests. The stored q is half-up to 4 decimals; the
    running minimum uses the unrounded value, as the stretch lab does.
    """
    idx = [i for i, p in enumerate(pvals) if p is not None]
    idx.sort(key=lambda i: (pvals[i], i))
    m = len(idx)
    out = [None] * len(pvals)
    prev = 1.0
    for rank in range(m - 1, -1, -1):
        i = idx[rank]
        q = min(prev, pvals[i] * m / (rank + 1))
        out[i] = rdigits(q, 4)
        prev = q
    return out


def _in_window(day, start, end):
    if start and day < start:
        return False
    if end and day > end:
        return False
    return True


def _hit_edge(rets, base_rets, mode="return"):
    """mode 'return': share finishing above zero, versus the base's own share.
    mode 'range': share wider than the base median range. A negative edge is a
    compressed range. The median and average stay in the raw units of `rets`.
    """
    n = len(rets)
    bn = len(base_rets)
    raw_med = median(rets) if n else None
    raw_avg = (sum(rets) / n) if n else None
    raw_bmed = median(base_rets) if bn else None
    raw_bavg = (sum(base_rets) / bn) if bn else None
    if mode == "range":
        cut = raw_bmed
        if cut is None:
            k = bk = 0
            hit = bup = edge = p = None
        else:
            k = sum(1 for r in rets if r > cut)
            bk = sum(1 for r in base_rets if r > cut)
            hit = (k / n * 100.0) if n else None
            bup = (bk / bn * 100.0) if bn else None
            edge = (hit - bup) if hit is not None and bup is not None else None
            p = binom_p(k, n, (bup / 100.0) if bup is not None else None) if n and bup is not None else None
    else:
        k = sum(1 for r in rets if r > 0)
        bk = sum(1 for r in base_rets if r > 0)
        hit = (k / n * 100.0) if n else None
        bup = (bk / bn * 100.0) if bn else None
        edge = (hit - bup) if hit is not None and bup is not None else None
        p = binom_p(k, n, (bup / 100.0) if bup is not None else None) if n and bup is not None else None
    return {"n": n, "k": k, "hit": hit, "base_n": bn, "base_hit": bup, "edge": edge,
            "p": p, "med": raw_med, "avg": raw_avg, "base_med": raw_bmed, "base_avg": raw_bavg}


def _oos(event_pairs, base_pairs, split, mode="return"):
    """event_pairs and base_pairs are (date, return), sorted by date."""
    if len(event_pairs) < 2:
        empty = {"n": 0, "hit": None, "edge": None, "p": None, "med": None}
        return {"kind": "within-window", "status": "thin", "discover": empty, "validate": dict(empty),
                "_p": None, "_dn": 0}
    disc = [p for p in event_pairs if p[0] < split]
    val = [p for p in event_pairs if p[0] >= split]
    if disc and val:
        kind, cut = "2023-01-01", split
        bd = [r for d, r in base_pairs if d < cut]
        bv = [r for d, r in base_pairs if d >= cut]
        de, ve = disc, val
    else:
        kind = "within-window"
        k = max(1, min(len(event_pairs) - 1, int(len(event_pairs) * 0.6)))
        de, ve = event_pairs[:k], event_pairs[k:]
        cut = ve[0][0]
        bd = [r for d, r in base_pairs if d < cut]
        bv = [r for d, r in base_pairs if d >= cut]
    ds = _hit_edge([r for _, r in de], bd, mode)
    vs = _hit_edge([r for _, r in ve], bv, mode)
    if ds["n"] < MIN_N or vs["n"] < N_OOS:
        status = "thin"
    elif ds["edge"] is None or abs(ds["edge"]) < EDGE:
        status = "none"
    elif vs["edge"] is None:
        status = "thin"
    elif (ds["edge"] > 0 and vs["edge"] > 0) or (ds["edge"] < 0 and vs["edge"] < 0):
        status = "confirmed"
    else:
        status = "failed"
    def pub(s):
        return {"n": s["n"], "hit": rdigits(s["hit"], 1), "edge": rdigits(s["edge"], 1),
                "p": rdigits(s["p"], 4), "med": rdigits(s["med"], 2)}
    # The status decision uses the raw discover edge; the published side is rounded.
    raw_p = ds["p"]
    return {"kind": kind, "status": status, "discover": pub(ds), "validate": pub(vs), "_p": raw_p,
            "_dn": ds["n"]}


def _collect(dates, indexes, series):
    pairs = []
    for i in indexes:
        v = series[i]
        if v is None:
            continue
        pairs.append((dates[i], float(v)))
    return pairs


def _base_pairs(dates, series, start, end):
    pairs = []
    for i, v in enumerate(series):
        if v is None:
            continue
        if not _in_window(dates[i], start, end):
            continue
        pairs.append((dates[i], float(v)))
    return pairs


def _row_raw(spec, dates, kept, fwd_h, base_h, split, mode="return"):
    ev = [i for i in kept if _in_window(dates[i], spec["start"], spec["end"])]
    epairs = _collect(dates, ev, fwd_h)
    bpairs = _base_pairs(dates, base_h, spec["start"], spec["end"])
    st = _hit_edge([r for _, r in epairs], [r for _, r in bpairs], mode)
    lo, hi = wilson(st["k"], st["n"])
    mlo, mhi = mean_ci([r for _, r in epairs])
    elo = (lo * 100.0 - st["base_hit"]) if lo is not None and st["base_hit"] is not None else None
    ehi = (hi * 100.0 - st["base_hit"]) if hi is not None and st["base_hit"] is not None else None
    oos = _oos(epairs, bpairs, split, mode)
    return {
        "id": spec["id"], "label": spec["label"], "vote": spec["vote"],
        "start": spec["start"], "end": spec["end"], "description": spec["description"],
        "n": st["n"], "hit": st["hit"], "hit_lo": None if lo is None else lo * 100.0,
        "hit_hi": None if hi is None else hi * 100.0,
        "avg": st["avg"], "avg_lo": mlo, "avg_hi": mhi, "med": st["med"],
        "base_hit": st["base_hit"], "base_avg": st["base_avg"], "base_med": st["base_med"],
        "base_n": st["base_n"], "edge": st["edge"], "edge_lo": elo, "edge_hi": ehi,
        "edge_med": (None if st["med"] is None or st["base_med"] is None else st["med"] - st["base_med"]),
        "p": st["p"], "small": st["n"] < MIN_N, "base_thin": st["base_n"] < MIN_BASE,
        "oos": oos,
    }


def consistency(rows):
    """Vote only regimes with at least MIN_N episodes and a usable base."""
    voters, quiet = [], []
    for r in rows:
        if not r["vote"]:
            continue
        if r["small"] or r["n"] < MIN_N or r["edge"] is None or r["base_thin"]:
            quiet.append(r["label"])
            continue
        if r["edge"] >= EDGE:
            voters.append((r, "up"))
        elif r["edge"] <= -EDGE:
            voters.append((r, "down"))
        else:
            voters.append((r, "flat"))
    tail = (" Not enough episodes to vote: " + ", ".join(quiet) + ".") if quiet else ""
    ups = [r for r, d in voters if d == "up"]
    dns = [r for r, d in voters if d == "down"]
    flats = [r for r, d in voters if d == "flat"]
    if ups and dns:
        names = ", ".join(r["label"] for r, _ in voters)
        return {"verdict": "not robust", "detail": "not robust",
                "reason": f"Regimes disagree on the sign ({names})." + tail}
    chosen = ups or dns
    if not chosen:
        return {"verdict": "not robust", "detail": "not robust",
                "reason": ("No regime with enough episodes clears a 5 point gap." + tail).strip()}
    labels = [r["label"] for r in chosen]
    if len(chosen) >= 2 and not flats:
        return {"verdict": "holds", "detail": "holds across regimes",
                "reason": ("Every regime with enough episodes agrees (" + ", ".join(labels) + ")." + tail).strip()}
    if len(chosen) >= 2 and flats:
        flat_names = ", ".join(r["label"] for r in flats)
        return {"verdict": "regime-specific",
                "detail": "regime-specific (only in " + ", ".join(labels) + ")",
                "reason": (f"Other regimes with enough episodes do not clear 5 points: {flat_names}." + tail).strip()}
    return {"verdict": "regime-specific", "detail": "regime-specific (only in " + labels[0] + ")",
            "reason": tail.strip()}


def _cell_pass(row):
    if row["small"] or row["base_thin"]:
        return False
    if row["edge"] is None or abs(row["edge"]) < EDGE:
        return False
    if row["oos"]["status"] != "confirmed":
        return False
    q = row.get("q")
    if q is None or q > Q_MAX:
        return False
    return True


def _fmt_edge(edge):
    if edge is None:
        return "n/a"
    return f"{edge:+.1f} pts"


def decide_action(cons, all_row, range_cons=None, range_row=None):
    """A positive edge that clears is a long. A negative edge that clears is a short.
    No direction, but a range that clears, is a neutral options structure. Otherwise no action.
    The event itself is never the trade.
    """
    directional = (_cell_pass(all_row) and cons["verdict"] == "holds"
                   and all_row.get("edge") is not None)
    if directional and all_row["edge"] > 0:
        return "long", None, True
    if directional and all_row["edge"] < 0:
        return "short", None, True
    if range_row is not None and range_cons is not None and range_row.get("edge") is not None:
        if _cell_pass(range_row) and range_cons["verdict"] == "holds":
            if range_row["edge"] <= -EDGE:
                return "neutral", "premium-selling spread", False
            if range_row["edge"] >= EDGE:
                return "neutral", "long-volatility structure", False
    return "none", None, False


def horizon_text(cons, all_row, action, structure=None, range_row=None):
    if all_row["small"]:
        lead = f"All History has {all_row['n']} episodes. That is a small sample."
    elif all_row["hit"] is None or all_row["base_hit"] is None:
        lead = f"All History: {all_row['n']} episodes."
    else:
        lead = (f"All History: {all_row['hit']:.1f}% finished up vs {all_row['base_hit']:.1f}% normally "
                f"({_fmt_edge(all_row['edge'])}, {all_row['n']} episodes).")
    detail = cons["detail"] or ""
    if detail[:1].islower():
        detail = detail[:1].upper() + detail[1:]
    bits = [lead, detail if detail.endswith(".") else detail + "."]
    if cons.get("reason"):
        bits.append(cons["reason"] if cons["reason"].endswith(".") else cons["reason"] + ".")
    # A Neutral call is the range test, so the holdout and q sentences quote that test.
    talked = range_row if action == "neutral" and range_row is not None else all_row
    status = talked["oos"]["status"]
    if status == "confirmed":
        bits.append("The later holdout agrees in sign.")
    elif status == "failed":
        bits.append("The later holdout does not agree.")
    elif status == "thin":
        bits.append("The holdout is too small to confirm anything.")
    elif status == "none":
        bits.append("The early sample does not clear a 5 point gap, so there is nothing to confirm.")
    q = talked.get("q")
    if q is not None and q > Q_MAX:
        bits.append(f"It does not survive the multiple-testing check (q {q:.2f}).")
    elif q is not None and action in ("long", "short", "neutral"):
        bits.append(f"It survives the multiple-testing check (q {q:.2f}).")
    if action == "long":
        bits.append("Long candidate. What followed finished higher than normal.")
    elif action == "short":
        bits.append("Short candidate. What followed finished lower than normal.")
    elif action == "neutral":
        way = "narrower" if structure == "premium-selling spread" else "wider"
        bits.append(f"Neutral candidate. Direction does not clear. The forward range was reliably {way} than a normal session, which points to a {structure}. No strike is chosen.")
    else:
        bits.append("No action.")
    if range_row is not None and range_row.get("n") is not None:
        rp = "n/a" if range_row.get("p") is None else f"{range_row['p']:.4f}"
        rq = "n/a" if range_row.get("q") is None else f"{range_row['q']:.2f}"
        bits.append(f"Range test: n {range_row['n']}, p {rp}, q {rq} ({_fmt_edge(range_row.get('edge'))} wider than normal).")
    bits.append("The event itself is not a trade. It is an unusual reading, and this check only asks whether what followed is something to trade.")
    return " ".join(bits)


def _publish(row):
    oos = row["oos"]
    pub = {k: row[k] for k in row if k != "oos"}
    # Hit rate and the edge are in points, one decimal. The forward-return median keeps a cent.
    for key in ("hit", "hit_lo", "hit_hi", "base_hit", "edge", "edge_lo", "edge_hi", "avg", "avg_lo", "avg_hi", "base_avg"):
        pub[key] = rdigits(row[key], 1)
    for key in ("med", "base_med", "edge_med"):
        pub[key] = rdigits(row[key], 2)
    pub["p"] = rdigits(row["p"], 4)
    pub["q"] = row.get("q")
    pub["oos"] = {"kind": oos["kind"], "status": oos["status"],
                  "discover": {k: oos["discover"][k] for k in ("n", "hit", "edge", "p", "med")},
                  "validate": {k: oos["validate"][k] for k in ("n", "hit", "edge", "p", "med")}}
    return pub


def _clean_idx(event_idx, n):
    seen, out = set(), []
    for i in event_idx or []:
        try:
            i = int(i)
        except (TypeError, ValueError):
            continue
        if i < 0 or i >= n or i in seen:
            continue
        seen.add(i)
        out.append(i)
    out.sort()
    return out


def _series(mapping, h):
    if mapping is None:
        raise KeyError(h)
    if h in mapping:
        return list(mapping[h])
    if str(h) in mapping:
        return list(mapping[str(h)])
    raise KeyError(h)


def score_study(dates, event_idx, fwd, base, horizons, gap=10, regimes=None, split=SPLIT, rng=None):
    """Score one study.

    dates: ISO date per session.
    event_idx: session indexes where the signal is on (raw days, not yet clustered).
    fwd, base: maps of horizon -> list aligned with dates. None where the return
    does not exist. `base` is already restricted to the sessions that count as
    "normal" (the calendar slice, when the question has one).
    """
    dates = list(dates)
    n = len(dates)
    horizons = [int(h) for h in horizons]
    regs = regimes_mod.validate(regimes) if regimes is not None else regimes_mod.validate()
    specs = ([{"id": "all", "label": "All History", "start": None, "end": None, "vote": False,
               "description": "Every session the series has, including dates before the first named regime."}]
             + [{"id": r.id, "label": r.label, "start": r.start, "end": r.end, "vote": r.vote,
                 "description": r.description} for r in regs])
    clustered = decluster(_clean_idx(event_idx, n), int(gap))
    blocks, family = [], []
    for h in horizons:
        fh, bh = _series(fwd, h), _series(base, h)
        if len(fh) != n or len(bh) != n:
            raise ValueError(f"horizon {h} series length does not match the dates")
        kept = decluster(clustered, h)
        rows = [_row_raw(spec, dates, kept, fh, bh, split, "return") for spec in specs]
        for row in rows:
            p = row["oos"]["_p"] if row["oos"]["_dn"] >= MIN_N else None
            family.append((h, row["id"], "return", p))
        rrows = None
        if rng is not None:
            rh, rb = _series(rng, h), _series(rng, h)
            if len(rh) != n:
                raise ValueError(f"horizon {h} range length does not match the dates")
            # The unconditional comparison uses the same series as the event ranges.
            rrows = [_row_raw(spec, dates, kept, rh, rb, split, "range") for spec in specs]
            for row in rrows:
                p = row["oos"]["_p"] if row["oos"]["_dn"] >= MIN_N else None
                family.append((h, row["id"], "range", p))
        blocks.append({"h": h, "rows": rows, "range_rows": rrows})
    qs = bh_q([p for _, _, _, p in family])
    q_of = {}
    for (h, rid, kind, _), q in zip(family, qs):
        q_of[(h, rid, kind)] = q
    published = []
    for block in blocks:
        rows = []
        for row in block["rows"]:
            row["q"] = q_of[(block["h"], row["id"], "return")]
            rows.append(row)
        rrows = None
        if block["range_rows"] is not None:
            rrows = []
            for row in block["range_rows"]:
                row["q"] = q_of[(block["h"], row["id"], "range")]
                rrows.append(row)
        cons = consistency(rows)
        all_row = next(r for r in rows if r["id"] == "all")
        rcons = consistency(rrows) if rrows else None
        rall = next((r for r in rrows if r["id"] == "all"), None) if rrows else None
        action, structure, calls = decide_action(cons, all_row, rcons, rall)
        pub_rows = [_publish(row) for row in rows]
        pub_range = [_publish(row) for row in rrows] if rrows else None
        all_pub = next(r for r in pub_rows if r["id"] == "all")
        rall_pub = next((r for r in pub_range if r["id"] == "all"), None) if pub_range else None
        text = horizon_text(cons, all_pub, action, structure, rall_pub)
        published.append({"h": block["h"], "verdict": cons["verdict"], "detail": cons["detail"],
                          "reason": cons["reason"], "calls_edge": calls, "action": action,
                          "structure": structure, "text": text, "rows": pub_rows,
                          "range_rows": pub_range,
                          "range_verdict": None if rcons is None else rcons["verdict"],
                          "range_reason": None if rcons is None else rcons["reason"]})
    if not published:
        headline = {"horizon": None, "verdict": "not robust", "detail": "not robust", "calls_edge": False,
                    "action": "none", "structure": None, "scored": True,
                    "text": "No horizon to test. No action. The event itself is not a trade."}
    else:
        def rank(b):
            allr = next(r for r in b["rows"] if r["id"] == "all")
            return (allr["n"], -(allr["p"] if allr["p"] is not None else 1))
        primary = max(published, key=rank)
        rall = next((r for r in (primary.get("range_rows") or []) if r["id"] == "all"), None)
        dall = next(r for r in primary["rows"] if r["id"] == "all")
        headline = {"horizon": primary["h"], "verdict": primary["verdict"], "detail": primary["detail"],
                    "calls_edge": primary["calls_edge"], "action": primary["action"],
                    "structure": primary["structure"], "text": primary["text"], "scored": True,
                    "n": dall["n"], "edge": dall["edge"], "p": dall["p"], "q": dall["q"],
                    "range_n": None if rall is None else rall["n"],
                    "range_p": None if rall is None else rall["p"],
                    "range_q": None if rall is None else rall["q"],
                    "range_edge": None if rall is None else rall["edge"]}
    return {
        "gap": int(gap), "split": split, "min_n": MIN_N, "edge_pts": EDGE, "q_max": Q_MAX,
        "n_oos": N_OOS, "family": sum(1 for item in family if item[-1] is not None),
        "signal_days": len(_clean_idx(event_idx, n)), "episodes": len(clustered),
        "headline": headline, "horizons": published,
        "regimes": [r.as_dict() for r in regs],
        "note": NOTE,
    }


# ── flags and loaders (local runs; the Query Machine already flags in the worker) ──

def ma_dist_flag(closes, n, pct, side):
    """Query Machine ma_dist. The average is the last n closes, including today.

    Nothing after today enters the average. `pct` is a positive percent, the same
    number the worker stores. Below means the close is at least that far under
    the average; above means at least that far over it.
    """
    n = int(n)
    pct = abs(float(pct))
    if n < 2:
        raise ValueError("the moving average needs at least 2 sessions")
    out = []
    for i in range(n - 1, len(closes)):
        window = closes[i - n + 1:i + 1]
        if len(window) != n or any(v is None or v <= 0 for v in window):
            continue
        sma = sum(window) / n
        dist = (window[-1] / sma - 1.0) * 100.0
        if side == "above" and dist >= pct:
            out.append(i)
        elif side == "below" and dist <= -pct:
            out.append(i)
    return out


def path_ranges(closes, horizons):
    """High-to-low of the close path over the next h sessions, as a percent of the starting close.

    This is not the intraday high and low. A ratio has no intraday range, and the
    Query Machine scores ratios on closes. The same path is what the forward return uses.
    """
    n = len(closes)
    out = {h: [None] * n for h in horizons}
    for i in range(n):
        if closes[i] is None or closes[i] <= 0:
            continue
        for h in horizons:
            j = i + h
            if j >= n:
                continue
            window = closes[i:j + 1]
            if any(v is None or v <= 0 for v in window):
                continue
            out[h][i] = (max(window) - min(window)) / window[0] * 100.0
    return out


def move_flag(closes, n, pct, side):
    """Fixed threshold. Uses only the close n bars back and today's close."""
    thr = abs(float(pct))
    out = []
    for i in range(n, len(closes)):
        a, b = closes[i - n], closes[i]
        if a is None or b is None or a <= 0 or b <= 0:
            continue
        r = (b / a - 1.0) * 100.0
        if side == "down" and r <= -thr:
            out.append(i)
        elif side == "up" and r >= thr:
            out.append(i)
    return out


def causal_rank_flag(values, tail, side, min_hist=504):
    """Expanding percentile through today only, matching the worker's ret_rank.

    The numerator is the count of earlier values at or below today. The
    denominator includes today. Nothing after today is in the rank.
    """
    hist, out = [], []
    tail = float(tail)
    for i, v in enumerate(values):
        if v is None:
            continue
        lo, hi = 0, len(hist)
        while lo < hi:
            mid = (lo + hi) // 2
            if hist[mid] <= v:
                lo = mid + 1
            else:
                hi = mid
        hist.insert(lo, v)
        if len(hist) < min_hist:
            continue
        pc = lo / len(hist) * 100.0
        if side == "bottom" and pc <= tail:
            out.append(i)
        elif side == "top" and pc >= 100.0 - tail:
            out.append(i)
    return out


def causal_z_flag(values, lookback, zmin, side):
    """Z-score against the prior `lookback` observations only. Today is not in the mean or the variance."""
    lookback = int(lookback)
    zmin = abs(float(zmin))
    out = []
    for i in range(len(values)):
        if i < lookback or values[i] is None:
            continue
        window = [values[j] for j in range(i - lookback, i) if values[j] is not None]
        if len(window) < max(20, int(lookback * 0.8)):
            continue
        m = sum(window) / len(window)
        var = sum((x - m) ** 2 for x in window) / (len(window) - 1)
        if var <= 0:
            continue
        z = (values[i] - m) / math.sqrt(var)
        if side == "above" and z >= zmin:
            out.append(i)
        elif side == "below" and z <= -zmin:
            out.append(i)
    return out


def _period_key(iso, freq):
    y, m, d = (int(x) for x in iso.split("-"))
    if freq == "M":
        return (y, m)
    dt = date(y, m, d)
    ic = dt.isocalendar()
    return (ic[0], ic[1])


def _next_weekday(iso):
    y, m, d = (int(x) for x in iso.split("-"))
    dt = date(y, m, d) + timedelta(days=1)
    while dt.weekday() >= 5:
        dt += timedelta(days=1)
    return dt.isoformat()


def resample(dates, closes, freq):
    """Last close of each completed week (W) or month (M). The period in progress is dropped.

    A period is complete when the next session falls in a new one, or, for the
    last bar on file, when the next weekday would. That is the same idea as the
    Query Machine's completed-period rule, so an unfinished week is not treated
    as a closed one.
    """
    freq = freq.upper()
    if freq in ("D", "DAY", "DAILY"):
        return list(dates), list(closes)
    if freq not in ("W", "M"):
        raise ValueError("freq must be D, W, or M")
    groups = []
    for dt, c in zip(dates, closes):
        key = _period_key(dt, freq)
        if not groups or groups[-1][0] != key:
            groups.append([key, dt, c])
        else:
            groups[-1][1] = dt
            groups[-1][2] = c
    out_d, out_c = [], []
    for i, (key, dt, c) in enumerate(groups):
        if i + 1 < len(groups) or _period_key(_next_weekday(dt), freq) != key:
            out_d.append(dt)
            out_c.append(c)
    return out_d, out_c


def align_ratio(dates_a, closes_a, dates_b, closes_b):
    """A/B on shared dates. Forward returns of the result are the ratio's."""
    mb = {}
    for d, b in zip(dates_b, closes_b):
        mb[d] = b
    dates, closes = [], []
    for d, a in zip(dates_a, closes_a):
        b = mb.get(d)
        if a and b and a > 0 and b > 0:
            dates.append(d)
            closes.append(a / b)
    return dates, closes


def _read_closes(path):
    j = json.loads(Path(path).read_text(encoding="utf-8"))
    dates = j.get("dates") or j.get("d")
    closes = j.get("c")
    if not dates or not closes or len(dates) != len(closes):
        raise ValueError(f"{path} needs dates (or d) and c of the same length")
    out_d, out_c = [], []
    for d, c in zip(dates, closes):
        if c is None:
            continue
        try:
            c = float(c)
        except (TypeError, ValueError):
            continue
        out_d.append(str(d)[:10])
        out_c.append(c)
    return out_d, out_c


def candidate_paths(symbol, root=None):
    root = Path(root) if root else HERE
    return [
        root / "web" / "data" / "rc_hist" / f"{symbol}.json",
        root / "web" / "data" / "ibkr_hist" / f"{symbol}.json",
        root / "data" / "rc_hist" / f"{symbol}.json",
    ]


def load_series(symbol, root=None):
    """One symbol, or A/B. Looks in the stores the nightly pipeline already writes."""
    symbol = symbol.strip()
    if "/" in symbol:
        a, b = symbol.split("/", 1)
        da, ca = load_series(a, root)
        db, cb = load_series(b, root)
        dates, closes = align_ratio(da, ca, db, cb)
        if len(dates) < 60:
            raise FileNotFoundError(f"{symbol}: only {len(dates)} shared sessions")
        return dates, closes
    tried = []
    for p in candidate_paths(symbol, root):
        tried.append(str(p))
        if p.exists():
            return _read_closes(p)
    raise FileNotFoundError(
        f"No price file for {symbol}. Looked in:\n  " + "\n  ".join(tried)
        + "\nThose folders are gitignored. Run this on the machine that has the nightly store, "
          "or pass --demo.")


def forward_maps(closes, horizons):
    n = len(closes)
    fwd = {h: [None] * n for h in horizons}
    base = {h: [None] * n for h in horizons}
    for i in range(n):
        if closes[i] is None or closes[i] <= 0:
            continue
        for h in horizons:
            j = i + h
            if j >= n or closes[j] is None or closes[j] <= 0:
                continue
            r = (closes[j] / closes[i] - 1.0) * 100.0
            fwd[h][i] = r
            base[h][i] = r
    return fwd, base


def run_study(dates, closes, event_idx, horizons, gap):
    fwd, base = forward_maps(closes, horizons)
    return score_study(dates, event_idx, fwd, base, horizons, gap=gap, rng=path_ranges(closes, horizons))


def format_report(study, title):
    h0 = study["headline"].get("horizon")
    action = study["headline"].get("action") or "none"
    lines = [title, (f"+{h0} bars. " if h0 is not None else "") + action.replace("_", " ") + ". " + study["headline"]["text"], ""]
    for block in study["horizons"]:
        detail = block["detail"] or ""
        if detail[:1].islower():
            detail = detail[:1].upper() + detail[1:]
        lines.append(f"Horizon {block['h']}  {detail}")
        lines.append(f"{'window':<24}{'n':>6}{'hit':>8}{'90% CI':>18}{'median':>10}{'avg':>10}{'edge':>10}{'holdout':>12}{'q':>8}")
        for row in block["rows"]:
            ci = "—" if row["hit_lo"] is None else f"{row['hit_lo']:.0f}–{row['hit_hi']:.0f}%"
            hit = "—" if row["hit"] is None else f"{row['hit']:.1f}%"
            med = "—" if row["med"] is None else f"{row['med']:+.2f}"
            avg = "—" if row["avg"] is None else f"{row['avg']:+.2f}"
            edge = "—" if row["edge"] is None else f"{row['edge']:+.1f}"
            q = "—" if row["q"] is None else f"{row['q']:.2f}"
            flag = " small" if row["small"] else ""
            lines.append(f"{row['label']:<24}{row['n']:>6}{hit:>8}{ci:>18}{med:>10}{avg:>10}{edge:>10}"
                         f"{row['oos']['status']:>12}{q:>8}{flag}")
        if block["reason"]:
            lines.append(block["reason"])
        rall = next((r for r in (block.get("range_rows") or []) if r["id"] == "all"), None)
        if rall is not None:
            rp = "—" if rall.get("p") is None else f"{rall['p']:.4f}"
            rq = "—" if rall.get("q") is None else f"{rall['q']:.2f}"
            lines.append(f"  range (All History): n {rall['n']}  edge {rall['edge']}  p {rp}  q {rq}  {rall['oos']['status']}")
        lines.append("")
    lines.append(study["note"])
    lines.append("")
    lines.append("Regimes (event date):")
    lines.append(f"  {'All History':<24} full sample")
    for r in study["regimes"]:
        lines.append(f"  {r['label']:<24} {r['start']}  to  {r['end'] or 'present'}")
    return "\n".join(lines)


def demo_series(n_sessions=3400, seed=7):
    rng = random.Random(seed)
    dt = date(2014, 1, 2)
    dates, closes, px = [], [], 100.0
    while len(dates) < n_sessions:
        if dt.weekday() < 5:
            # a few fat days, so a 3% screen actually fires on the demo series
            if rng.random() < 0.05:
                px *= 1.0 + rng.choice((-1, 1)) * rng.uniform(0.03, 0.07)
            else:
                px *= 1.0 + rng.uniform(-0.012, 0.013)
            dates.append(dt.isoformat())
            closes.append(px)
        dt += timedelta(days=1)
    return dates, closes


def price_file_hint(missing_symbols, compass_legs):
    """The catalog's missing-price line: one build_rc_history.py command.

    Compass legs (QQQE, SPHB, SPLV, SPMO, COPX, LQD) are listed first whenever
    one of their files is the gap, then every other missing leg.
    """
    need = {leg for sym in missing_symbols for leg in str(sym).split("/") if leg}
    first = [s for s in compass_legs if s in need]
    listed = first + sorted(s for s in need if s not in set(first))
    return "python build_rc_history.py --symbols " + " ".join(listed)


def _catalog_report(horizons, gap, json_path):
    import study_catalog as cat
    rows, missing = [], []
    for s in cat.studies():
        try:
            dates, closes = load_series(s.symbol)
        except FileNotFoundError as e:
            missing.append({"id": s.id, "symbol": s.symbol, "label": s.label, "error": str(e).split("\n")[0]})
            print(f"MISSING  {s.label}")
            continue
        if s.freq.upper() != "D":
            dates, closes = resample(dates, closes, s.freq)
        if s.kind == "ma_dist":
            idx = ma_dist_flag(closes, s.n, s.pct, s.side)
        elif s.kind == "move":
            idx = move_flag(closes, s.n, s.pct, s.side)
        else:
            missing.append({"id": s.id, "symbol": s.symbol, "label": s.label, "error": f"unknown kind {s.kind}"})
            continue
        study = run_study(dates, closes, idx, horizons, gap)
        head = study["headline"]
        rows.append({"id": s.id, "label": s.label, "symbol": s.symbol, "kind": s.kind, "freq": s.freq,
                     "action": head["action"], "structure": head["structure"], "calls_edge": head["calls_edge"],
                     "horizon": head["horizon"], "verdict": head["verdict"],
                     "n": head.get("n"), "edge": head.get("edge"), "p": head.get("p"), "q": head.get("q"),
                     "range_n": head.get("range_n"), "range_p": head.get("range_p"),
                     "range_q": head.get("range_q"), "range_edge": head.get("range_edge"),
                     "text": head["text"]})
        struct = f" ({head['structure']})" if head.get("structure") else ""
        print(f"{head['action'].upper():<8} {s.label}  +{head.get('horizon')}d  n {head.get('n')}  edge {head.get('edge')}"
              f"  range n {head.get('range_n')} p {head.get('range_p')} q {head.get('range_q')}{struct}")
    payload = {"studies": rows, "missing": missing, "note": NOTE}
    print(f"\n{len(rows)} scored, {len(missing)} missing a price file.")
    if missing:
        failed = [m["symbol"] for m in missing]
        absent = []
        for sym in failed:
            for leg in str(sym).split("/"):
                if leg and leg not in absent and not any(p.exists() for p in candidate_paths(leg)):
                    absent.append(leg)
        # A ratio can fail with both files present (too few shared sessions). Name those legs too.
        names = absent or [leg for sym in failed for leg in str(sym).split("/") if leg]
        print("Backfill an equity ETF into rc_hist (ibkr_hist is futures only):")
        print("  " + price_file_hint(names, cat.COMPASS_LEGS))
    if json_path:
        Path(json_path).write_text(json.dumps(payload, indent=1), encoding="utf-8")
        print(f"wrote {json_path}")
    return 0 if not missing else 0


def main(argv=None):
    p = argparse.ArgumentParser(description="Score one event study on All History and each regime.")
    p.add_argument("--symbol", help="Ticker, or A/B for a ratio. Reads the nightly price store.")
    p.add_argument("--demo", action="store_true", help="Run on a synthetic series. No price files needed.")
    p.add_argument("--down", type=float, help="Flag bars whose n-bar return is at or below -this percent.")
    p.add_argument("--up", type=float, help="Flag bars whose n-bar return is at or above +this percent.")
    p.add_argument("--over", type=int, default=1, help="Lookback of the move, in bars (default 1).")
    p.add_argument("--freq", default="D", help="D, W, or M. W and M use the last close of each completed period.")
    p.add_argument("--rank", type=int, help="Flag when the N-bar return's causal percentile is in the tail.")
    p.add_argument("--tail", type=float, default=5.0, help="Tail width for --rank, in percent (default 5).")
    p.add_argument("--side", choices=("top", "bottom"), default="bottom")
    p.add_argument("--ma", type=int, help="Flag a Query Machine MA distance: the close versus its own N-day average.")
    p.add_argument("--z", type=int, help="Flag a causal z-score of this lookback.")
    p.add_argument("--above", type=float, help="With --ma, percent above the average. With --z, the z-score.")
    p.add_argument("--below", type=float, help="With --ma, percent below the average. With --z, the z-score.")
    p.add_argument("--catalog", action="store_true", help="Score every study in study_catalog.py and print one verdict each.")
    p.add_argument("--horizons", default="5,10,21,63", help="Forward horizons in bars, comma-separated.")
    p.add_argument("--gap", type=int, default=10, help="Episode gap in bars (default 10, the Query Machine's gap).")
    p.add_argument("--json", help="Also write the study JSON to this path.")
    args = p.parse_args(argv)
    horizons = [int(x) for x in args.horizons.split(",") if x.strip()]
    if args.catalog:
        return _catalog_report(horizons, args.gap, args.json)
    if args.demo:
        dates, closes = demo_series()
        symbol = "DEMO"
    elif args.symbol:
        try:
            dates, closes = load_series(args.symbol)
        except FileNotFoundError as e:
            print(str(e), file=sys.stderr)
            return 2
        symbol = args.symbol.strip()
    else:
        regimes_mod.validate()
        print("Named regimes (All History is always added, and is the whole series):\n")
        for r in regimes_mod.REGIMES:
            print(f"  {r.label:<24} {r.start}  to  {r.end or 'present'}   {r.description}")
        print("\nAdd a regime: one Regime(...) line in regimes.py, in date order, then: python regimes.py")
        print("Score a series: python study_stats.py --demo")
        print("                python study_stats.py --symbol QQQ --down 3")
        print("                python study_stats.py --symbol QQQ/SPY --ma 65 --below 3")
        print("                python study_stats.py --catalog")
        return 0
    if args.freq.upper() != "D":
        dates, closes = resample(dates, closes, args.freq)
    rules = []
    if args.down is not None:
        rules.append(("down", args.down))
    if args.up is not None:
        rules.append(("up", args.up))
    if args.rank is not None:
        rules.append(("rank", args.rank))
    if args.ma is not None:
        rules.append(("ma", args.ma))
    if args.z is not None:
        rules.append(("z", args.z))
    if args.demo and not rules:
        rules = [("down", 3.0)]
        args.down = 3.0
    if len(rules) != 1:
        print("Name one rule: --down, --up, --ma, --rank, or --z.", file=sys.stderr)
        return 2
    kind, val = rules[0]
    if kind in ("down", "up"):
        event_idx = move_flag(closes, args.over, val, kind)
        rule = f"{kind} {val:g}% over {args.over} {args.freq.upper()} bar(s)"
    elif kind == "ma":
        if (args.below is None) == (args.above is None):
            print("--ma needs exactly one of --below or --above, as a positive percent.", file=sys.stderr)
            return 2
        side = "below" if args.below is not None else "above"
        pct = args.below if args.below is not None else args.above
        event_idx = ma_dist_flag(closes, val, pct, side)
        sign = "-" if side == "below" else "+"
        rule = f"{sign}{pct:g}% {side} its {val}-day MA"
    elif kind == "rank":
        rets = [None] * len(closes)
        n = args.rank
        for i in range(n, len(closes)):
            if closes[i] and closes[i - n] and closes[i - n] > 0:
                rets[i] = closes[i] / closes[i - n] - 1.0
        event_idx = causal_rank_flag(rets, args.tail, args.side)
        rule = f"{args.side} {args.tail:g}% of its own {n}-bar return (causal rank)"
    else:
        if args.above is None and args.below is None:
            print("--z needs --above or --below.", file=sys.stderr)
            return 2
        side = "above" if args.above is not None else "below"
        zmin = args.above if args.above is not None else args.below
        rets = [None] * len(closes)
        for i in range(1, len(closes)):
            if closes[i] and closes[i - 1] and closes[i - 1] > 0:
                rets[i] = closes[i] / closes[i - 1] - 1.0
        event_idx = causal_z_flag(rets, val, zmin, side)
        rule = f"causal {val}-bar z {side} {zmin:g}"
    study = run_study(dates, closes, event_idx, horizons, args.gap)
    title = f"{symbol}   {rule}   {dates[0]} to {dates[-1]}   {len(dates)} bars"
    print(format_report(study, title))
    if args.json:
        Path(args.json).write_text(json.dumps(study, indent=1), encoding="utf-8")
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
