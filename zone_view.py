"""
zone_view.py - the AUTO ZONE tab body for the AQI terminal (aqi_trading.py writes web_trading/zone.html with it).
Reads web/data/zone/zone_ledger.json (zone_engine.py). Uses the terminal's own CSS classes.
"""
import json, html
from pathlib import Path
from datetime import datetime

LEDGER = Path(__file__).parent / "web/data/zone/zone_ledger.json"
FROM = "2026-10-22"                                   # shown from the live go-live date (Brad 2026-10-26)
E = html.escape

def _pv(p):
    m = 100 if p["kind"] == "option" else 1
    return sum(l["side"] * (l["mark"] - l["entry"]) * l["qty"] * m for l in p["legs"])

def _k(v):
    s = "+" if v >= 0 else "−"; a = abs(v)
    return f"{s}${a/1000:,.1f}k" if a >= 1000 else f"{s}${a:,.0f}"

def _cls(v): return "up" if v > 0 else ("dn" if v < 0 else "dim")

def _spark(curve, w=120, h=26):
    ys = [c["equity"] for c in curve][-200:]
    if len(ys) < 2: return '<span class="dim">—</span>'
    lo, hi = min(ys + [1_000_000]), max(ys + [1_000_000]); rng = (hi - lo) or 1
    pts = " ".join(f"{i/(len(ys)-1)*w:.1f},{h - (y-lo)/rng*h:.1f}" for i, y in enumerate(ys))
    base = h - (1_000_000 - lo) / rng * h
    col = "#3fb950" if ys[-1] >= 1_000_000 else "#f85149"
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="vertical-align:middle"><line x1="0" x2="{w}" y1="{base:.1f}" y2="{base:.1f}" '
            f'stroke="#26313f" stroke-dasharray="2,2"/><polyline fill="none" stroke="{col}" stroke-width="1.5" points="{pts}"/></svg>')

def _tbl(headers, rows):
    h = "".join(f"<th>{c}</th>" for c in headers)
    return f'<div class="tw"><table><thead><tr>{h}</tr></thead><tbody>{rows}</tbody></table></div>'

def body():
    if not LEDGER.exists():
        return '<div class="sec"><h2>Auto Zone</h2><div class="d">No ledger yet - the first zone pass has not run.</div></div>'
    L = json.loads(LEDGER.read_text(encoding="utf-8")); N0 = L.get("nav0", 1_000_000)
    # FROM GO-LIVE (Brad 2026-10-26: "Oct 22"): every book is shown as a fresh $1M book holding only the trades it ENTERED on/after
    # 2026-10-22 - the same start as the live account. The ledger (since 2026-09-25) is untouched and the engine still manages older
    # positions; they are simply not shown or counted. Curve = the book's realized P&L at each exit since Oct 22, then today's open P&L.
    carried = 0; books = {}
    for bk, B in L["books"].items():
        pos = [x for x in B["positions"] if str(x.get("entry_ts", ""))[:10] >= FROM]
        cl = [x for x in B["closed"] if str(x.get("entry_ts", ""))[:10] >= FROM]
        carried += len(B["positions"]) - len(pos)
        eq, cv = N0, [{"equity": N0}]
        for x in sorted(cl, key=lambda x: str(x.get("exit_ts") or x.get("entry_ts") or "")):
            eq += x["pnl"]; cv.append({"equity": eq})
        cv.append({"equity": eq + sum(_pv(x) for x in pos)})
        last = B["curve"][-1] if B["curve"] else {"gross": 0}
        books[bk] = dict(B, positions=pos, closed=cl, curve=cv[:-1] + [dict(cv[-1], gross=last.get("gross", 0) if pos else 0)])
    rows, tot_eq, tot_open, tot_closed = [], 0, 0, 0
    ranked = sorted(books.items(), key=lambda kv: -(N0 + sum(c["pnl"] for c in kv[1]["closed"]) + sum(_pv(p) for p in kv[1]["positions"])))
    for bk, B in ranked:
        real = sum(c["pnl"] for c in B["closed"]); opn = sum(_pv(p) for p in B["positions"]); eq = N0 + real + opn
        if bk.endswith(("_brier", "_blend")):                       # twins: counted in the totals, shown in the A/B/C table
            tot_eq += eq; tot_open += len(B["positions"]); tot_closed += len(B["closed"]); continue
        tot_eq += eq; tot_open += len(B["positions"]); tot_closed += len(B["closed"])
        cl = B["closed"]; wins = sum(1 for c in cl if c["pnl"] > 0)
        act = f"{wins/len(cl)*100:.0f}%" if cl else "—"
        pred = f"{sum(c['win'] for c in cl)/len(cl):.0f}%" if cl else (f"{sum(p['win'] for p in B['positions'])/len(B['positions']):.0f}%*" if B["positions"] else "—")
        gross = B["curve"][-1]["gross"] if B["curve"] else 0
        rows.append(f'<tr><td class="pos"><span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:{B["color"]};margin-right:7px"></span>'
                    f'<a href="#b_{bk}">{E(B["name"])}</a></td><td class="num"><b>${eq:,.0f}</b></td><td class="num {_cls(eq-N0)}"><b>{(eq/N0-1)*100:+.2f}%</b></td>'
                    f'<td class="num {_cls(opn)}">{_k(opn)}</td><td class="num {_cls(real)}">{_k(real)}</td><td class="num">{len(B["positions"])}</td>'
                    f'<td class="num">{len(cl)}</td><td class="num">{act}</td><td class="num dim">{pred}</td><td class="num">{gross:.0f}%</td><td>{_spark(B["curve"])}</td></tr>')
    nb = len(books); zret = (tot_eq / (N0 * nb) - 1) * 100
    head = f"""
<div class="sec"><h2>Auto Zone · every model trades its own ideas</h2>
<div class="d">{nb} independent ${N0/1e6:.0f}M paper books: every model three times - sized by house quarter-Kelly, by Brier and by a Kelly+Brier blend (the A/B/C test below) - <b>shown from go-live Oct 22, 2026</b> (trades entered since; ledger kept since {E(L.get("started",""))}, {carried} older open positions still managed but not shown). Fixed entry/exit rules, no discretion -
nothing here touches the desk book. Updated {E(L.get("updated",""))} (each half-hour update).</div></div>
<div class="panel" style="display:flex;gap:28px;flex-wrap:wrap;padding:12px 16px">
 <div class="hstat"><span class="v">${tot_eq:,.0f}</span><span class="s">zone equity (of ${N0*nb/1e6:.0f}M)</span></div>
 <div class="hstat"><span class="v {_cls(zret)}">{zret:+.2f}%</span><span class="s">zone return</span></div>
 <div class="hstat"><span class="v">{tot_open}</span><span class="s">open positions</span></div>
 <div class="hstat"><span class="v">{tot_closed}</span><span class="s">closed trades</span></div>
</div>
<div class="sec"><h2>Leaderboard</h2><div class="d">Predicted win = the model's own measured win rate for the trades it closed (* = open trades, nothing closed yet).
Actual vs predicted is the test: a model whose actual win rate holds near its prediction over 30+ closed trades is telling the truth.</div></div>
{_tbl(["Model", "Equity", "Return", "Open P&amp;L", "Realized", "Open", "Closed", "Win (actual)", "Win (predicted)", "Gross", "Equity curve"], "".join(rows))}"""
    # A/B: house Kelly vs the Brier twin, model by model (same ideas, entries, exits - only the size differs)
    AB_SINCE = "2026-09-26"            # like-for-like: only trades ENTERED once all three arms existed (the Kelly books started Sep 25)
    def _stats(B):
        cl = [c for c in B["closed"] if c["entry_ts"] >= AB_SINCE]; op = [p for p in B["positions"] if p["entry_ts"] >= AB_SINCE]
        real = sum(c["pnl"] for c in cl); opn = sum(_pv(p) for p in op)
        w = sum(1 for c in cl if c["pnl"] > 0)
        return N0 + real + opn, len(op), len(cl), (f"{w/len(cl)*100:.0f}%" if cl else "—")
    ab = ""
    for bk, B in books.items():
        if bk.endswith(("_brier", "_blend")) or (bk + "_brier") not in books: continue
        ke, ko, kc, kw = _stats(B); be, bo, bc, bw = _stats(books[bk + "_brier"]); d = be - ke
        xe, xo, xc, xw = _stats(books[bk + "_blend"]) if (bk + "_blend") in books else (N0, 0, 0, "—"); dx = xe - ke
        ab += (f'<tr><td class="pos"><span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:{B["color"]};margin-right:7px"></span>{E(B["name"])}</td>'
               f'<td class="num">${ke:,.0f}</td><td class="num dim">{ko} / {kc} · {kw}</td><td class="num">${be:,.0f}</td><td class="num dim">{bo} / {bc} · {bw}</td>'
               f'<td class="num {_cls(d)}"><b>{_k(d)}</b></td><td class="num">${xe:,.0f}</td><td class="num dim">{xo} / {xc} · {xw}</td>'
               f'<td class="num {_cls(dx)}"><b>{_k(dx)}</b></td></tr>')
    if ab:
        head += (f'<div class="sec"><h2>A/B/C · house Kelly vs Brier vs Blend sizing</h2><div class="d">Each model runs twice on the same ideas, entries, exits and fills - '
                 f'only the size differs. Kelly = the house quarter-Kelly. Brier = size on the edge over the base rate (the outcome\'s own probability), shrunk '
                 f'for sample size and scaled by payoff (Gu, Kagan, Sun, Wu &amp; Xu, 2026). Blend = trade only when BOTH see an edge, sized at their average. Like-for-like: only trades entered from Sep 26 (when all three arms existed) count here. '
                 f'Judge only after 30+ closed trades per book.</div></div>'
                 + _tbl(["Model", "Kelly equity", "open / closed · win", "Brier equity", "open / closed · win", "Brier − Kelly", "Blend equity", "open / closed · win", "Blend − Kelly"], ab))
    secs = []
    for bk, B in ranked:
        prow = ""
        for p in sorted(B["positions"], key=lambda p: -abs(_pv(p))):
            v = _pv(p)
            if p["kind"] == "option":
                what = f'{E(p["struct"])} x{p["legs"][0]["qty"]} · exp {p["exp"]}'; ent = f'{sum(l["side"]*l["entry"] for l in p["legs"]):+.2f}'; mk = f'{sum(l["side"]*l["mark"] for l in p["legs"]):+.2f}'
            elif p["kind"] == "ratio":
                what = "ratio pair"; ent = f'{p["legs"][0]["entry"]/p["legs"][1]["entry"]:.4f}'; mk = f'{p["legs"][0]["mark"]/p["legs"][1]["mark"]:.4f}'
            else:
                what = p["kind"]; ent = f'{p["legs"][0]["entry"]:,.2f}'; mk = f'{p["legs"][0]["mark"]:,.2f}'
            prow += (f'<tr><td class="pos">{E(p["sym"])}</td><td class="{"up" if p["dir"]=="long" else "dn"}">{p["dir"]}</td><td class="l dim">{what}</td>'
                     f'<td class="num">{ent}</td><td class="num">{mk}</td><td class="num {_cls(v)}"><b>{_k(v)}</b></td><td class="num">{p["q"]*100:.1f}%</td>'
                     f'<td class="num dim">{p["win"]:.0f}% · n{p["n"]} · {p["med"]:+.1f}%</td><td class="num dim">{p["entry_ts"][5:16]}</td><td class="num">{p["due"][5:]}</td>'
                     f'<td class="l dim" style="white-space:normal;max-width:280px">{E(str(p.get("why",""))[:90])}</td></tr>')
        crow = "".join(
            f'<tr><td class="pos">{E(c["sym"])}</td><td class="{"up" if c["dir"]=="long" else "dn"}">{c["dir"]}</td><td class="num dim">{c["entry_ts"][5:16]}</td>'
            f'<td class="num dim">{c["exit_ts"][5:16]}</td><td class="num {_cls(c["pnl"])}"><b>{_k(c["pnl"])}</b></td><td class="num dim">{c["win"]:.0f}%</td>'
            f'<td class="l dim">{E(c.get("why_exit",""))}</td></tr>' for c in sorted(B["closed"], key=lambda c: c["exit_ts"], reverse=True)[:25])
        sk = L.get("skips", {}).get(bk, [])
        real = sum(c["pnl"] for c in B["closed"]); opn = sum(_pv(p) for p in B["positions"])
        secs.append(f"""
<div class="sec" id="b_{bk}"><h2><span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:{B["color"]};margin-right:8px"></span>{E(B["name"])}
 <span class="dim" style="font-weight:600;font-size:12.5px">· ${N0+real+opn:,.0f} · open {_k(opn)} · realized {_k(real)}</span></h2></div>
{_tbl(["Symbol", "Side", "Structure", "Entry", "Mark", "P&amp;L", "Size", "Model odds (win · n · med)", "Entered", "Exit due", "Signal"], prow) if prow else '<div class="d dim" style="margin:4px 0 8px">No open positions.</div>'}
{('<details><summary class="dim" style="cursor:pointer;font-size:12px;margin:6px 0">Closed trades (' + str(len(B["closed"])) + ')</summary>' + _tbl(["Symbol", "Side", "Entered", "Exited", "P&amp;L", "Predicted win", "Exit"], crow) + '</details>') if crow else ''}
{('<details><summary class="dim" style="cursor:pointer;font-size:12px;margin:6px 0">Not taken this pass (' + str(len(sk)) + ')</summary><ul class="dim" style="font-size:12px;margin:4px 0 8px 18px">' + "".join(f"<li>{E(s)}</li>" for s in sk) + '</ul></details>') if sk else ''}""")
    orders = "".join(
        f'<tr><td class="num dim">{o["ts"][5:]}</td><td class="pos">{E(books[o["book"]]["name"])}</td><td class="{"up" if o["action"]=="enter" else "dim"}">{o["action"]}</td>'
        f'<td class="pos">{E(o["sym"])}</td><td>{o["dir"]}</td><td class="l dim" style="white-space:normal">{E(o["detail"])}</td>'
        f'<td class="num {_cls(o["pnl"] or 0)}">{_k(o["pnl"]) if o["pnl"] is not None else ""}</td></tr>' for o in reversed(L.get("orders", [])[-60:]))
    rules = E(L.get("rules", ""))
    tail = f"""
<div class="sec"><h2>Zone blotter</h2><div class="d">The last 60 entries and exits across every book.</div></div>
{_tbl(["Time", "Book", "Action", "Symbol", "Side", "Detail", "P&amp;L"], orders) if orders else '<div class="d dim">No orders yet.</div>'}
<details style="margin-top:14px"><summary class="dim" style="cursor:pointer;font-size:12.5px">The rules (fixed before day one)</summary>
<pre style="white-space:pre-wrap;font-size:11.5px;color:var(--muted);background:var(--panel);padding:12px;border-radius:8px;border:1px solid var(--line)">{rules}</pre></details>"""
    return head + "".join(secs) + tail
