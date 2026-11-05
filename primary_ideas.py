"""primary_ideas.py - the Flash Report's 'Today's primary ideas' (Brad 2026-10-13: "focus on our daily testing and range reversals and
bring these ideas to the forefront moving forward").

Daily Testing (equities + commodities) and Range-Close completed reversals, all judged by the SAME house model (tw_model: time-weighted
1/6/8/10 analogs + truth test edge >= +5 pts, p < 0.10 on the effective n). They skip the funnel's independent MA-stretch re-test (they
carry their own test); the funnel stays below them on the Flash Report as a second opinion.
TRADE = desk Brier size > 0 (Brier only since 2026-11-02; was the Kelly+Brier Blend) + no earnings in the window + no conflict with the open book + not a data suspect; otherwise WATCH with the reason.
Research only - it places no trades.
"""
import html, json, re
from datetime import datetime
from pathlib import Path
import numpy as np
import event_calendar as EC
import tw_model as TWM

ROOT = Path(__file__).parent
WEB = ROOT / "web"
import vehicle as _veh
NAV = _veh.nav(1_250_000)                 # LIVE: IBKR net liquidation (2026-10-25: was the demo's $1.25M)
E = html.escape


def _load(p, default=None):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception: return default


def _suspect(sym):
    """data-suspect guard (the MA Stretch Lab's rule): a one-day move > 50% in the last 63 sessions (CTVA spin-off 2026-10-01)."""
    c = (_load(WEB / "data" / "rc_hist" / f"{sym}.json") or {}).get("c") or []
    t = c[-64:]
    return any(t[i - 1] and abs(t[i] / t[i - 1] - 1) > 0.5 for i in range(1, len(t)))


def _data_alert(sym):
    """2026-11-02 (Brad: 'we need to have alerts for incorrect data'): integrity_check's Data quality check lists every symbol whose stored
    data is stale, unfinished or suspect; an idea on one of them cannot be a TRADE until the data is fixed."""
    try:
        I = _load(Path(__file__).parent / "web" / "data" / "integrity.json", {}) or {}
        for c in I.get("checks", []):
            if c.get("name") == "Data quality":
                for it in c.get("items", []):
                    if it.get("kind") == "fetch": continue        # a missed fetch alone is not bad data (the stored-data checks decide)
                    if it.get("sym") in (sym, sym.split("/")[0], (sym.split("/") + [""])[1]) and it.get("level") in ("WARN", "FAIL"):
                        return it.get("what", "data problem")
    except Exception:
        pass
    return None


def _sess_after(d0, h):
    try: return str(np.busday_offset(np.datetime64(str(d0)[:10]), int(h), roll="forward"))
    except Exception: return ""


def _rows():
    rows = []
    for fn, src, page in (("dt_ideas.json", "Daily Testing", "daily_testing.html"),
                          ("dt_ideas_commodities.json", "Daily Testing · commodities", "daily_testing_commodities.html")):
        o = _load(WEB / "data" / fn) or {}
        a = str(o.get("asof") or "")[:10]
        for i in o.get("ideas", []):
            rows.append(dict(src=src, page=page, asof=a, sym=i["t"], dir=i["dir"], win=i.get("favw_x", i["favw"]), base=i["base_favw"],
                             n=i["n"], neff=i.get("neff") or i["n"], pval=i.get("pval"), med=i["favm"], h=i["h"], px=i["px"],
                             p25=i.get("p25"), p75=i.get("p75"), struct=i.get("struct", ""),
                             sdet=re.sub(r"<[^>]+>", "", html.unescape(i.get("sdet", ""))), signal=i.get("lead", ""), focus=i.get("focus")))
    fp = WEB / "data" / "cand_rangeclose.json"
    rc = _load(fp) or []
    rc_asof = ""
    if fp.exists():
        d = np.datetime64(datetime.fromtimestamp(fp.stat().st_mtime).strftime("%Y-%m-%d"))
        rc_asof = str(np.busday_offset(d, 0, roll="backward"))          # a weekend rebuild stays on Friday's session
    for c in rc:
        if c.get("base") is None: continue                                  # pre-2026-10-13 file without the weighted model
        L = c["trade"] == "long"
        rows.append(dict(src="Range-Close reversal", page="range_close.html", asof=rc_asof, sym=c["inst"], dir=c["trade"],
                         win=c["w21"] if L else 100 - c["w21"], base=c["base"], n=c["n"], neff=c.get("neff") or c["n"], pval=c.get("pval"),
                         med=c["m21"] if L else -c["m21"], h=c.get("h") or 21, px=c.get("px"), p25=c.get("p25"), p75=c.get("p75"),
                         struct="Long stock" if L else "Short stock (or a wide put spread)", sdet="",
                         signal=str(c.get("signal", "")).split(" · ")[0], focus=c.get("focus")))
    return [r for r in rows if r.get("base") is not None and r.get("px")]


def build(held):
    """held = flash.held_book() rows {sym, dir, label}. Returns (ideas, latest session)."""
    rows = _rows()
    latest = max((r["asof"] for r in rows if r["asof"]), default="")
    ev = EC.load(); out = {}
    for r in sorted(rows, key=lambda r: r["src"] != "Daily Testing"):
        k = (r["sym"], r["dir"])
        if k in out:                                                        # same name + side from two feeds = one idea, two confirmations
            if r["src"] not in out[k]["srcs"]: out[k]["srcs"].append(r["src"])
            continue
        L = r["dir"] == "long"
        r.update(TWM.blend_size(r["win"], r["base"], r["neff"], r["med"]))
        adverse = r["p25"] if L else r["p75"]
        r["target"] = r["px"] * (1 + r["med"] / 100) if L else r["px"] * (1 - r["med"] / 100)
        # the 25th-pct outcome is the thesis-fails level - unless it is itself IN the trade's favour (a very high-win setup: WAT 2026-10-21,
        # 93% win), when it would sit above a long's entry; then there is no measured fail level and the house stop applies
        r["fail"] = r["px"] * (1 + adverse / 100) if adverse is not None and (adverse < 0 if L else adverse > 0) else None
        r["t_exit"] = _sess_after(r["asof"] or latest, r["h"])
        r["events"] = [e for e in EC.events_between(r["sym"], r["asof"] or latest, r["t_exit"] or "9999", ev) if e[1] == "earnings"]
        r["held"] = [x for x in held if x["sym"] == r["sym"]]
        conflict = [x for x in r["held"] if x["dir"] != r["dir"]]
        why = []
        if _suspect(r["sym"]): why.append("DATA SUSPECT - a >50% one-day move in the last 63 sessions (unadjusted corporate action?)")
        _da = _data_alert(r["sym"])
        if _da: why.append("DATA ALERT - " + _da)
        if r["blend"] <= 0: why.append(f"desk Brier size 0 (edge {r['win'] - r['base']:+.0f} pts over the base x a {r['med']:+.2f}% median payoff sizes under the 1% band)")
        if r["events"]: why.append("earnings in the window: " + ", ".join(f"{e[2]} {e[0]}" for e in r["events"]))
        if conflict: why.append("CONFLICTS with the book: " + "; ".join(x["label"] for x in conflict))
        r["why"] = why; r["tier"] = "trade" if not why else "watch"; r["srcs"] = [r["src"]]
        r["stale"] = bool(latest and r["asof"] and r["asof"] < latest)
        r["rank"] = abs(r["med"]) * (r["win"] - r["base"]) / 10
        out[k] = r
    ideas = sorted(out.values(), key=lambda r: (r["tier"] != "trade", r["stale"], -r["rank"]))
    ideas = _cluster(ideas, held)
    return sorted(ideas, key=lambda r: (r["tier"] != "trade", r["stale"], -r["rank"])), latest


_CL = {}
def _rets(sym):
    """last 60 daily returns keyed by date from rc_hist (None when the name has no history file)."""
    if sym not in _CL:
        d = _load(WEB / "data" / "rc_hist" / f"{sym}.json") or {}
        c, dt = d.get("c") or [], d.get("dates") or []
        _CL[sym] = {dt[i]: c[i] / c[i - 1] - 1 for i in range(max(1, len(c) - 60), len(c)) if c[i - 1]} if len(c) > 30 else None
    return _CL[sym]


def _corr(a, b):
    ra, rb = _rets(a), _rets(b)
    if not ra or not rb: return None
    k = sorted(set(ra) & set(rb))
    if len(k) < 20: return None
    return float(np.corrcoef([ra[x] for x in k], [rb[x] for x in k])[0, 1])


def _theme(sym):
    try:
        from regime_blend import regime_for
        rg = regime_for(sym) or {}; return rg.get("key") or rg.get("theme")
    except Exception:
        return None


def _cluster(ideas, held):
    """ONE BET PER CLUSTER (Brad 2026-10-13, same rule as the funnel): same direction and 60-session return correlation >= 0.7, or the same
    regime theme (energy / semis / memory). Ideas arrive ranked, so the first TRADE in a cluster leads it; later trade-tier members
    become WATCH 'same bet as X'. Each idea also notes the held positions it ADDS to (same direction, corr >= 0.7 or same theme)."""
    leaders = []
    for r in ideas:
        r["theme"] = _theme(r["sym"])
        r["adds_to"] = []
        for h in held:
            if h["sym"] == r["sym"] or h["dir"] != r["dir"]: continue
            c = _corr(r["sym"], h["sym"])
            if (c is not None and c >= 0.7) or (r["theme"] and r["theme"] == _theme(h["sym"])):
                why_ = ([f"{r['theme']} theme"] if r["theme"] and r["theme"] == _theme(h["sym"]) else []) + ([f"corr {c:.2f}"] if c is not None else [])
                r["adds_to"].append(f'{h["label"][:40]} ({", ".join(why_)})')
        if r["tier"] != "trade":
            continue
        dup = None
        for L in leaders:
            if L["dir"] != r["dir"]: continue
            c = _corr(r["sym"], L["sym"])
            if (c is not None and c >= 0.7) or (r["theme"] and r["theme"] == L["theme"]):
                dup = (L["sym"], c, r["theme"] if r["theme"] == L["theme"] else None); break
        if dup:
            r["tier"] = "watch"; r["cluster_of"] = dup[0]
            r["why"].append(f"same bet as {dup[0]} (" + (f"60-session corr {dup[1]:.2f}" if dup[1] is not None else "") +
                            (", " if dup[1] is not None and dup[2] else "") + (f"{dup[2]} theme" if dup[2] else "") + ")")
        else:
            leaders.append(r)
    for L in leaders:
        L["cluster"] = [r["sym"] for r in ideas if r.get("cluster_of") == L["sym"]]
    return ideas


def _fx(v):
    return "—" if v is None else (f"{v:,.2f}" if abs(v) < 1000 else f"{v:,.0f}")


def to_html(ideas, latest):
    if not ideas:
        return '<p class="none">No Daily Testing or Range-Close idea passed the truth test on the latest session.</p>'
    cards = []
    for r in ideas:
        L = r["dir"] == "long"; tr = r["tier"] == "trade"
        size = (f'{r["blend"]*100:.2f}% NAV = ${round(r["blend"]*NAV):,}<small> (Kelly {r["kelly"]*100:.1f}% · Brier {r["brier"]*100:.1f}%; options risk capped at 0.75% NAV)</small>'
                if r["blend"] > 0 else f'0 · no trade<small> (Kelly {r["kelly"]*100:.1f}% · Brier {r["brier"]*100:.1f}%)</small>')
        held = "; ".join(("HELD same side: " if x["dir"] == r["dir"] else "CONFLICT: ") + x["label"] for x in r["held"]) or "not held"
        if r.get("adds_to"): held += " · ADDS TO held: " + "; ".join(r["adds_to"])
        if r.get("cluster"): held += " · leads one bet with: " + ", ".join(r["cluster"])
        why = f'<tr><td>Why watch</td><td class="why">{E("; ".join(r["why"]))}</td></tr>' if r["why"] else ""
        stale = f'<span class="pstale">older session {E(r["asof"])}</span>' if r["stale"] else ""
        sig = f' · {E(r["signal"])}' if r["signal"] else ""
        pv = _fx(r["pval"]) if r["pval"] is not None else "—"
        cards.append(
            f'<div class="pcard {"ptrade" if tr else "pwatch"}">'
            f'<div class="ph"><span class="ptag {"t" if tr else "w"}">{"TRADE" if tr else "WATCH"}</span><b class="psym">{E(r["sym"])}</b>'
            f'<span class="pdir {"l" if L else "s"}">{"LONG" if L else "SHORT"}</span><span class="psrc">{E(" + ".join(r["srcs"]))}{sig}</span>{stale}</div>'
            f'<div class="pk"><div><i>Win vs base</i><b>{r["win"]:.0f}% vs {r["base"]:.0f}%</b><small>+{r["win"]-r["base"]:.0f} pts · p {pv}</small></div>'
            f'<div><i>Median move</i><b>{r["med"]:+.2f}%</b><small>in the trade\'s favour · {r["h"]} sessions</small></div>'
            f'<div><i>Analogs</i><b>{r["n"]}</b><small>effective n {r["neff"]:.0f} (weighted)</small></div>'
            f'<div><i>Size (Brier)</i><b>{size}</b></div></div>'
            f'<table class="pt"><tr><td>Structure</td><td><b>{E(r["struct"])}</b> {E(r["sdet"])}</td></tr>'
            f'<tr><td>Levels</td><td>ref {_fx(r["px"])} · target <b class="p">{_fx(r["target"])}</b> · thesis fails <b class="n">{_fx(r["fail"])}</b> · time exit <b>{E(r["t_exit"])}</b></td></tr>'
            f'<tr><td>Book</td><td>{E(held)}</td></tr>{why}'
            + (f'<tr><td>Recent</td><td>{E(TWM.focus_txt(r["focus"]))} <span class="dim">(each period vs its own normal; display only)</span></td></tr>' if r.get("focus") else "")
            + '</table>'
            f'<div class="links"><a href="name_report.html?t={E(r["sym"])}">Name Report →</a><a href="{r["page"]}">Source page →</a></div></div>')
    nt = sum(1 for r in ideas if r["tier"] == "trade")
    return (f'<p class="note" style="margin-top:0">Session {E(latest)} · {len(ideas)} idea{"s" if len(ideas) != 1 else ""} passed the house truth test on '
            f'time-weighted history (2026 ×10 · Tariffs→2025 ×8 · Apr 2023→Tariffs ×6 · earlier ×1; edge ≥ +5 pts, p &lt; 0.10 on the weighted sample) · '
            f'<b>{nt} clear every desk rule</b> (Brier size &gt; 0, no earnings in the window, no conflict with the book, clean data, one bet per correlated cluster: 60-session corr ≥ 0.7 or the same regime theme).</p>' + "".join(cards))


CSS = """
.pcard{border:1px solid #DCE4E8;border-radius:12px;padding:12px 14px;margin:10px 0;background:#fff}
.pcard.ptrade{border-left:4px solid #1B7A43}.pcard.pwatch{border-left:4px solid #C9A227}
.ph{display:flex;align-items:center;gap:9px;flex-wrap:wrap}.psym{font-size:18px}.psrc{font-size:12px;color:#5F6E78}
.ptag{font-size:10.5px;font-weight:800;letter-spacing:.5px;border-radius:5px;padding:2px 7px;color:#fff}.ptag.t{background:#1B7A43}.ptag.w{background:#9A7B10}
.pdir{font-size:11px;font-weight:800;border-radius:5px;padding:2px 7px;color:#fff}.pdir.l{background:#1B7A43}.pdir.s{background:#B22222}
.pstale{font-size:11px;color:#9A7B10;font-weight:700}
.pk{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:10px 0}
@media(max-width:700px){.pk{grid-template-columns:repeat(2,minmax(0,1fr))}}
.pk>div{background:#F7F9F9;border:1px solid #E4E7E7;border-radius:9px;padding:7px 9px;font-size:13px}
.pk i{display:block;font-style:normal;font-size:10px;font-weight:800;letter-spacing:.4px;text-transform:uppercase;color:#5F6E78}
.pk b{display:block;font-size:15px}.pk small{color:#5F6E78;font-size:11px;font-weight:400}
.pt{width:100%;border-collapse:collapse;font-size:13px}.pt td{padding:4px 0;border-top:1px solid #EEF2F4;vertical-align:top}
.pt td:first-child{width:95px;color:#5F6E78;font-weight:700;font-size:12px}.pt .why{color:#7A5B00}
"""
