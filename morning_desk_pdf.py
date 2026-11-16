"""morning_desk_pdf.py - a printable PDF of the AQI Morning Desk (Brad 2026-11-10: "can u build a pdf for this?").

    build(data)  renders one edition of morning_desk/desk.json to morning_desk/pdf/AQI_Morning_Desk_<date>_<edition>.pdf with headless Edge. morning_desk.py calls it on every build.

Internal desk sheet: nothing is transmitted, and it is not a client document.
"""
import html, shutil, subprocess, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "morning_desk" / "pdf"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
E = lambda v: html.escape("" if v is None else str(v))
PILL = {"Valid": "ok", "In book": "ok", "Weak": "wa", "Late": "wa", "Out": "ba", "No price": "pl", "No levels": "pl", "Candidate": "ok", "No trade": "pl"}

CSS = """
@page{size:letter landscape;margin:.4in}
*{box-sizing:border-box}
body{font:10.5px/1.35 'Segoe UI',Arial,sans-serif;color:#1c2730;margin:0}
.top{display:flex;justify-content:space-between;align-items:baseline;border-bottom:2px solid #2C5468;padding-bottom:5px}
.top b{font-size:16px;color:#2C5468}
.top span{color:#5b6b76}
h1{font:400 18px/1.25 Georgia,serif;margin:9px 0 8px}
h2{font-size:12.5px;color:#2C5468;margin:13px 0 4px;break-after:avoid}
.tiles{display:flex;gap:8px;margin-bottom:2px}
.tile{flex:1;border:1px solid #d7dfe4;border-radius:4px;padding:5px 7px}
.tile i{display:block;font-style:normal;color:#5b6b76;font-size:9px}
.tile b{font-weight:600}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th{font-size:9px;font-weight:600;color:#5b6b76;text-align:left;border-bottom:1px solid #9fb0bb;padding:3px 5px}
td{border-bottom:1px solid #e4e9ec;padding:3px 5px;vertical-align:top}
tr{break-inside:avoid}
td small{display:block;color:#5b6b76;font-size:8.5px}
.st{background:#faecea}.tk{background:#e9f3ed}
.pill{display:inline-block;border-radius:9px;padding:0 7px;font-size:9px;font-weight:600;white-space:nowrap}
.ok{background:#dcefe3;color:#1f6b41}.wa{background:#f8ecd2;color:#7a5608}.ba{background:#f6dbd7;color:#9b2c20}.pl{background:#e9eef1;color:#4d5c66}
ul{margin:0;padding:0;list-style:none}li{padding:2px 0}
.note{color:#5b6b76;font-size:9px;margin:4px 0 0}
.foot{margin-top:10px;border-top:1px solid #d7dfe4;padding-top:5px;color:#5b6b76;font-size:9px}
"""


def pill(s):
    return f'<span class="pill {PILL.get(s, "pl")}">{E(s)}</span>'


def px(v):
    return "-" if v is None else (f"{float(v):,.4f}" if abs(float(v)) < 5 else f"{float(v):,.2f}")   # ratio pairs and copper need 4 decimals


def rung(v, q, cls):
    return f'<td class="{cls}">{px(v)}' + (f"<small>sell {E(q)}</small>" if q not in (None, 0) else "") + "</td>"


def render(d):
    s = d["status"][0]
    out = [f'<div class="top"><b>AQI Morning Desk</b><span>{E(s["date"])} &middot; {E(s["edition"])} edition &middot; built {E(s["built_at"][11:])} ET &middot; ideas dated {E(s["ideas_asof"])}</span></div>', f'<h1>{E(s["headline"])}</h1>']
    tiles = [("Data", s["data_status"]), ("Stock gaps", s["gap_status"]), ("Futures gaps", s["fut_status"]), ("Event today", s["event_today"]), ("Stock loss if every stop hits", f'{s["stock_risk_pct"]}% of account')]
    if s.get("tape"): tiles.insert(0, ("Market now", s["tape"]))
    out.append('<div class="tiles">' + "".join(f"<div class=tile><i>{E(a)}</i><b>{E(b)}</b></div>" for a, b in tiles) + "</div>")
    if s.get("midday_at"):
        rows = "".join(f'<tr><td><b>{E(t["sym"])}</b></td><td>{pill(t.get("midday_status"))}</td><td>{px(t.get("last"))}</td><td>{"-" if t.get("vs_ref") is None else format(t["vs_ref"], "+.2f") + "%"}</td><td>{px(t.get("session_low"))}</td><td>{px(t.get("session_high"))}</td><td>{E(t.get("midday_note"))}</td></tr>' for t in d["trades"])
        out.append(f'<h2>Midday check, prices at {E(s["midday_at"])} ET</h2><table><tr><th>Name</th><th>Status</th><th>Last</th><th>vs reference</th><th>Day low</th><th>Day high</th><th>What to do</th></tr>{rows}</table>')
    if d["flags"]:
        out.append("<h2>Read this first</h2><ul>" + "".join(f'<li>{pill("Act") if f["level"] == "act" else pill("Watch")} {E(f["text"])}</li>'.replace('pl">Act', 'ba">Act').replace('pl">Watch', 'wa">Watch') for f in d["flags"]) + "</ul>")
    if d["gaps"]:
        out.append("<h2>Gap read</h2><table><tr><th>Name</th><th>Gap %</th><th>Past cases</th><th>Finished higher %</th><th>Its group %</th><th>Normal %</th><th>Verdict</th><th>Why</th></tr>" + "".join(f'<tr><td><b>{E(g["tk"])}</b><small>{E(g["lens"])}</small></td><td>{g["gap"]:.2f}</td><td>{E(g["n"])}</td><td>{E(g["win"])}</td><td>{E(g["group_win"])}</td><td>{E(g["base"]) or "-"}</td><td>{pill(g["verdict"])}</td><td>{E(g["why"])} {E(g["note"])}</td></tr>' for g in d["gaps"]) + "</table>")
    else:
        out.append(f'<h2>Gap read</h2><p class="note">{E(s["gap_status"])}. No name past its trigger in this read.</p>')
    if d["trades"]:
        rows = ""
        for t in d["trades"]:
            odds = f'{t["win"]:.0f}% vs {t["base"]:.0f}%' + (f', {t["n"]} cases' if t.get("n") is not None else "")
            rows += (f'<tr><td><b>{E(t["sym"])}</b></td><td>{E(t["action"] or t["structure"])}<small>{E(t["source"])} &middot; {E(t["tef"])}</small></td><td>{px(t["ref_px"])}</td>' + rung(t["l2"], t["l2_qty"], "st") + rung(t["l1"], t["l1_qty"], "st") +
                     "".join(rung(t[f"t{i}"], t[f"q{i}"], "tk") for i in (1, 2, 3, 4)) + f'<td>{E(t["exit_date"])}</td><td>{odds}</td></tr>')
        out.append(f"<h2>Trade sheet</h2><table><tr><th>Name</th><th>Action</th><th>Reference</th><th>L2 stop</th><th>L1 stop</th><th>Take 1</th><th>Take 2</th><th>Take 3</th><th>Take 4</th><th>Exit by</th><th>Odds</th></tr>{rows}</table>")
        notes = sorted({t["note"] for t in d["trades"] if t.get("note")})
        out.append(f'<p class="note">Levels come from the last close, so reset them to your fill. Stock takes are +4/8/12/16% and stops -3/-6% from the fill. L1 sells 20%; L2 sells the balance. Option levels are stock prices.</p>')
        for n in notes: out.append(f'<p class="note">{E(n)}</p>')
    else:
        out.append('<h2>Trade sheet</h2><p class="note">No trade cleared the desk rules today.</p>')
    if d["macro"]:
        fm = lambda v, sg: "-" if v is None else f"{sg}{v:.1f} bp"
        out.append("<h2>Macro</h2><table><tr><th>Market</th><th>Read</th><th>L2 stop</th><th>L1 stop</th><th>Take 1</th><th>Take 2</th><th>Take 3</th><th>Take 4</th><th>Exit by</th><th>Odds</th></tr>" + "".join(
            f'<tr><td><b>{E(m["market"])}</b><small>{E(m["vehicle"])}</small></td><td>{E(m["read"])}<small>{E(m["mandate"])}</small></td><td class="st">{fm(m.get("l2"), "-")}<small>sell the rest</small></td><td class="st">{fm(m.get("l1"), "-")}<small>sell 20%</small></td>' +
            "".join(f'<td class="tk">{fm(m.get(f"t{i}"), "+")}<small>sell {p}%</small></td>' for i, p in zip((1, 2, 3, 4), (20, 30, 30, 20))) + f'<td>{E(m.get("exit_date"))}</td><td>{m["win"]:.1f}% vs {m["base"]:.1f}%, {m["n"]} cases</td></tr>' for m in d["macro"]) + '</table><p class="note">Basis points from your entry, in the direction of the trade. No size is set for macro trades.</p>')
    if d["watch"]:
        out.append("<h2>Passed the test, not on the sheet</h2><table><tr><th>Name</th><th>Structure</th><th>Win %</th><th>Normal %</th><th>Why it is out</th></tr>" + "".join(f'<tr><td><b>{E(w["sym"])}</b></td><td>{E(w["structure"])}</td><td>{float(w["win"]):.0f}</td><td>{float(w["base"]):.0f}</td><td>{E(w["why"])}</td></tr>' for w in d["watch"]) + "</table>")
    out.append('<div class="foot">Internal desk sheet, not a client document. Nothing here is sent to the broker. A gap through a level fills at the open, so an overnight move can cost more than the loss shown.</div>')
    return f'<!doctype html><meta charset="utf-8"><title>AQI Morning Desk {E(s["date"])}</title><style>{CSS}</style>' + "".join(out)


def build(d):
    s = d["status"][0]
    OUT.mkdir(parents=True, exist_ok=True)
    pdf = OUT / f'AQI_Morning_Desk_{s["date"]}_{s["edition"].replace("-", "")}.pdf'
    page = OUT / "_last.html"
    page.write_text(render(d), encoding="utf-8")
    prof = tempfile.mkdtemp(prefix="md_edge_")
    if pdf.exists(): pdf.unlink()
    try:
        subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--no-pdf-header-footer", "--virtual-time-budget=4000", f"--print-to-pdf={pdf}", page.resolve().as_uri()],
                       timeout=90, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):                  # the Edge launcher can return before the print finishes
            if pdf.exists() and pdf.stat().st_size > 2000: break
            time.sleep(1)
        time.sleep(1)
    finally:
        shutil.rmtree(prof, ignore_errors=True)
    if not pdf.exists() or pdf.stat().st_size < 2000: raise RuntimeError("Edge did not write the PDF")
    return pdf


def render_tickets(d, key, title, intro):
    """Brad 2026-11-16 ('write the PDF of the close tickets'): one ticket section of desk.json (intraday / strategy / weekly) as a printable sheet."""
    s, T = d["status"][0], d.get(key) or []
    asof = s.get({"intraday": "intraday_asof", "strategy": "strategy_asof", "weekly": "weekly_asof"}[key])
    syms = {t["sym"] for t in T}
    flags = [f for f in d["flags"] if any(f["text"].startswith(x + " ") or f["text"].startswith(x + ":") for x in syms)]
    loss = sum(t.get("loss_usd") or 0 for t in T); size = sum(t.get("size_pct") or 0 for t in T)
    out = [f'<div class="top"><b>AQI {E(title)}</b><span>{E(asof)} &middot; printed {E(s["built_at"])} ET</span></div>',
           f'<h1>{len(T)} tickets pass the house test and the TEF gate</h1>',
           '<div class="tiles">' + "".join(f"<div class=tile><i>{E(a)}</i><b>{E(b)}</b></div>" for a, b in [
               ("Longs / shorts", f'{sum(t["side"] == "long" for t in T)} / {sum(t["side"] == "short" for t in T)}'),
               ("Size if every ticket is taken", f"{size:.0f}% of NAV"), ("Loss if every stop hits", f"${loss:,.0f}"), ("Data", s["data_status"])]) + "</div>",
           f'<p class="note">{E(intro)}</p>']
    if flags: out.append("<h2>Read this first</h2><ul>" + "".join(f'<li><span class="pill wa">Watch</span> {E(f["text"].replace(" intraday ", " ") if "close" in str(asof) else f["text"])}</li>' for f in flags) + "</ul>")
    rows = ""
    for t in T:
        odds = f'{t["win"]:.0f}% vs {t["base"]:.0f}%, {t["n"]} cases, p {t["p"]}'
        qty = f'{E(t.get("qty"))} {E(t.get("unit"))}' if t.get("qty") else "-"
        rows += (f'<tr><td><b>{E(t["sym"])}</b><small>{E(t["side"])} &middot; {E(t.get("size_pct"))}% NAV &middot; {qty}</small></td>'
                 f'<td>{E(t.get("structure") or t.get("action"))}<small>{E(t.get("signal"))}</small></td><td>{px(t.get("ref_px")) if t.get("ref_px") is not None else "-"}</td>'
                 + rung(t.get("l2"), t.get("l2_qty"), "st") + rung(t.get("l1"), t.get("l1_qty"), "st") + "".join(rung(t.get(f"t{i}"), t.get(f"q{i}"), "tk") for i in (1, 2, 3, 4))
                 + f'<td>{E(t.get("exit_date"))}<small>{E(t.get("horizon"))}</small></td><td>{odds}<small>{"-" if t.get("loss_usd") is None else "both stops $" + format(t["loss_usd"], ",.0f")}</small></td></tr>')
    out.append(f"<h2>Tickets</h2><table><tr><th>Name</th><th>Trade and trigger</th><th>Reference</th><th>L2 stop</th><th>L1 stop</th><th>Take 1</th><th>Take 2</th><th>Take 3</th><th>Take 4</th><th>Exit by</th><th>Odds</th></tr>{rows}</table>")
    out.append('<p class="note">Levels are worked from the reference price, so reset them to your fill. Stock takes are +4/8/12/16% and stops -3/-6%; futures and pairs use volatility rungs (takes every 0.5 sigma, L1 -0.6 sigma sells 20%, L2 -1.2 sigma the balance). Option levels are prices of the underlying. Pairs are equal dollars on each leg.</p>')
    out.append('<div class="foot">Internal desk sheet, not a client document. Nothing here is sent to the broker. The screen found no edge for any class as a whole, so these are leads; each ticket is sized on its own, so pick among them. A gap through a level fills at the open.</div>')
    return f'<!doctype html><meta charset="utf-8"><title>AQI {E(title)} {E(s["date"])}</title><style>{CSS}</style>' + "".join(out)


def _print(html_txt, pdf):
    page = OUT / "_last_tickets.html"; page.write_text(html_txt, encoding="utf-8")
    prof = tempfile.mkdtemp(prefix="md_edge_")
    if pdf.exists(): pdf.unlink()
    try:
        subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--no-pdf-header-footer", "--virtual-time-budget=4000", f"--print-to-pdf={pdf}", page.resolve().as_uri()],
                       timeout=90, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            if pdf.exists() and pdf.stat().st_size > 2000: break
            time.sleep(1)
        time.sleep(1)
    finally:
        shutil.rmtree(prof, ignore_errors=True)
    if not pdf.exists() or pdf.stat().st_size < 2000: raise RuntimeError("Edge did not write the PDF")
    return pdf


def build_tickets(d, key="intraday"):
    s = d["status"][0]; OUT.mkdir(parents=True, exist_ok=True)
    asof = str(s.get("intraday_asof") or "")
    title = {"intraday": "Close Tickets" if "close" in asof else "Intraday Tickets", "strategy": "Unusual Moves Strategy Tickets", "weekly": "Weekly Tickets"}[key]
    intro = {"intraday": "The Unusual Moves Strategy rerun on today's prices: each instrument's move tested against its own history since 2023 on the house model (edge 5 pts, p < 0.10), then the TEF gate (fade of the move, Brier size, no earnings in the hold, one bet per group, book check).",
             "strategy": "The Unusual Moves Strategy on the last close.", "weekly": "Weekly unusual moves; a ledger-only model since Nov 15 with no forward record yet."}[key]
    return _print(render_tickets(d, key, title, intro), OUT / f'AQI_{title.replace(" ", "_")}_{s["date"]}.pdf')


if __name__ == "__main__":
    import json, sys
    print(build_tickets(json.loads((ROOT / "morning_desk" / "desk.json").read_text(encoding="utf-8")), sys.argv[1] if len(sys.argv) > 1 else "intraday"))
