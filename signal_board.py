"""signal_board.py - the best and worst MA stretches and ratio moves, on the Flash page (Brad 2026-11-09: "i feel like i am losing some of our old tried and true
signals ... MA stretch (best and worst); ratio spread returns over x amount of days").

Four tables, today's most extreme readings:
  - stretched furthest ABOVE / BELOW a 5, 21, 65 or 200-day average (stocks, ETFs, futures, ratios): distance from the average in the top or bottom 5% of the name's OWN history;
  - ratios after their biggest X-day GAINS / DROPS (X = 5, 10, 21, 63 sessions): the ratio's own return over X days in the top or bottom 5% of its own history.
Percentiles are expanding (causal, 504+ sessions). What followed is shown at +5/10/21/42/63 sessions, graded by BOTH house tests, the same rules as the Query Machine:
  - odds: signal days more than h apart, up-rate vs every session, 10+ episodes, 5+ points, exact two-sided binomial p < 0.10;
  - payoff: the median vs random sets of the same number of non-overlapping dates, two-sided p < 0.10, median pointing the same way, no minimum sample.
RESEARCH DISPLAY: no size, no route to a trade. Rows that pass go to the idea ledger only (idea_feeds.LEDGER_ONLY) so the board earns a forward record.
Every row is 5 horizons x 2 tests on a reading picked for being extreme today, so a pass here is a lead to test, not a result.

    python signal_board.py     -> web/data/signal_board.json        (nightly after ma_stretch_lab; morning_refresh before flash)
"""
import html, json, random, sys, zlib
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd

BASE = Path(__file__).resolve().parent
OUT = BASE / "web" / "data" / "signal_board.json"
HS = (5, 10, 21, 42, 63)
XS = (5, 10, 21, 63)
TOP = 15
SIMS = 1000
HOT = 95.0


def payoff(obs, idx, val, h, seed):
    """qcPayoff in web/_worker.js, same rules: n non-overlapping random dates, median vs the signal's median, two-sided. None = the test cannot be run."""
    n, m = len(obs), len(idx)
    if not n or m < 2 * n: return None
    off, span = idx[0], idx[-1] - idx[0] + 1
    if n * (2 * h + 1) > 0.6 * span: return None
    rng, sims, block = random.Random(seed), [], b"\x01" * (2 * h + 1)
    for _ in range(SIMS):
        mark, buf, tries, lim = bytearray(span + 2 * h + 2), [], 0, 40 * n + 200
        while len(buf) < n and tries < lim:
            tries += 1; j = rng.randrange(m); at = idx[j] - off + h
            if mark[at]: continue
            buf.append(val[j]); mark[at - h:at + h + 1] = block
        while len(buf) < n: buf.append(val[rng.randrange(m)])
        sims.append(float(np.median(buf)))
    sims = np.array(sims); o = float(np.median(obs)); cmp_ = float(np.median(sims))
    p = min(1.0, 2 * (min(int((sims >= o).sum()), int((sims <= o).sum())) + 1) / (SIMS + 1))
    d = "up" if o > cmp_ else "down" if o < cmp_ else "flat"
    return {"med": round(o, 2), "cmp": round(cmp_, 2), "p": round(p, 4), "dir": d, "pass": bool(p < 0.10 and ((d == "up" and o > 0) or (d == "down" and o < 0)))}


def grade(c, flag, label):
    """c, flag: aligned numpy arrays; flag is False before the percentile exists. -> {h: stats}, passes (best first)"""
    from scipy.stats import binomtest
    N, out, passes = len(c), {}, []
    first = int(np.argmax(~np.isnan(flag))) if np.any(~np.isnan(flag)) else N
    sig = [i for i in range(first, N) if flag[i] == 1]
    for h in HS:
        ev, last = [], -10**9
        for i in sig:
            if i - last > h:
                if i + h < N: ev.append(i)
                last = i
        idx = list(range(first, N - h)); val = [(c[i + h] / c[i] - 1) * 100 for i in idx]
        fr = [(c[i + h] / c[i] - 1) * 100 for i in ev]; n = len(fr)
        if not n or not val: out[h] = {"n": 0}; continue
        ups = sum(v > 0 for v in fr); up = ups / n * 100; bup = sum(v > 0 for v in val) / len(val) * 100; diff = up - bup
        p = float(binomtest(ups, n, bup / 100).pvalue)
        odds = n >= 10 and abs(diff) >= 5 and p < 0.10
        pay = payoff(fr, idx, val, h, zlib.crc32(f"{label}|{h}|{n}".encode()))
        out[h] = {"n": n, "up": round(up, 1), "bup": round(bup, 1), "p": round(p, 4), "med": round(float(np.median(fr)), 2), "bmed": round(float(np.median(val)), 2), "odds": bool(odds), "pay": pay}
        if odds: passes.append({"h": h, "route": "odds", "dir": "up" if diff > 0 else "down", "p": round(p, 4)})
        if pay and pay["pass"]: passes.append({"h": h, "route": "payoff", "dir": pay["dir"], "p": pay["p"]})
    passes.sort(key=lambda x: (x["route"] != "odds", x["p"]))
    return out, passes


def _idea(r, signal):
    """a row that passes -> the idea ledger's shape (win / med favourable to the direction)"""
    if not r["passes"]: return None
    b = r["passes"][0]; x = r["h"][b["h"]]; lng = b["dir"] == "up"
    return {"t": r["t"], "dir": "long" if lng else "short", "h": b["h"], "win": x["up"] if lng else round(100 - x["up"], 1), "base": x["bup"] if lng else round(100 - x["bup"], 1), "n": x["n"],
            "med": x["med"] if lng else -x["med"], "px": r["px"], "signal": f"{signal} ({b['route']} test)"}


def main():
    sys.path.insert(0, str(BASE))
    import ma_stretch_lab as L
    S = L.load_universe()
    newest = max(z["c"].index[-1] for z in S.values())
    hi, lo, up, dn, skipped = [], [], [], [], {"stale": 0, "suspect": 0, "quiet": 0}
    for t, z in S.items():
        c = z["c"].dropna()
        if len(c) < L.MINHIST + 210: continue
        if (newest - c.index[-1]).days > 5: skipped["stale"] += 1; continue
        ret = c.pct_change()
        if ret.tail(63).abs().max() > 0.5: skipped["suspect"] += 1; continue                 # the house data-suspect guard
        if ret.tail(252).std() * np.sqrt(252) < L.MIN_VOL: skipped["quiet"] += 1; continue    # bills and the like: 'stretched' means nothing
        base = {"t": t, "label": z.get("label") or t, "group": z["g"], "px": round(float(c.iloc[-1]), 4), "asof": str(c.index[-1].date())}
        lg = L.legs(c); now = {m: (float(q.iloc[-1]), float(d.iloc[-1]) * 100) for m, (q, d) in lg.items() if pd.notna(q.iloc[-1])}
        for side, bucket in (("high", hi), ("low", lo)):
            trig = {m: v for m, v in now.items() if (v[0] >= HOT if side == "high" else v[0] <= 100 - HOT)}
            if not trig: continue
            mm = max(trig, key=lambda m: (trig[m][0] if side == "high" else -trig[m][0], m))
            bucket.append(dict(base, leg=mm, pct=round(trig[mm][0], 1), dist=round(trig[mm][1], 2), also=[[m, round(v[0])] for m, v in sorted(trig.items()) if m != mm], _c=c, _q=lg[mm][0], _n=len(trig)))
        if z["g"] == "ratios":
            for side, bucket in (("up", up), ("down", dn)):
                best = None
                for x in XS:
                    r = c / c.shift(x) - 1; q = r.expanding(min_periods=L.MINHIST).rank(pct=True) * 100
                    if pd.isna(q.iloc[-1]): continue
                    v = float(q.iloc[-1])
                    if (v >= HOT if side == "up" else v <= 100 - HOT) and (best is None or (v, x) > (best[0], best[1]) if side == "up" else best is None or (-v, x) > (-best[0], best[1])):
                        best = (v, x, float(r.iloc[-1]) * 100, q)
                if best: bucket.append(dict(base, x=best[1], pct=round(best[0], 1), ret=round(best[2], 2), _c=c, _q=best[3], _n=1))
    hi.sort(key=lambda r: (-r["_n"], -r["pct"], -abs(r["dist"]))); lo.sort(key=lambda r: (-r["_n"], r["pct"], -abs(r["dist"])))
    up.sort(key=lambda r: (-r["pct"], -abs(r["ret"]))); dn.sort(key=lambda r: (r["pct"], -abs(r["ret"])))
    counts = {"above": len(hi), "below": len(lo), "ratio_up": len(up), "ratio_down": len(dn)}
    tables, ideas = {}, []
    for name, rows, on_high, describe in (("above", hi, True, lambda r: f"{r['leg']}d stretched high"), ("below", lo, False, lambda r: f"{r['leg']}d stretched low"),
                                          ("ratio_up", up, True, lambda r: f"{r['x']}d ratio gain"), ("ratio_down", dn, False, lambda r: f"{r['x']}d ratio drop")):
        out = []
        for r in rows[:TOP]:
            q = r.pop("_q"); c = r.pop("_c"); r.pop("_n")
            f = np.where(q.isna(), np.nan, (q >= HOT if on_high else q <= 100 - HOT).astype(float)); key = name + "|" + r["t"]
            r["h"], r["passes"] = grade(c.values.astype(float), f, key)
            out.append(r); i = _idea(r, f"{describe(r)}, {r['pct']:.0f}th pct")
            if i: ideas.append(i)
        tables[name] = out
    for rows in (hi, lo, up, dn):
        for r in rows: r.pop("_q", None); r.pop("_c", None); r.pop("_n", None)
    res = {"asof": str(newest.date()), "built": datetime.now().strftime("%Y-%m-%d %H:%M"), "counts": counts, "skipped": skipped, "tables": tables, "ideas": ideas, "hs": list(HS)}
    OUT.write_text(json.dumps(res, separators=(",", ":")), encoding="utf-8")
    print(f"signal_board: as of {res['asof']} | flagged {counts} | skipped {skipped} | ideas passing a test {len(ideas)} of {sum(len(v) for v in tables.values())} shown")


def _cell(x):
    if not x.get("n"): return "<td>&mdash;</td>"
    pay = x.get("pay") or {}; won = x.get("odds") or pay.get("pass")
    t = f'{x["n"]} cases, finished higher {x["up"]:.0f}% vs {x["bup"]:.0f}% normally (p {x["p"]:.3f}); median {x["med"]:+.1f}% vs {x["bmed"]:+.1f}% normally' + (f'; payoff p {pay["p"]:.3f}' if pay else "; payoff test not available")
    return f'<td class="{"p" if x["med"] > 0 else "n" if x["med"] < 0 else ""}" title="{html.escape(t)}">{"<b>" if won else ""}{x["med"]:+.1f}%{"</b> &#9679;" if won else ""}</td>'


def _grade(r):
    p = r["passes"]
    if not p: return '<span class="note">Passes nothing</span>'
    s = []
    for x in p[:3]: s.append(f'+{x["h"]}d {"higher" if x["dir"] == "up" else "lower"} ({x["route"]})')
    t = "; ".join(f'+{x["h"]}d {x["route"]} p {x["p"]:.3f}' for x in p)
    return f'<span title="{html.escape(t)}">' + html.escape("; ".join(s)) + (f" +{len(p) - 3} more" if len(p) > 3 else "") + "</span>"


def _table(title, rows, sig, hs):
    if not rows: return f'<h3>{html.escape(title)}</h3><p class="note">Nothing at an extreme today.</p>'
    head = "".join(f"<th>+{h}d</th>" for h in hs)
    L = 'style="white-space:normal;text-align:left"'
    body = "".join(f'<tr><td {L}><b>{html.escape(str(r["label"]))}</b></td><td {L}>{sig(r)}</td>' + "".join(_cell(r["h"].get(str(h), r["h"].get(h, {}))) for h in hs) + f'<td {L}>{_grade(r)}</td></tr>' for r in rows)
    return f'<h3>{html.escape(title)}</h3><div class="tw"><table><thead><tr><th {L}>Name</th><th {L}>Today</th>{head}<th {L}>Passes</th></tr></thead><tbody>{body}</tbody></table></div>'


def to_html():
    """the Flash section. Reads the JSON only, so building the page never recomputes the board."""
    try: j = json.loads(OUT.read_text(encoding="utf-8"))
    except Exception: return '<p class="note">The board has not been built yet (signal_board.py).</p>'
    hs, t, c = j["hs"], j["tables"], j["counts"]
    ord_ = lambda v: f"{round(v)}th"
    also = lambda r: " title=\"Also extreme: " + ", ".join(f"{m}d {p}th" for m, p in r["also"]) + "\"" if r["also"] else ""
    st = lambda r: f'<span{also(r)}>{r["dist"]:+.1f}% vs {r["leg"]}d avg &middot; {ord_(r["pct"])} pct</span>'
    rt = lambda r: f'{r["ret"]:+.1f}% in {r["x"]}d &middot; {ord_(r["pct"])} pct'
    return (f'<p class="note" style="margin-top:0">As of {html.escape(j["asof"])}. The most extreme readings today against each name&rsquo;s own history, with the median return after past readings like it. '
            f'<b>Research only: nothing here carries a size or reaches the desk.</b> &#9679; = passes a house test (odds, or payoff vs random dates; hover a cell for the detail). '
            f'Each row is several horizons and two tests on a reading picked for being extreme, so treat a pass as a lead to test.</p>'
            + _table(f"Stretched furthest above an average ({c['above']} at an extreme)", t["above"], st, hs)
            + _table(f"Stretched furthest below an average ({c['below']} at an extreme)", t["below"], st, hs)
            + _table(f"Ratios after their biggest gains over X days ({c['ratio_up']} at an extreme)", t["ratio_up"], rt, hs)
            + _table(f"Ratios after their biggest drops over X days ({c['ratio_down']} at an extreme)", t["ratio_down"], rt, hs))


if __name__ == "__main__":
    main()
