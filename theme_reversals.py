"""theme_reversals.py - Completed Reversals on the ENERGY REGIME list and SMH's holdings (Brad 2026-11-08: 'yes add both lists to the nightly').

The Range-Close scan covers the top 250 stocks + 75 ETFs, so about half of these names never reach its Completed Reversals board. This runs the
same rule and the same house test on the two theme lists, nightly and in the 06:30 refresh (before range_close.py, which shows the result in
its reversals area):
  long  = low below the prior close, close in the top 10% of the day's range, net up
  short = high above the prior close, close in the bottom 10% of the day's range, net down
  test  = the name's own identical reversals since 2010 at 5/10/21 sessions, time-weighted (tw_model), edge >= +5 pts and p < 0.10 on effective n,
          favourable median >= 0.3% (range_close._rd_score). Each name keeps its best passing horizon, else its 21-day read.
Fails the test = no size and no levels. The regime column is display only (energy since Mar 1 2026, SMH since Aug 1 2025).
Futures are left to commodities.html (IBKR bars, same rule). Writes web/data/theme_reversals.json: PUBLIC, so no live or held data goes in it.
Passing names reach the idea ledger only (idea_feeds.LEDGER_ONLY, Brad 2026-11-08), so they get a forward record but never reach Flash or cand_rangeclose.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).parent
OUT = BASE / "web" / "data" / "theme_reversals.json"
HORIZONS = (5, 10, 21)
MIN_BARS, MIN_ANALOGS, MIN_MED = 300, 8, .3
LEVERAGED = {"UCO", "SCO", "BOIL", "KOLD"}
DELISTED = {"HES", "MRO", "PXD", "CTRA"}          # on the regime list, no longer trade
ETFS = {"XLE", "XOP", "OIH", "VDE", "CRAK", "AMLP", "USO", "UNG", "BNO", "XES", "IEO", "IEZ", "FCG", "PSCE", "FENY", "IXC", "SMH"}     # no earnings to check


def universes():
    from regime_blend import ENERGY, ENERGY_REGIME, SEMIS_REGIME
    from synthetic_symbols import SYNTHETIC
    en = sorted(t for t in ENERGY if not t.endswith("=F") and t not in LEVERAGED | DELISTED)
    return [dict(key="energy", label="Energy regime", start=ENERGY_REGIME, names=en),
            dict(key="smh", label="SMH holdings", start=SEMIS_REGIME, names=["SMH"] + list(SYNTHETIC["SMHEW"]["members"]))]


def signature(h, l, c):
    """the rc_hist daily signature from raw OHLC frames for one name."""
    import pandas as pd
    df = pd.DataFrame({"h": h, "l": l, "c": c}).dropna()
    df = df[df["h"] > df["l"]]
    pc = df["c"].shift(1)
    return pd.DataFrame({"c": df["c"], "clr": (df["c"] - df["l"]) / (df["h"] - df["l"]) * 100, "net": (df["c"] / pc - 1) * 100,
                         "lexc": (df["l"] / pc - 1) * 100, "hexc": (df["h"] / pc - 1) * 100}).iloc[1:]


def side_of(clr, net, lexc, hexc):
    if lexc < 0 and clr >= 90 and net > 0:
        return "long"
    if hexc > 0 and clr <= 10 and net < 0:
        return "short"
    return None


def score(s, side):
    """house test on the name's earlier identical reversals: every horizon's read, best passing first, else the 21-day read."""
    import numpy as np
    import tw_model as TWM
    c = s["c"].values
    dates = [str(d)[:10] for d in s.index]
    N, sg = len(c), (1 if side == "long" else -1)
    hit = ((s.lexc < 0) & (s.clr >= 90) & (s.net > 0)) if side == "long" else ((s.hexc > 0) & (s.clr <= 10) & (s.net < 0))
    idx = [i for i in np.flatnonzero(hit.values) if i < N - 1]
    reads = []
    for h in HORIZONS:
        rows = [(dates[i], (c[i + h] / c[i] - 1) * 100) for i in idx if i + h < N]
        if len(rows) < MIN_ANALOGS:
            continue
        favm, favw, p25, p75, neff = TWM.wstats([v for _, v in rows], [TWM.tw(d) for d, _ in rows], sg)
        every = [(dates[i], (c[i + h] / c[i] - 1) * 100) for i in range(N - h)]
        _, base, *_ = TWM.wstats([v for _, v in every], [TWM.tw(d) for d, _ in every], sg)
        ok, edge, p = TWM.truth(favw, base, neff)
        reads.append(dict(h=h, n=len(rows), neff=round(neff, 1), win=round(favw), base=round(base), edge=edge, p=round(p, 3), med=round(favm, 2),
                          p25=round(p25, 1), p75=round(p75, 1), passed=bool(ok and favm >= MIN_MED), score=abs(favm) * edge / 10, rows=rows, every=every))
    good = [r for r in reads if r["passed"]]
    if good:
        return max(good, key=lambda r: r["score"])
    return next((r for r in reads if r["h"] == 21), reads[-1] if reads else None)


def regime_read(best, sg, start):
    import numpy as np
    sig = [v * sg for d, v in best["rows"] if d >= start]
    every = [v * sg for d, v in best["every"] if d >= start]
    return dict(n=len(sig), win=round(100 * sum(v > 0 for v in sig) / len(sig)) if sig else None,
                base=round(100 * sum(v > 0 for v in every) / len(every)) if every else None, med=round(float(np.median(sig)), 2) if sig else None)


def next_report(t, asof):
    """the next report date on Yahoo's earnings-date list, or None when the list can't be read."""
    try:
        import yfinance as yf
        dates = sorted(str(d)[:10] for d in yf.Ticker(t).get_earnings_dates(limit=8).index)
        return next((d for d in dates if d >= asof), None)
    except Exception:
        return None


def card(t, s, side, asof, start, ev):
    import numpy as np
    import event_calendar as EC
    import tw_model as TWM
    b = s.iloc[-1]
    row = dict(t=t, side=side, net=round(float(b.net), 1), clr=round(float(b.clr)), r5=round(float(s["c"].iloc[-1] / s["c"].iloc[-6] - 1) * 100, 1))
    best = score(s, side)
    if not best:
        return dict(row, status="thin", why=f"fewer than {MIN_ANALOGS} earlier reversals")
    sg = 1 if side == "long" else -1
    row.update({k: best[k] for k in ("h", "n", "neff", "win", "base", "edge", "p", "med")}, regime=regime_read(best, sg, start), passed=best["passed"], rank=best["score"] if best["passed"] else -99,
               focus=TWM.focus_txt(TWM.focus(best["rows"], best["every"], sg)))
    if not best["passed"]:
        return dict(row, status="fails", why="fails the house test")
    suspect = bool((s["net"].abs().iloc[-63:] > 50).any())
    sz = TWM.blend_size(best["win"], best["base"], best["neff"], best["med"])
    px = float(b.c)
    adverse = best["p25"] if side == "long" else best["p75"]
    exit_day = str(np.busday_offset(asof, best["h"], roll="backward"))
    earn = [e[0] for e in EC.events_between(t, asof, exit_day, ev) if e[1] == "earnings"]
    why = []
    if suspect:
        why.append("data suspect: a one-day move over 50% in the last 63 sessions")
    if sz["blend"] <= 0:
        why.append("Brier size 0")
    if earn:
        why.append("earnings in the window: " + ", ".join(earn))
    if t not in ETFS and not earn and not ev.get("earnings", {}).get(t) and not (EC._top400().get(t) or {}).get("next"):
        nxt = next_report(t, asof)                             # Yahoo's calendar goes blank right after a report (RRC, Nov 2026)
        if nxt is None:
            why.append("earnings date not confirmed")
        elif nxt <= exit_day:
            earn = [nxt]
            why.append("earnings in the window: " + nxt)
    row.update(size=sz["blend"], px=round(px, 2), target=round(px * (1 + best["med"] / 100 * sg), 2), exit=exit_day,
               fail=round(px * (1 + adverse / 100), 2) if (adverse < 0 if side == "long" else adverse > 0) else None)
    return dict(row, status="watch" if why else "pass", why="; ".join(why))


def build():
    import pandas as pd
    sys.path.insert(0, str(BASE))
    import event_calendar as EC
    import ib_fetch
    from export_dashboard import _scan_fetch
    groups = universes()
    names = sorted({t for g in groups for t in g["names"]})
    raw = _scan_fetch(names, "scan_theme_reversals", False)
    H, L, C, O = raw["High"].copy(), raw["Low"].copy(), raw["Close"].copy(), raw["Open"].copy()
    try:
        (H, L, C, O), ok = ib_fetch.merge_tail((H, L, C, O), names, days=12)     # IBKR's settled bars; Yahoo can lag a session
        print("IBKR fresh-tail merged" if ok else "IBKR not up: Yahoo bars only")
    except Exception as e:
        print("IBKR merge skipped:", e)
    now = pd.Timestamp.now()                                                    # machine clock = ET; an unfinished session is not a day
    if (now.hour, now.minute) < (16, 15):
        keep = C.index.normalize() < now.normalize()
        H, L, C = H.loc[keep], L.loc[keep], C.loc[keep]
    asof = C["SMH"].dropna().index[-1]
    asof_s = str(asof)[:10]
    hist, missing, stale = {}, [], []
    for t in names:
        s = signature(H[t], L[t], C[t]) if t in C.columns else None
        if s is None or len(s) < MIN_BARS:
            missing.append(t)
        elif s.index[-1] != asof:
            stale.append(t)
        else:
            hist[t] = s
    fired = {}
    for t, s in hist.items():
        b = s.iloc[-1]
        side = side_of(b.clr, b.net, b.lexc, b.hexc)
        if side:
            fired[t] = side
    try:
        EC.refresh(fired)                                                       # most of these names are outside the top-400 earnings calendar
    except Exception as e:
        print("earnings refresh skipped:", e)
    ev = EC.load()
    out = []
    for g in groups:
        here = [t for t in g["names"] if t in hist]
        rows = [card(t, hist[t], fired[t], asof_s, g["start"], ev) for t in here if t in fired]
        order = {"pass": 0, "watch": 1, "fails": 2, "thin": 3}
        rows.sort(key=lambda r: (order[r["status"]], -r.get("rank", -99), -r.get("edge", -99)))
        out.append(dict(key=g["key"], label=g["label"], start=g["start"], listed=len(g["names"]), tested=len(here), fired=len(rows),
                        fade=sum(1 for r in rows if r["side"] == "short"), bounce=sum(1 for r in rows if r["side"] == "long"),
                        missing=[t for t in g["names"] if t in missing], stale=[t for t in g["names"] if t in stale], rows=rows))
    data = dict(generated=datetime.now().strftime("%Y-%m-%d %H:%M"), asof=asof_s, groups=out)
    OUT.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    return data


def section_html(path=OUT):
    """the block range_close.py places under Completed Reversals. Empty when the file is absent."""
    if not Path(path).exists():
        return ""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    th = "padding:6px 9px;font-size:10px;text-transform:uppercase;letter-spacing:.03em;color:var(--mut);text-align:right;border-bottom:1px solid var(--line);white-space:nowrap"
    td = "padding:6px 9px;font-size:12px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap"
    left = ";text-align:left"
    badge = {"pass": ("PASS", "#1B7A43", "#E5F4EB"), "watch": ("WATCH", "#B45309", "#FDF0E1"), "fails": ("Fails test", "#6B7A82", "#EEF1F3"), "thin": ("Too few", "#6B7A82", "#EEF1F3")}
    heads = ["Name", "Side", "Day", "Close in range", "5 days", "Horizon", "Win vs normal", "Edge", "p", "Reversals", "Since regime start", "Size", "Target / thesis fails / exit", ""]

    def pc(v):
        return "" if v is None else f"{v:+.1f}%"

    def tr(r):
        lab, fg, bg = badge[r["status"]]
        side = f'<b style="color:{"#1B7A43" if r["side"] == "long" else "#B22222"}">{r["side"].title()}</b>'
        tip = (r.get("why") or "") + (" | " + r["focus"] if r.get("focus") else "")
        cells = [f"<b>{r['t']}</b>", side, pc(r["net"]), str(r["clr"]), pc(r["r5"])]
        if r["status"] == "thin":
            cells += ["", "", "", "", "", "", "", ""]
        else:
            rg = r["regime"]
            cells += [f"{r['h']}d", f"{r['win']}% vs {r['base']}%", f"{r['edge']:+d}", f"{r['p']:.3f}", f"{r['n']} ({r['neff']:.0f} eff.)",
                      f"{rg['win']}% vs {rg['base']}% (n{rg['n']})" if rg["n"] else "none",
                      f"{r['size'] * 100:.0f}%" if r.get("size") else "",
                      f"{r['target']:,.2f} / {'house stop' if r.get('fail') is None else format(r['fail'], ',.2f')} / {r['exit']}" if r.get("exit") and r["status"] != "fails" else ""]
        cells.append(f'<span title="{tip}" style="font-size:10px;font-weight:800;color:{fg};background:{bg};padding:2px 7px;border-radius:20px">{lab}</span>')
        return "<tr>" + "".join(f'<td style="{td}{left if i < 2 else ""}">{c}</td>' for i, c in enumerate(cells)) + "</tr>"

    blocks, tests = [], 0
    for g in d["groups"]:
        tests += sum(1 for r in g["rows"] if r["status"] != "thin")
        gaps = g["missing"] + g["stale"]
        note = f" &middot; no current data: {', '.join(gaps)}" if gaps else ""
        head = (f'<div style="padding:11px 16px 5px;font-size:12.5px"><b>{g["label"]}</b> <span style="color:var(--mut)">&middot; {g["fired"]} of {g["tested"]} names fired '
                f'({g["fade"]} from the high, {g["bounce"]} from the low) &middot; regime window from {g["start"]}{note}</span></div>')
        if g["rows"]:
            head += ('<div style="overflow-x:auto"><table style="border-collapse:collapse;width:100%"><thead><tr>'
                     + "".join(f'<th style="{th}{left if i < 2 else ""}">{x}</th>' for i, x in enumerate(heads)) + "</tr></thead><tbody>"
                     + "".join(tr(r) for r in g["rows"]) + "</tbody></table></div>")
        blocks.append(head)
    return f"""
<div class="sc" style="margin-bottom:18px">
  <div style="padding:13px 16px;border-bottom:1px solid var(--line)">
    <h2 style="font-size:15px;margin:0">Completed Reversals: Energy Regime + SMH Names</h2>
    <div style="font-size:11.5px;color:var(--mut);margin-top:3px;line-height:1.5">Same rule and same test as the board above, on two lists that board mostly misses, for the session of <b>{d["asof"]}</b>. A name that fails the test gets no size and no levels. {tests} tests today, and about 1 in 10 clears by chance at p &lt; 0.10. When most of a list fires on one day, treat it as one event, not many signals. Hover the status for the recent-vs-older read. Futures are on the Commodities page.</div>
  </div>
  {"".join(blocks)}
</div>
"""


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    res = build()
    for g in res["groups"]:
        print(f"{g['label']}: {g['fired']} of {g['tested']} fired on {res['asof']}; missing {g['missing']} stale {g['stale']}")
        for r in g["rows"]:
            print(" ", r["t"], r["side"], r["status"], r.get("h"), r.get("win"), r.get("base"), r.get("edge"), r.get("p"), r.get("size"), r.get("why"))
