"""candidates_page.py - the Daily / Weekly Candidates page (research TESTING > Candidates, Brad 2026-10-10).

    python candidates_page.py     candidates/latest.json + latest_weekly.json + ledger/events.json -> web/candidates.html

The data is EMBEDDED in the page (never written to web/data, which is public). The worker serves this page to the MASTER session only:
it carries desk sizing, so advisor-firm logins get a 403 (Advisor/AQI firewall). Runs in run_daily after candidates.py, before the deploy.
"""
import html, json
from datetime import date, datetime, timedelta
from pathlib import Path
from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer
import query_lab as QL
import event_calendar as EC

ROOT = Path(__file__).parent
WEB = ROOT / "web"


def load(name):
    try: return json.loads((ROOT / "candidates" / name).read_text(encoding="utf-8"))
    except Exception: return None


CSS = """
.cd-tabs{display:flex;gap:4px;border-bottom:1px solid #E2E8EC;margin:12px 0 6px}
.cd-tabs button{background:none;color:#5F6E78;border:0;border-bottom:3px solid transparent;border-radius:0;padding:8px 12px;font-weight:600}
.cd-tabs button[aria-selected=true]{color:#14212B;border-bottom-color:#1B7A6E}
.qlab .gate{border-radius:10px;padding:10px 14px;margin:10px 0;font-size:13.5px}
.qlab .gate.clean{background:#E8F5F1;border:1px solid #BFE3D9;color:#0F6B5F}.qlab .gate.degraded{background:#FFF4E0;border:1px solid #F0D9A8;color:#6B4E00}
.qlab .tcard{background:#fff;border:1px solid #E2E8EC;border-left:5px solid #1B7A6E;border-radius:12px;padding:14px 16px;margin:12px 0}
.qlab .tcard h3{margin:0 0 4px;font-size:18px}.qlab .tcard .sub{color:#5F6E78;font-size:12.5px;margin-bottom:8px}
.qlab .tgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:8px 18px;font-size:13px}
.qlab .tgrid div b{display:block;font-size:11px;color:#5F6E78;text-transform:uppercase;letter-spacing:.3px;font-weight:600}
.qlab .why{color:#9C2F23}.qlab .none{background:#fff;border:1px dashed #C9D3D9;border-radius:12px;padding:14px 16px;color:#2B3A44}
.qlab td.wrap{white-space:normal;min-width:220px}
"""


def fmt_pct(v, d=1):
    return "—" if v is None else f"{v:+.{d}f}%"


def section(o, title):
    if not o:
        return f'<p class="none">No {title.lower()} candidate file yet - it is written by the nightly build.</p>'
    e = html.escape
    g = o["data_gate"]; C = o["counts"]
    out = [f'<div class="gate {g["status"]}"><b>Data: {g["status"]}.</b> ' +
           ("Feeds, nightly build and checks are clean." if g["status"] == "clean" else "Read with care - " + e("; ".join(g["issues"])[:600])) +
           (f" Stale feeds left out: {e(', '.join(o['stale_feeds']))}." if o["stale_feeds"] else "") + "</div>"]
    out.append(f'<p class="lead">Feed date <b>{e(str(o["asof"]))}</b> · {C["pool"]} names in the pool · <b>{C["trade"]} trade</b> · {C["watch"]} watch · '
               f'{C["cut"]} cut. The independent re-test passed {C["retest_passes"]} of {C["retest_tests"]} tests; a handful of passes is expected '
               f'by chance alone, so a short list - or none - is a normal day.</p>')
    trades = [r for r in o["candidates"] if r["tier"] == "trade"]
    if not trades:
        out.append('<p class="none"><b>No trade today.</b> Nothing passed every rule. The watch list shows what came closest and why it missed.</p>')
    for r in trades:
        f = r["retest"]["h"][str(r["horizon"])]["full"] if str(r["horizon"]) in r["retest"]["h"] else r["retest"]["h"][r["horizon"]]["full"]
        cd = r.get("card") or {}
        ev = ", ".join(f'{x["what"]} {x["date"]}' for x in r["events"]) or "none"
        lad = " / ".join(fmt_pct(x) for x in (cd.get("ladder_pct") or [])) or "—"
        out.append(f'''<div class="tcard"><h3>{e(r["sym"])} · {e(r["dir"])}</h3>
<div class="sub">{e(r["tef"])} · {r["n_families"]} independent famil{"y" if r["n_families"] == 1 else "ies"}: {e(", ".join(r["families"]))}{" · proven feed: " + e(", ".join(r["proven_feeds"])) if r["proven_feeds"] else ""}</div>
<div class="tgrid">
<div><b>Re-test ({r["horizon"]} sessions)</b>{f["win"]}% vs {f["base"]}% base · n={f["n"]} · p={f["p"]}<br><small>before 2023 {r["retest"]["h"][str(r["horizon"])]["pre2023"]["win"] if str(r["horizon"]) in r["retest"]["h"] else ""}% · since 2023 {r["retest"]["h"][str(r["horizon"])]["since2023"]["win"] if str(r["horizon"]) in r["retest"]["h"] else ""}%</small></div>
<div><b>Signal</b>{r["retest"]["ma"]}-day MA {fmt_pct(r["retest"]["stretch"])} ({r["retest"]["pctile"]:.0f}th pct) · median move {fmt_pct(f["med"], 2)}</div>
<div><b>Size</b>Brier {r["brier"]}% · Kelly {r["kelly"]}% (ref.) · <b style="display:inline;font-size:13px;color:#14212B">size {r["blend"]}%</b> = ${cd.get("linear_usd", 0):,}</div>
<div><b>Expression</b>{e(cd.get("expression", ""))}</div>
<div><b>Option alternative</b>{e(cd.get("option", ""))} · max risk ${cd.get("option_max_risk_usd", 0):,}</div>
<div><b>Exits</b>ladder 20/30/30/20 at {lad} · hard stop {fmt_pct(cd.get("hard_stop_pct"))} · time exit {e(str(cd.get("time_exit", "")))}</div>
<div><b>Events in the window</b>{e(ev)}</div>
<div><b>Feed evidence</b>shrunk edge {"—" if r["ev_edge"] is None else f"{r['ev_edge']:+.1f} pts"} vs the name's own base</div>
</div></div>''')
    watch = [r for r in o["candidates"] if r["tier"] == "watch"]
    if watch:
        rows = []
        for r in watch:
            h = r["retest"]["h"].get(str(r["horizon"])) or r["retest"]["h"].get(r["horizon"]); f = h["full"]
            rows.append(f'<tr><td>{e(r["sym"])}</td><td>{e(r["dir"])}</td><td>{f["win"]}% vs {f["base"]}%<small> n={f["n"]} · {r["horizon"]}d</small></td>'
                        f'<td>{r["blend"]}%</td><td class="wrap">{e(r["tef"])}</td><td class="wrap why">{e("; ".join(r["why"]))}</td></tr>')
        out.append('<h2>Watch list</h2><p class="note">Passed the independent re-test but missed at least one rule.</p><div class="tw"><table>'
                   '<thead><tr><th>Name</th><th>Side</th><th>Re-test</th><th>Brier size</th><th>TEF</th><th>Why it is not a trade</th></tr></thead><tbody>'
                   + "".join(rows) + "</tbody></table></div>")
    cuts = ", ".join(f"{e(k)} ({v})" for k, v in sorted(o.get("cut_reasons", {}).items(), key=lambda kv: -kv[1]))
    out.append(f'<p class="note">Cut: {cuts or "none"}. Generated {e(o["generated"])}.</p>')
    return "\n".join(out)


def build():
    d, w = load("latest.json"), load("latest_weekly.json")
    today = date.today()
    macro = [m for m in EC.MACRO if today.isoformat() <= m[0] <= (today + timedelta(days=21)).isoformat()]
    ev = EC.load(); held_soon = []
    try:
        pos = json.loads((WEB / "data" / "option_positions.json").read_text(encoding="utf-8"))
        held = sorted({str(p.get("ticker") or "").split(".")[0] for p in pos if not p.get("closed") and p.get("status") == "filled"})
        held_soon = [(ev["earnings"].get(t), t) for t in held if ev["earnings"].get(t) and ev["earnings"][t] <= (today + timedelta(days=21)).isoformat()]
    except Exception:
        pass
    week = ('<h2>Next three weeks</h2><p class="note">Macro: ' + (", ".join(f"{m[2]} {m[0]}" for m in macro) or "none listed")
            + ". Held names reporting: " + (", ".join(f"{t} {dd}" for dd, t in sorted(held_soon)) or "none") + ".</p>")
    body = f'''<div class="qlab">
<div class="cd-tabs" role="tablist"><button role="tab" data-t="d" aria-selected="true">Daily</button><button role="tab" data-t="w" aria-selected="false">Weekly</button></div>
<section id="t-d">{section(d, "Daily")}</section>
<section id="t-w" hidden>{section(w, "Weekly")}</section>
{week}
<p class="note">Internal desk research (not for clients). Every candidate is re-tested on its own history; feeds are weighted by their live record.
Research only - nothing here places a trade; option strikes are indicative and priced on the live chain at entry. Engine: candidates.py.</p>
</div>
<script>document.querySelectorAll('.cd-tabs button').forEach(b=>b.onclick=()=>{{document.querySelectorAll('.cd-tabs button').forEach(x=>x.setAttribute('aria-selected',x===b));
document.getElementById('t-d').hidden=b.dataset.t!=='d';document.getElementById('t-w').hidden=b.dataset.t!=='w';}});</script>'''
    page = ('<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Candidates</title><style>{QL.PAGE_CSS}</style><style>{QL.CSS}</style><style>{CSS}</style></head><body>'
            + _build_research_nav_html("TESTING", "🎯 Candidates")
            + _aq_chrome_header("Candidates", "Daily and weekly trade candidates - every feed, re-tested, sized, with exits")
            + '<div class="wrap"><h1>Candidates</h1>' + body + '</div>'
            + _aq_chrome_footer(f"Built {datetime.now():%b %d, %Y %H:%M}") + "</body></html>")
    (WEB / "candidates.html").write_text(page, encoding="utf-8")
    print(f"Saved: {WEB / 'candidates.html'}")


if __name__ == "__main__":
    build()
