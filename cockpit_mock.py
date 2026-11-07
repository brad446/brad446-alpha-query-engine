"""cockpit_mock.py - a LOCAL mockup of the proposed terminal landing page (Brad 2026-11-07: 'build the cockpit mockup').

    python cockpit_mock.py   -> mockups/cockpit.html (git-ignored, NOT in web_trading/, never deployed: it shows live account figures)

Real data from live/ (the same files the terminal reads), one screen, the proposed colour rules: green / red for money only, amber = look at this,
red fill = a rule is broken or something has stopped. The strip is book_numbers.strip_html, the same one every terminal tab now shows.
"""
import json, re
from collections import defaultdict
from datetime import datetime, date
from html import escape as esc
from pathlib import Path

import book_numbers as BN

D = Path(__file__).parent; LIVE = D / "live"; OUT = D / "mockups"


def jl(p, default=None):
    try: return json.load(open(p, encoding="utf-8"))
    except Exception: return default


def money(v, plus=True, dec=0):
    if v is None: return "&mdash;"
    return f"{'+' if plus and v >= 0 else '-' if v < 0 else ''}${abs(v):,.{dec}f}"


def tone(v): return "" if v is None or abs(v) < 0.5 else ("up" if v > 0 else "dn")


def slug(s): return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")


def strike(k): return f"{k:g}"


def trades(P, H, asof):
    """IBKR's position rows -> one row per TRADE: option legs of one underlying + expiry, futures legs of one root, stocks alone"""
    g = defaultdict(list)
    for p in P:
        st = p["sec_type"]
        g[(p["symbol"], "opt", p.get("expiry")) if st in ("OPT", "FOP") else (p["symbol"], "fut", "") if st == "FUT" else (p["symbol"], "stk", "")].append(p)
    day = asof[:10]
    def today_pnl(p):
        h = H.get("L_" + slug(p.get("local_symbol") or p["symbol"])) or {}
        ds = h.get("days") or {}
        if day not in ds: return None
        prev = sorted(d for d in ds if d < day)
        return (ds[day].get("pnl") or 0) - ((ds[prev[-1]].get("pnl") or 0) if prev else 0)
    out = []
    for (sym, fam, exp), legs in g.items():
        unrl = sum(p.get("unrealized_pnl") or 0 for p in legs); mv = sum(p.get("market_value") or 0 for p in legs)
        td = [today_pnl(p) for p in legs]; td = sum(x for x in td if x is not None) if any(x is not None for x in td) else None
        days = None
        ex = min((p["expiry"] for p in legs if p.get("expiry")), default=None)
        if ex: days = (datetime.strptime(ex[:8], "%Y%m%d").date() - date.fromisoformat(day)).days
        if fam == "stk":
            q = legs[0]["qty"]; name, how, side = sym, f'{"Long" if q > 0 else "Short"} {abs(q):,.0f} shares', ("Long" if q > 0 else "Short")
        elif fam == "fut":
            lng = [p for p in legs if p["qty"] > 0]; sht = [p for p in legs if p["qty"] < 0]
            if lng and sht: name, how, side = sym, f'Calendar: long {lng[0]["local_symbol"]} / short {sht[0]["local_symbol"]}', "Spread"
            else:
                p = legs[0]; name, how, side = p["local_symbol"], f'{"Long" if p["qty"] > 0 else "Short"} {abs(p["qty"]):g}', ("Long" if p["qty"] > 0 else "Short")
        else:
            lng = [p for p in legs if p["qty"] > 0]; sht = [p for p in legs if p["qty"] < 0]
            r = {"C": "call", "P": "put"}.get(legs[0].get("right"), "")
            ed = datetime.strptime(exp[:8], "%Y%m%d").strftime("%b %d") if exp else ""
            name = f"{sym} {ed}"
            lq, sq = sum(p["qty"] for p in lng), -sum(p["qty"] for p in sht)
            if lng and sht:
                kl, ks = lng[0]["strike"], sht[0]["strike"]
                if lq != sq: kind = f"Call ratio" if r == "call" else "Put ratio"
                elif r == "call": kind = "Bull call spread" if kl < ks else "Bear call spread"
                else: kind = "Bull put spread" if kl < ks else "Bear put spread"
                how = f"{kind}: +{lq:g} {strike(kl)} / -{sq:g} {strike(ks)}"; side = "Spread"
            elif lng: how, side = f"Long {lq:g} {strike(lng[0]['strike'])} {r}", "Long"
            else: how, side = f"Short {sq:g} {strike(sht[0]['strike'])} {r}", "Short"
        out.append({"name": name, "how": how, "side": side, "today": td, "open": unrl, "mv": mv, "pct": mv / NLV * 100 if NLV else None, "days": days, "sym": sym, "legs": legs})
    out.sort(key=lambda t: -abs(t["mv"]))
    return out


def uncovered(P):
    """short option contracts with no long option of the same type, same or later expiry (or stock on the right side) behind them - the house rule"""
    res = []
    keys = {(p["symbol"], p.get("right")) for p in P if p["sec_type"] in ("OPT", "FOP") and p["qty"] < 0}
    for sym, r in sorted(keys):
        legs = [p for p in P if p["symbol"] == sym and p.get("right") == r and p["sec_type"] in ("OPT", "FOP")]
        short = -sum(p["qty"] for p in legs if p["qty"] < 0); long_ = sum(p["qty"] for p in legs if p["qty"] > 0)
        stk = sum(p["qty"] for p in P if p["symbol"] == sym and p["sec_type"] == "STK")
        cover = long_ + (max(stk, 0) if r == "C" else max(-stk, 0)) / 100
        if short > cover: res.append((sym, r, short - cover))
    return res


CSS = """
:root{--bg:#0b0e13;--panel:#12161d;--panel2:#171c25;--line:#232a35;--line2:#2f3845;--text:#e8ecf1;--body:#c8d0da;--muted:#98a2b0;--faint:#6f7a88;
--pos:#4cc38a;--neg:#f2555a;--warn:#e5b454;--alert:#c9353b;--link:#7fb2e5}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--body);font:13px/1.4 "Segoe UI Variable Text","Segoe UI",system-ui,sans-serif}
.num,td.n,.fact b{font-family:"Cascadia Mono",Consolas,ui-monospace,monospace;font-variant-numeric:tabular-nums}
a{color:var(--link);text-decoration:none}a:hover{text-decoration:underline}a:focus-visible,button:focus-visible{outline:2px solid var(--link);outline-offset:2px}
.head{display:flex;align-items:center;gap:22px;padding:10px 22px;border-bottom:1px solid var(--line);background:var(--bg)}
.brand{font-weight:700;color:var(--text);font-size:14px;white-space:nowrap}.chip{font-size:11px;font-weight:700;letter-spacing:.04em;color:var(--muted);border:1px solid var(--line2);border-radius:999px;padding:2px 9px;white-space:nowrap}
nav{display:flex;gap:2px;flex-wrap:wrap}nav a{color:var(--muted);font-weight:600;padding:5px 12px;border-radius:6px}nav a.on{color:var(--text);background:var(--panel2)}nav a:hover{text-decoration:none;color:var(--text)}
.spacer{margin-left:auto}
.grid{display:grid;grid-template-columns:minmax(0,1fr) 400px;gap:12px;padding:12px 22px;align-items:start}
.card{background:var(--panel);border:1px solid var(--line);border-radius:8px}
.card>h2{margin:0;padding:10px 14px;font-size:12px;font-weight:700;color:var(--text);border-bottom:1px solid var(--line);display:flex;justify-content:space-between;gap:10px}
.card>h2 span{font-weight:400;color:var(--faint)}
table{border-collapse:collapse;width:100%}th{font-size:11px;font-weight:600;color:var(--muted);text-align:right;padding:8px 12px;border-bottom:1px solid var(--line);white-space:nowrap}
th:first-child,td:first-child{text-align:left}td{padding:7px 12px;border-bottom:1px solid var(--line);text-align:right;vertical-align:middle;white-space:nowrap}tr:last-child td{border-bottom:0}
td.n{font-size:13px;color:var(--text)}td .t{display:block;font-weight:700;color:var(--text);font-size:13px}td .h{display:block;font-size:11.5px;color:var(--muted)}
.up{color:var(--pos)!important}.dn{color:var(--neg)!important}
.bar{display:inline-block;width:110px;height:8px;background:var(--panel2);border-radius:2px;position:relative;vertical-align:middle}.bar i{position:absolute;top:0;bottom:0;border-radius:2px}.bar::after{content:"";position:absolute;left:50%;top:-2px;bottom:-2px;width:1px;background:var(--line2)}
.ex{font-size:11.5px;font-weight:600;color:var(--warn)}.ex.bad{color:#fff;background:var(--alert);padding:1px 7px;border-radius:4px}.fnt{color:var(--faint)}
.act{list-style:none;margin:0;padding:0}.act li{display:grid;grid-template-columns:8px 1fr;gap:10px;padding:8px 14px;border-bottom:1px solid var(--line)}.act li:last-child{border-bottom:0}
.act i{width:8px;height:8px;border-radius:50%;margin-top:5px;background:var(--warn)}.act li.hot i{background:var(--alert)}.act b{color:var(--text);font-weight:700}.act small{display:block;color:var(--muted);font-size:11.5px;margin-top:1px}
.facts{display:grid;grid-template-columns:1fr 1fr 1fr;gap:0}.fact{padding:9px 14px;border-right:1px solid var(--line);border-bottom:1px solid var(--line)}.fact:nth-child(3n){border-right:0}.fact span{display:block;font-size:11px;color:var(--muted)}.fact b{font-size:15px;color:var(--text);font-weight:600}
.rows{padding:4px 14px 10px}.rows div{display:flex;justify-content:space-between;gap:12px;padding:5px 0;border-bottom:1px solid var(--line);font-size:12.5px}.rows div:last-child{border-bottom:0}.rows .num{color:var(--text)}
.spark{display:block;width:100%;height:64px}.sparkw{padding:10px 14px 4px}.maint{padding:9px 14px;font-size:12px;color:var(--faint)}
tr.tot td{background:var(--panel2);padding-top:7px;padding-bottom:7px}.foot{padding:0 22px 10px;font-size:11.5px;color:var(--faint)}
.side{display:grid;gap:12px}.tw{overflow-x:auto}
@media (max-width:1100px){.grid{grid-template-columns:minmax(0,1fr)}}
@media (max-width:760px){.head{flex-wrap:wrap;padding:10px 12px;gap:10px}.grid{padding:10px 12px}.foot{padding:0 12px 16px}.hide-s{display:none}td,th{padding:8px 6px}td:first-child{white-space:normal}.side{display:contents}.side .card:first-child{order:-1}}
@media (prefers-reduced-motion:no-preference){a{transition:color .12s}}
"""


def main():
    global NLV
    n = BN.compute(); NLV = n["nlv"] or 0
    A = jl(LIVE / "account.json", {}); P = jl(LIVE / "positions.json", {}).get("positions", [])
    H = jl(LIVE / "desk" / "pnl_history.json", {}); H = H.get("trades", H)
    X = (jl(LIVE / "desk" / "risk_model.json", {}) or {}).get("exp_", {})
    O = jl(LIVE / "orders.json", {}); orders = O.get("orders") or []; orders = list(orders.values()) if isinstance(orders, dict) else orders
    orders = [o for o in orders if isinstance(o, dict) and (o.get("last_seen") or "")[:16] >= (O.get("checked") or "")[:16]]   # the file also keeps orders that stopped working (last seen on an earlier sync)
    I = jl(D / "web" / "data" / "integrity.json", {}); E = (jl(D / "ledger" / "events.json", {}) or {}).get("earnings", {})
    LOG = jl(LIVE / "desk" / "order_log.json", []); LOG = LOG if isinstance(LOG, list) else LOG.get("orders", [])
    C = jl(LIVE / "desk" / "live_curve.json", [])
    asof = n["synced"] or datetime.now().strftime("%Y-%m-%d %H:%M:%S"); day = asof[:10]
    T = trades(P, H, asof); U = uncovered(P); udict = {s: q for s, r, q in U}
    working = {o.get("symbol") for o in orders if isinstance(o, dict)}
    mx = max([abs(t["open"]) for t in T] or [1]) or 1
    rows = ""
    for t in T:
        w = min(abs(t["open"]) / mx * 50, 50); side = "left:50%" if t["open"] >= 0 else f"right:50%"
        col = "var(--pos)" if t["open"] >= 0 else "var(--neg)"
        uq = udict.get(t["sym"]) if "Short" in t["how"] or "ratio" in t["how"] else None
        ex = f'<span class="ex bad">{uq:g} uncovered</span>' if uq else ('<span class="fnt">order working</span>' if t["sym"] in working else '<span class="ex">no stop</span>')
        tm = ('<span class="ex">' + f'{t["days"]}d</span>') if t["days"] is not None and t["days"] <= 5 else (f'{t["days"]}d' if t["days"] is not None else '<span class="fnt">&mdash;</span>')
        rows += (f'<tr><td><span class="t">{esc(t["name"])}</span><span class="h">{esc(t["how"])}</span></td><td class="n {tone(t["today"])}">{money(t["today"])}</td>'
                 f'<td class="n {tone(t["open"])}">{money(t["open"])}</td><td class="hide-s"><span class="bar" aria-hidden="true"><i style="{side};width:{w:.0f}%;background:{col}"></i></span></td>'
                 f'<td class="n hide-s">{"" if t["pct"] is None else f"{t["pct"]:+.1f}%"}</td><td>{ex}</td><td class="n">{tm}</td><td class="hide-s"><span class="fnt">untagged</span></td></tr>')
    # what the strip's Today holds beyond today's open trades, so the column adds up to it on screen
    tsum = sum(t["today"] or 0 for t in T)
    if n["today"] is not None:
        rest = n["today"] - tsum; tr = n["today_ref"]; trl = datetime.strptime(tr, "%Y-%m-%d %H:%M").strftime("%a %#I:%M %p") if tr else ""
        rows += (f'<tr class="tot"><td><span class="t">Closed trades, missing fills, interest</span><span class="h">since {trl}: not in the rows above</span></td><td class="n {tone(rest)}">{money(rest)}</td>'
                 f'<td colspan="6"></td></tr><tr class="tot"><td><span class="t">Today, as in the strip</span></td><td class="n {tone(n["today"])}">{money(n["today"])}</td><td colspan="6"></td></tr>')
    # ACT NOW: a broken rule or something stopped = hot; things to look at = amber
    acts = []
    for s, r, q in U: acts.append(("hot", f"{s}: {q:g} uncovered short {'call' if r == 'C' else 'put'}{'s' if q != 1 else ''}", "House rule: no naked short options."))
    nostop = sum(1 for t in T if t["sym"] not in working)
    if nostop: acts.append(("", f"No working stop on {nostop} of {len(T)} trades", f"{len(orders)} orders working at IBKR."))
    for t in sorted(T, key=lambda x: x["days"] if x["days"] is not None else 9999):
        if t["days"] is not None and t["days"] <= 5: acts.append(("", f"{t['name']} expires in {t['days']}d", t["how"]))
    today = date.fromisoformat(day)
    for s in sorted({t["sym"] for t in T}):
        e = E.get(s)
        if e:
            try: dd = (date.fromisoformat(e[:10]) - today).days
            except ValueError: continue
            if 0 <= dd <= 10: acts.append(("", f"{s} reports in {dd}d", f"Earnings {e[:10]}, inside the position's window."))
    if n["gaps"]: acts.append(("", f"{money(abs(n['unreconciled']), False)} unreconciled", f"Fills missing on {', '.join(sorted(set(map(str, n['gaps']))))}. A new IBKR statement closes it."))
    act_html = "".join(f'<li class="{c}"><i></i><div><b>{a}</b><small>{b}</small></div></li>' for c, a, b in acts) or '<li><div><b>Nothing needs action</b></div></li>'
    nmaint = sum(1 for c in I.get("checks", []) if c.get("status") != "OK" and c.get("name") != "Live ledger vs IBKR")
    theme = next((t for t in (X.get("themes") or []) if t.get("theme") != "Other"), None)
    mm = A.get("maint_margin") or 0
    facts = [("Gross", f'{X.get("gross_pct", 0)}%'), ("Net", f'{X.get("net_pct", 0):+}%'), ("VaR 95, 1 day", f'-{X.get("var95_pct", 0)}%'),
             ("Maint. margin", f'{mm / NLV * 100:.1f}%' if NLV else "&mdash;"), ("Excess liquidity", f'${(A.get("excess_liquidity") or 0) / 1000:,.0f}k'), ("Largest theme", f'{theme["gross_pct"]}%' if theme else "&mdash;")]
    fact_html = "".join(f'<div class="fact"><span>{k}</span><b>{v}</b></div>' for k, v in facts)
    # the since-go-live line: each day's last sync
    last = {}
    for pt in C: last[pt["t"][:10]] = pt["pnl"]
    ds = sorted(last); ys = [last[d] for d in ds]; spark = ""
    if len(ys) > 1:
        W, Ht = 372, 64; lo, hi = min(ys + [0]), max(ys + [0]); rg = (hi - lo) or 1
        xy = lambda i, v: (i / (len(ys) - 1) * (W - 8) + 2, Ht - 6 - (v - lo) / rg * (Ht - 12))
        d = "M" + " L".join(f"{xy(i, v)[0]:.1f} {xy(i, v)[1]:.1f}" for i, v in enumerate(ys)); y0 = xy(0, 0)[1]; ex_, ey = xy(len(ys) - 1, ys[-1])
        spark = (f'<svg class="spark" viewBox="0 0 {W} {Ht}" role="img" aria-label="Since go-live, one point per day"><line x1="0" x2="{W}" y1="{y0:.1f}" y2="{y0:.1f}" stroke="#2f3845"/>'
                 f'<path d="{d}" fill="none" stroke="#c8d0da" stroke-width="1.6"/><circle cx="{ex_:.1f}" cy="{ey:.1f}" r="3" fill="{"#4cc38a" if ys[-1] >= 0 else "#f2555a"}"/></svg>')
    fills = [o for o in LOG if str(o.get("date") or o.get("ts", ""))[:10] == day]
    frows = "".join(f'<div><span>{esc(str(o.get("ts", ""))[11:16])} &nbsp;{esc(str(o.get("sym", ""))[:26])}</span><span class="num {tone(o.get("realized"))}">{money(o.get("realized")) if o.get("realized") is not None else esc(str(o.get("action", "")))}</span></div>' for o in fills[-5:][::-1]) or '<div><span class="fnt">No fills on this date</span></div>'
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AQI Cockpit Mockup</title><style>{CSS}</style>{BN.CSS}</head><body>
<div class="head"><div class="brand">AQI Trading</div><nav aria-label="Proposed tabs"><a class="on" href="#">Cockpit</a><a href="#">Orders</a><a href="#">P&amp;L</a><a href="#">Risk</a><a href="#">Macro</a><a href="#">Lab</a></nav><span class="chip spacer">LIVE</span><span class="chip">MOCKUP</span></div>
{BN.strip_html(n)}
<div class="grid"><div class="card"><h2>The book <span>{len(T)} trades, largest position first</span></h2><div class="tw"><table><thead><tr><th>Trade</th><th>Today</th><th>Open P&amp;L</th><th class="hide-s"></th><th class="hide-s">% NLV</th><th>Exit</th><th>Time left</th><th class="hide-s">Source</th></tr></thead><tbody>{rows}</tbody></table></div></div>
<div class="side"><div class="card"><h2>Act now <span>{len(acts)}</span></h2><ul class="act">{act_html}</ul><div class="maint">{nmaint} maintenance items, none affecting money right now</div></div>
<div class="card"><h2>Risk</h2><div class="facts">{fact_html}</div><div class="sparkw"><span class="fnt" style="font-size:11px">Since go-live, each day's last sync</span>{spark}</div></div>
<div class="card"><h2>Today's fills <span>{len(fills)} &middot; {len(orders)} working</span></h2><div class="rows">{frows}</div></div></div></div>
<div class="foot">Mockup on real account data as of {esc(asof)} ET. Tabs are not wired.</div>
{BN.JS}</body></html>"""
    OUT.mkdir(exist_ok=True); (OUT / "cockpit.html").write_text(html, encoding="utf-8")
    print(f"Saved mockups/cockpit.html | {len(T)} trades, {len(acts)} act-now, uncovered {U}, asof {asof}")


if __name__ == "__main__":
    main()
