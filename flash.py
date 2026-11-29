"""flash.py - the FLASH REPORT: the one front door for trade ideas (Brad 2026-10-11).

    python flash.py        candidates/latest*.json + open book + event calendar + idea ledger -> web/flash.html (+ candidates/flash_meta.json)

Answers five questions, in order:
  1 CAN I TRUST TODAY'S DATA?   the data gate (nightly complete, TWS up, feed contracts, hub consistency)
  2 WHAT DO WE TRADE?           0-5 trade cards from candidates.py - every one passed the house procedures (re-test on its own history,
                                TEF mandate, no earnings in the window, Brier sizing (Brier only since 2026-11-02), structure rules, exits set before entry)
  3 WHAT ALMOST MADE IT?        the watch list, one line each with the reason it is not a trade
  4 WHAT DOES THIS DO TO MY BOOK?  per candidate: same name held (agrees / CONFLICTS), 60-session correlation >= 0.6 with a held position
                                (adds to / offsets it); held names reporting in the next 10 sessions and their same-theme peers
  5 ARE OUR PROCEDURES WORKING?  claimed vs actual per protocol and for the Flash Report's own past picks (the idea ledger)
plus WHAT CHANGED since the previous report. Drill-downs: Name Report, Research Cockpit. Research only - it places no trades.
Any signed-in session can open it (worker isGated). candidates.html now redirects here.
"""
import html, json, re, sqlite3, sys, warnings
from datetime import date, datetime, timedelta
from pathlib import Path
import numpy as np

warnings.filterwarnings("ignore")
ROOT = Path(__file__).parent
WEB = ROOT / "web"
sys.path.insert(0, str(ROOT))
from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer
import query_lab as QL
import event_calendar as EC
import primary_ideas as PI          # Daily Testing + Range-Close = the PRIMARY ideas (Brad 2026-10-13)

E = html.escape
LONG_STRUCT = {"long_equity", "long_call", "call_spread", "bull_put_spread", "long_future"}
SHORT_STRUCT = {"short_index", "short_equity", "long_put", "put_spread", "bear_call_spread", "short_future"}


def load(p, default=None):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception: return default


def held_book():
    """open positions -> [{sym (priceable), dir, label}] - direction from the STRUCTURE (a bull put spread is long, a covered call is part
    of a long buy-write), not the 'side' field."""
    out = []
    # LIVE vehicle (Brad 2026-10-21): while the Demo model ledger is frozen, "held" = the IBKR account's open positions (live/positions.json,
    # live_sync.py). Options: long call / short put = long the underlying, long put / short call = short. Futures + FOPs -> the root's =F.
    import vehicle
    if vehicle.demo_frozen():
        try: L = json.loads((vehicle.LIVE / "positions.json").read_text(encoding="utf-8")).get("positions", [])
        except Exception: L = []
        for p in L:
            q, st, sym = p.get("qty") or 0, p.get("sec_type"), str(p.get("symbol") or "").upper().replace(" ", "-")
            if not q or not sym: continue
            if st in ("OPT", "FOP"): d = "long" if (p.get("right") == "C") == (q > 0) else "short"
            else: d = "long" if q > 0 else "short"
            out.append({"sym": f"{sym}=F" if st in ("FUT", "FOP") else sym, "dir": d, "label": (p.get("local_symbol") or sym) + " (live)"})
        return out
    for p in load(WEB / "data" / "option_positions.json", []) or []:
        if p.get("closed") or p.get("status") != "filled": continue
        t = str(p.get("ticker") or "").split(".")[0].upper(); st = p.get("structure") or ""
        if st == "short_call" and "covered" in str(p.get("sym", "")).lower(): continue          # the call leg of a buy-write
        m = re.fullmatch(r"([A-Z]{1,3})[FGHJKMNQUVXZ]\d{2}", t)
        sym = f"{m.group(1)}=F" if m else ("^N225" if t == "N225" else t)
        d = "long" if st in LONG_STRUCT else ("short" if st in SHORT_STRUCT else ("long" if str(p.get("side", "")).lower() == "long" else "short"))
        out.append({"sym": sym, "dir": d, "label": str(p.get("sym") or t)[:80]})
        c2 = str(p.get("contract2") or "")
        m2 = re.fullmatch(r"([A-Z]{1,3})[FGHJKMNQUVXZ]\d{2}", c2)
        if m2: out.append({"sym": f"{m2.group(1)}=F", "dir": "short" if d == "long" else "long", "label": str(p.get("sym") or "")[:80] + " (other leg)"})
    return out


def returns(syms):
    import yfinance as yf
    import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
    legs = sorted({l for s in syms for l in s.split("/")})
    if not legs: return lambda s: None
    df = yf.download(legs, period="9mo", auto_adjust=True, progress=False)["Close"]
    if len(legs) == 1: df = df.to_frame(legs[0]) if hasattr(df, "to_frame") else df
    def r(sym):
        ls = sym.split("/")
        if any(l not in df for l in ls): return None
        s = df[ls[0]] if len(ls) == 1 else df[ls[0]] / df[ls[1]]
        return s.dropna().pct_change().dropna().iloc[-60:]
    return r


def book_check(cands, held):
    rets = returns({c["sym"] for c in cands} | {h["sym"] for h in held})
    hr = {h["sym"] + "|" + h["dir"]: (h, rets(h["sym"])) for h in held}
    out = {}
    for c in cands:
        notes = []
        for h in held:
            if h["sym"] == c["sym"]:
                notes.append(("conflict" if h["dir"] != c["dir"] else "agree", f"{'CONFLICTS with' if h['dir'] != c['dir'] else 'already held:'} {h['label']}"))
        cr = rets(c["sym"])
        if cr is not None:
            for k, (h, r) in hr.items():
                if r is None or h["sym"] == c["sym"]: continue
                a, b = cr.align(r, join="inner")
                if len(a) < 30: continue
                corr = float(a.corr(b)) * (1 if c["dir"] == h["dir"] else -1)
                if abs(corr) >= 0.6:
                    notes.append(("adds" if corr > 0 else "offsets", f"{'adds to' if corr > 0 else 'offsets'} held {h['sym']} {h['dir']} (60-session corr {corr:+.2f})"))
        out[c["sym"] + "|" + c["dir"]] = notes
    return out


def held_events(held, cands):
    ev = EC.load(); today = date.today().isoformat(); end = str(np.busday_offset(np.datetime64(today), 10, roll="forward"))
    themes = {}
    try:
        from regime_blend import regime_for
        th = lambda s: (regime_for(s) or {}).get("theme") if "/" not in s else None
    except Exception:
        th = lambda s: None
    rows = []
    for h in {x["sym"] for x in held}:
        e = (ev.get("earnings") or {}).get(h)
        if e and today <= e <= end:
            t = th(h); peers = sorted({x["sym"] for x in held + cands if x["sym"] != h and t and th(x["sym"]) == t})
            rows.append((e, h, t, peers))
    macro = [m for m in EC.MACRO if today <= m[0] <= end]
    return sorted(rows), macro


def scorecard():
    try:
        c = sqlite3.connect(ROOT / "ledger" / "ideas.db")
        q = """SELECT i.protocol, COUNT(DISTINCT i.idea_id), SUM(o.hit IS NOT NULL), AVG(CASE WHEN o.hit IS NOT NULL THEN i.win END), AVG(o.hit) * 100, AVG(o.ret),
                      MIN(i.asof) FROM ideas i LEFT JOIN outcomes o ON o.idea_id = i.idea_id AND o.h = i.horizon GROUP BY i.protocol"""
        return [dict(zip(("protocol", "ideas", "scored", "claimed", "actual", "ret", "since"), r)) for r in c.execute(q)]
    except Exception:
        return []


def changes(cur):
    if not cur: return None
    files = sorted(p for p in (ROOT / "candidates").glob("20??-??-??.json") if p.stem < str(cur.get("asof")))
    if not files: return None
    prev = load(files[-1], {}); key = lambda o, t: {(r["sym"], r["dir"]) for r in o.get("candidates", []) if r["tier"] == t}
    return {"prev": prev.get("asof"), "new_trades": sorted(key(cur, "trade") - key(prev, "trade")), "dropped_trades": sorted(key(prev, "trade") - key(cur, "trade")),
            "new_watch": sorted(key(cur, "watch") - key(prev, "watch") - key(prev, "trade"))}


CSS = """
.wrap{max-width:1180px}
.qlab .verdict{font-size:20px;line-height:1.35;margin:6px 0 4px;font-weight:600}
.qlab .gate{border-radius:10px;padding:9px 14px;margin:8px 0;font-size:13.5px}
.qlab .gate.clean{background:#E8F5F1;border:1px solid #BFE3D9;color:#0F6B5F}.qlab .gate.degraded{background:#FFF4E0;border:1px solid #F0D9A8;color:#6B4E00}
.qlab .tcard{background:#fff;border:1px solid #E2E8EC;border-left:5px solid #1B7A6E;border-radius:12px;padding:14px 16px;margin:12px 0}
.qlab .tcard h3{margin:0 0 4px;font-size:19px}.qlab .tcard .sub{color:#5F6E78;font-size:12.5px;margin-bottom:8px}
.qlab .tgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:8px 18px;font-size:13px}
.qlab .tgrid div b{display:block;font-size:11px;color:#5F6E78;text-transform:uppercase;letter-spacing:.3px;font-weight:600}
.qlab .bk{margin-top:8px;font-size:12.5px}.qlab .bk span{display:inline-block;border-radius:999px;padding:1px 9px;margin:2px 4px 2px 0;font-weight:600}
.qlab .bk .conflict{background:#F8E4E1;color:#9C2F23}.qlab .bk .adds{background:#FFF4E0;color:#6B4E00}.qlab .bk .agree,.qlab .bk .offsets{background:#E8F5F1;color:#0F6B5F}
.qlab .none{background:#fff;border:1px dashed #C9D3D9;border-radius:12px;padding:14px 16px;color:#2B3A44}
.qlab td.wrap{white-space:normal;min-width:220px}.qlab .why{color:#9C2F23}
.qlab .num{font-size:12px;color:#5F6E78;font-weight:700;margin-right:6px}
.qlab .links a{color:#1B7A6E;margin-right:12px;font-size:12.5px}
.cd-tabs{display:flex;gap:4px;border-bottom:1px solid #E2E8EC;margin:10px 0 4px}
.cd-tabs button{background:none;color:#5F6E78;border:0;border-bottom:3px solid transparent;border-radius:0;padding:8px 12px;font-weight:600}
.cd-tabs button[aria-selected=true]{color:#14212B;border-bottom-color:#1B7A6E}
"""


def pct(v, d=1): return "—" if v is None else f"{v:+.{d}f}%"


def trade_card(r, book):
    h = r["retest"]["h"].get(str(r["horizon"])) or r["retest"]["h"].get(r["horizon"]) or {}
    f, pre, post = h.get("full") or {}, h.get("pre2023") or {}, h.get("since2023") or {}
    cd = r.get("card") or {}
    lad = " / ".join(pct(x) for x in (cd.get("ladder_pct") or [])) or "—"
    ev = ", ".join(f'{x["what"]} {x["date"]}' for x in r.get("events") or []) or "none"
    bk = (book or {}).get(r["sym"] + "|" + r["dir"]) or []
    bk_html = ('<span class="agree">book check: Morning Desk (private)</span>' if book is None else
               "".join(f'<span class="{k}">{E(t)}</span>' for k, t in bk) or '<span class="agree">no overlap with the open book</span>')
    t = r["sym"].replace("=F", "=F")
    return f'''<div class="tcard"><h3>{E(r["sym"])} · {E(r["dir"])}</h3>
<div class="sub">{E(r["tef"])} · {r["n_families"]} independent research famil{"y" if r["n_families"] == 1 else "ies"}: {E(", ".join(r["families"]))}</div>
<div class="tgrid">
<div><b>Why: re-test on its own history ({r["horizon"]} sessions)</b>{f.get("win")}% vs {f.get("base")}% base · n={f.get("n")} · p={f.get("p")}<br><small>before 2023 {pre.get("win")}% · since 2023 {post.get("win")}%</small></div>
<div><b>Signal</b>{r["retest"]["ma"]}-day MA {pct(r["retest"]["stretch"])} ({r["retest"]["pctile"]:.0f}th percentile) · typical move {pct(f.get("med"), 2)}</div>
<div><b>Size (Brier)</b>{r["blend"]}% of NAV <small>(Brier {r["brier"]}%; Kelly {r["kelly"]}% for reference)</small></div>
<div><b>Expression</b>{E(cd.get("expression", ""))}</div>
<div><b>Option alternative</b>{E(cd.get("option", ""))} · max risk {"0.75% NAV" if r["blend"] > 0 else "none (size 0)"}</div>
<div><b>Exits (set before entry)</b>ladder 20/30/30/20 at {lad} · hard stop {pct(cd.get("hard_stop_pct"))} · time exit {E(str(cd.get("time_exit", "")))}</div>
<div><b>Events in the window</b>{E(ev)}</div>
</div>
<div class="bk"><b style="font-size:11px;color:#5F6E78;text-transform:uppercase">Book check</b><br>{bk_html}</div>
<div class="links" style="margin-top:8px"><a href="name_report.html?t={E(t)}">Name Report →</a><a href="cockpit.html">Research Cockpit →</a></div>
</div>'''


def section(o, book, mode):
    if not o: return f'<p class="none">No {mode} report yet - it is written by the nightly build.</p>'
    C = o["counts"]; trades = [r for r in o["candidates"] if r["tier"] == "trade"]; watch = [r for r in o["candidates"] if r["tier"] == "watch"]
    alerts = sum(1 for r in trades + watch for k, _ in ((book or {}).get(r["sym"] + "|" + r["dir"]) or []) if k in ("conflict", "adds"))
    out = []
    out.append('<h2><span class="num">2</span>What we trade</h2>')
    if not trades:
        out.append('<p class="none"><b>No trade today.</b> Nothing passed every procedure. That is a normal outcome - the watch list shows what came closest.</p>')
    out += [trade_card(r, book) for r in trades]
    out.append('<h2><span class="num">3</span>What almost made it</h2>')
    if watch:
        rows = []
        for r in watch:
            h = r["retest"]["h"].get(str(r["horizon"])) or r["retest"]["h"].get(r["horizon"]); f = h["full"]
            bk = "Morning Desk" if book is None else "; ".join(t for k, t in (book.get(r["sym"] + "|" + r["dir"]) or []) if k in ("conflict", "adds", "agree"))
            rows.append(f'<tr><td><a href="name_report.html?t={E(r["sym"])}"><b>{E(r["sym"])}</b></a></td><td>{E(r["dir"])}</td>'
                        f'<td>{f["win"]}% vs {f["base"]}%<small> n={f["n"]} · {r["horizon"]}d</small></td><td>{r["blend"]}%</td>'
                        f'<td class="wrap why">{E("; ".join(r["why"]))}</td><td class="wrap">{E(bk) or "—"}</td></tr>')
        out.append('<div class="tw"><table><thead><tr><th>Name</th><th>Side</th><th>Re-test</th><th>Brier size</th><th>Why it is not a trade</th><th>Book</th></tr></thead><tbody>'
                   + "".join(rows) + "</tbody></table></div>")
    else:
        out.append('<p class="none">Nothing on the watch list.</p>')
    cut = ", ".join(f"{E(k)} ({v})" for k, v in sorted(o.get("cut_reasons", {}).items(), key=lambda kv: -kv[1]))
    out.append(f'<p class="note">{C["pool"]} names entered from every research feed; {C["cut"]} were cut ({cut}). The independent re-test passed '
               f'{C["retest_passes"]} of {C["retest_tests"]} tests - a few passes happen by chance alone, which is why a name needs every procedure, not just one.</p>')
    return "\n".join(out), len(trades), len(watch), alerts


def decision_scorecard_html():
    """section 5a - the per-node scorecard of the decision function (scorecard.py -> ledger/scorecard.json, Brad 2026-10-14)."""
    sc = load(ROOT / "ledger" / "scorecard.json")
    if not sc: return '<p class="note">Decision scorecard not built yet (decisions.py + scorecard.py run nightly).</p>'
    def vcls(v): return "n" if v.startswith("FLAG") else ("p" if v.startswith("ahead") else "")
    rows = "".join(f'<tr><td><b>{E(n["node"])}</b><small> {E(n["score"])}</small></td><td>{n["n"]}</td><td class="wrap">{E(n["detail"])}</td>'
                   f'<td class="{vcls(n["verdict"])}">{E(n["verdict"])}</td></tr>' for n in sc["nodes"])
    src = "".join(f'<tr><td>{E(r["source"])}</td><td>{r["n"]}</td><td>{r.get("win")}%</td><td>{pct(r.get("median_ret"), 2)}</td><td>{r.get("realized", 0):+,}</td></tr>'
                  for r in sc["by_source"] if r["n"] >= 5)
    rec = "".join(f'<tr><td>{E(str(r["ts"])[:16])}</td><td>{E(r["kind"])}</td><td>{E(r["who"])}</td><td><b>{E(str(r["sym"]))}</b></td>'
                  f'<td class="wrap">{E(str(r["rule_says"] or ""))}</td><td class="wrap">{E(str(r["decided"] or ""))}</td><td>{"override" if r["override"] else ""}</td></tr>'
                  for r in sc["recent"][:12])
    return (f'<p class="note" style="margin-top:0">{sc["decisions"]} decisions on record ({sc["overrides"]} overrides of the house rules), '
            f'{sc["closed_entries"]} closed trades scored. Each step of the decision function is scored against a version without it; '
            f'under {sc["min_n"]} decisions a step says "too few". The scorecard never changes a rule - FLAGs are for Brad.</p>'
            '<div class="tw"><table><thead><tr><th>Step</th><th>n</th><th>Measured</th><th>Verdict</th></tr></thead><tbody>' + rows + '</tbody></table></div>'
            '<h3 style="margin:16px 0 6px;font-size:15px">By research source (closed trades, n ≥ 5)</h3>'
            '<div class="tw"><table><thead><tr><th>Source</th><th>n</th><th>Win</th><th>Median return</th><th>Realized</th></tr></thead><tbody>' + src + '</tbody></table></div>'
            '<h3 style="margin:16px 0 6px;font-size:15px">Latest decisions</h3>'
            '<div class="tw"><table><thead><tr><th>When</th><th>Kind</th><th>Who</th><th>Name</th><th>Rule said</th><th>Decided</th><th></th></tr></thead><tbody>' + rec + '</tbody></table></div>')


def _fwd():
    """the Saturday scoreboard of the pre-registered forward tests (forward_scoreboard.py; Brad 2026-11-29). Status only."""
    try:
        import forward_scoreboard
        return forward_scoreboard.to_html()
    except Exception as e:
        return f'<p class="note">The forward-test scoreboard could not be read ({E(str(e)[:120])}).</p>'


def _board():
    """today's most extreme MA stretches and ratio moves (signal_board.py; Brad 2026-11-09). Research display: no size, no route to the desk."""
    try:
        import signal_board
        return signal_board.to_html()
    except Exception as e:
        return f'<p class="note">The board could not be read ({E(str(e)[:120])}).</p>'


def _price_source():
    """which prices research ran on (ibkr_compare.source_status) - said out loud on the page, Brad 2026-11-08"""
    try:
        import ibkr_compare
        s = ibkr_compare.source_status()
        return f'<div class="gate {"clean" if s["level"] == "OK" else "degraded"}"><b>Prices: {s["source"]}.</b> {s["text"][0].upper() + s["text"][1:]}.</div>'
    except Exception:
        return ''


def build():
    d, w = load(ROOT / "candidates" / "latest.json"), load(ROOT / "candidates" / "latest_weekly.json")
    held = held_book()
    cands = [r for o in (d, w) if o for r in o["candidates"]]
    book = book_check(cands, held) if cands else {}
    rep, macro = held_events(held, cands)
    sc = scorecard(); ch = changes(d)
    # The research site is public (2026-11-11): the PAGE is built without the live book - no held names, no tiers moved by it.
    # The book-aware run (tiers, alerts) goes only to candidates/*.json (local: order_stage, the 7am push, the Morning Desk).
    _, nt, nw, alerts = section(d, book, "daily") if d else ("", 0, 0, 0)
    sd = section(d, None, "daily")[0] if d else ""
    prim, prim_asof = PI.build(held)
    pub_prim, _ = PI.build([])
    ptrade = [r for r in prim if r["tier"] == "trade"]
    sw = section(w, None, "weekly")[0] if w else '<p class="none">No weekly report yet.</p>'
    g = (d or {}).get("data_gate") or {"status": "degraded", "issues": ["no report"]}
    trades = [r for r in (d or {}).get("candidates", []) if r["tier"] == "trade"]
    pvf = lambda P: ((f"{len(P)} primary idea{'s' if len(P) != 1 else ''} (" + ", ".join(f"{r['sym']} {r['dir']}" for r in P[:6]) + (", ..." if len(P) > 6 else "")
           + f") - {sum(1 for r in P if r['tier'] == 'trade')} clear every desk rule") if P else "0 primary ideas")
    pv = pvf(prim)
    funnel = " | funnel: " + (f"{nt} trade{'s' if nt != 1 else ''} today" + (": " + ", ".join(f"{r['sym']} {r['dir']}" for r in trades) if trades else " - nothing passed every procedure")
                              + f" · {nw} on watch · data {g['status']}")
    verdict = pv + funnel + (f" · {alerts} book alert{'s' if alerts != 1 else ''}" if alerts else "")   # local flash_meta only
    verdict_pub = pvf(pub_prim) + funnel                                                                 # the public page
    gate = (f'<div class="gate {g["status"]}"><b>Data {g["status"]}.</b> ' + ("Nightly build complete, feeds and checks passed." if g["status"] == "clean"
            else "Read with care: " + E("; ".join(g["issues"])[:500])) + "</div>")
    chg = ('<p class="note">First Flash Report - nothing to compare yet.</p>' if not ch else
           f'<p class="note">Since {E(str(ch["prev"]))}: new trades {E(", ".join(f"{s} {x}" for s, x in ch["new_trades"]) or "none")} · '
           f'no longer trades {E(", ".join(f"{s} {x}" for s, x in ch["dropped_trades"]) or "none")} · new on watch {E(", ".join(f"{s} {x}" for s, x in ch["new_watch"]) or "none")}.</p>')
    ev_html = ('<ul class="note">' + "".join(f"<li>{E(m[2])} {m[0]}</li>" for m in macro) + "</ul>") if macro else '<p class="note">No macro releases in the next 10 sessions.</p>'
    scored = [s for s in sc if s["scored"]]
    own = [s for s in sc if str(s["protocol"]).startswith("Daily Candidates")]
    if scored:
        sc_html = ('<div class="tw"><table><thead><tr><th>Protocol</th><th>Scored ideas</th><th>Claimed win</th><th>Actual hit</th><th>Gap</th><th>Mean return</th></tr></thead><tbody>'
                   + "".join(f'<tr><td>{E(s["protocol"])}</td><td>{s["scored"]}</td><td>{s["claimed"]:.1f}%</td><td>{s["actual"]:.1f}%</td>'
                             f'<td class="{"p" if s["actual"] >= s["claimed"] else "n"}">{s["actual"] - s["claimed"]:+.1f} pts</td><td>{pct(s["ret"], 2)}</td></tr>'
                             for s in sorted(scored, key=lambda x: -x["scored"])) + "</tbody></table></div>")
    else:
        first = min((s["since"] for s in sc), default=None)
        sc_html = (f'<p class="note">The ledger has logged {sum(s["ideas"] for s in sc):,} ideas from {len(sc)} protocols since {E(str(first))}, including '
                   f'{sum(s["ideas"] for s in own)} Flash Report picks. Nothing has matured yet - the first 5-session outcomes land about a week after the first '
                   f'feed date, and this table becomes the scorecard as they do. Full detail in the <a href="cockpit.html">Research Cockpit</a>.</p>')
    body = f'''<div class="qlab">
<p class="verdict">{E(verdict_pub)}</p>
<p class="note" style="margin-top:0">Feed date {E(str((d or {}).get("asof")))} · built {datetime.now():%b %d, %Y %H:%M}. Every idea from every research feed, run through the house procedures.</p>
<h2><span class="num">1</span>Can I trust today's data?</h2>{gate}{_price_source()}
<h2><span class="num">★</span>Today's primary ideas · Daily Testing + Range Reversals</h2>{PI.to_html(pub_prim, prim_asof, book=False)}
<h2 style="margin-top:30px">The board · best and worst MA stretches and ratio moves</h2>{_board()}
<h2 style="margin-top:30px">Forward tests · registered ideas building a record</h2>{_fwd()}
<h2 style="margin-top:30px">Second opinion · the full funnel (every research feed, independent re-test)</h2>
<div class="cd-tabs" role="tablist"><button role="tab" data-t="d" aria-selected="true">Daily</button><button role="tab" data-t="w" aria-selected="false">Weekly</button></div>
<section id="t-d">{sd}</section><section id="t-w" hidden>{sw}</section>
<h2><span class="num">4</span>What this does to the book</h2>
<p class="note" style="margin-top:0">This page is public, so it is judged without the live book. The book check (same name held, agrees or conflicts, 60-session correlation with every open position,
held names reporting) runs on the live account in the Morning Desk. An idea the desk already holds the other way can read TRADE here and WATCH there. Macro releases in the next 10 sessions:</p>{ev_html}
<h2><span class="num">5</span>Are our procedures working?</h2>
<h3 style="margin:4px 0 6px;font-size:15px">The decision scorecard</h3>{decision_scorecard_html()}
<h3 style="margin:16px 0 6px;font-size:15px">Idea ledger: claimed vs actual</h3>{sc_html}
<h2>What changed</h2>{chg}
<p class="note">Research only - nothing here places a trade. Option strikes are indicative; price the structure on the live chain at entry. Engine: candidates.py · flash.py.</p>
</div>
<script>document.querySelectorAll('.cd-tabs button').forEach(b=>b.onclick=()=>{{document.querySelectorAll('.cd-tabs button').forEach(x=>x.setAttribute('aria-selected',x===b));
document.getElementById('t-d').hidden=b.dataset.t!=='d';document.getElementById('t-w').hidden=b.dataset.t!=='w';}});</script>'''
    page = ('<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Flash Report</title><style>{QL.PAGE_CSS}</style><style>{QL.CSS}</style><style>{CSS}</style><style>{PI.CSS}</style></head><body>'
            + _build_research_nav_html("FLASH REPORT", "")
            + _aq_chrome_header("Flash Report", "Today's trade ideas - every research feed, run through the house procedures")
            + '<div class="wrap"><h1>Flash Report</h1>' + body + '</div>'
            + _aq_chrome_footer(f"Built {datetime.now():%b %d, %Y %H:%M}") + "</body></html>")
    (WEB / "flash.html").write_text(page, encoding="utf-8")
    (WEB / "candidates.html").write_text('<!DOCTYPE html><html><head><meta charset="UTF-8"><meta http-equiv="refresh" content="0; url=flash.html">'
                                         '<title>Flash Report</title></head><body><a href="flash.html">The Candidates page is now the Flash Report.</a></body></html>', encoding="utf-8")
    # full idea rows for order_stage.py (local only, candidates/ is not published)
    (ROOT / "candidates" / "primary_ideas.json").write_text(json.dumps({"asof": prim_asof, "ideas": [{k: r.get(k) for k in ("sym", "dir", "tier", "why", "blend", "struct", "asof", "px", "target", "fail", "h", "t_exit", "srcs", "signal", "win", "base", "held")} for r in prim]}, default=str), encoding="utf-8")
    (ROOT / "candidates" / "flash_meta.json").write_text(json.dumps({"asof": (d or {}).get("asof"), "verdict": verdict, "gate": g["status"], "alerts": alerts, "primary_asof": prim_asof,
                                                                     "primary": [{"sym": r["sym"], "dir": r["dir"], "tier": r["tier"], "src": " + ".join(r["srcs"]), "blend": r["blend"]} for r in prim],
                                                                     "url": "https://alphaquery-research.pages.dev/flash"}, indent=1), encoding="utf-8")
    print(f"Saved: web/flash.html | {verdict}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    build()
