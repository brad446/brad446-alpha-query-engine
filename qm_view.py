"""qm_view.py - the AQI terminal's "Query Machine briefs" block (Radar tab). Reads web/data/qm_briefs.json (written by qm_ingest.py).
Staged research only: nothing here is an order."""
import html as H
import json
from pathlib import Path

import vehicle as _veh

SRC = Path(__file__).parent / "web" / "data" / "qm_briefs.json"
QM_URL = "https://alphaquery-research.pages.dev/query_machine.html"


def _p(v, d=1):
    return "&mdash;" if v is None else f"{v:+.{d}f}%"


def _size(b, nlv):
    """Dollar size of one brief on today's live NLV. Terminal only: briefs and web/data/qm_briefs.json carry % of NAV, because the research site is public."""
    sz = b.get("sizing") or {}
    blend = sz.get("blend") or 0
    if not blend:
        return "&mdash;"
    if not nlv:
        return f"{blend}% NAV"
    if b.get("kind") == "spread":
        rp, per = sz.get("risk_pct_nav"), sz.get("usd_risk_per_spread")
        if not rp:
            return f"{blend}% tier"                     # sent before risk_pct_nav existed
        risk = rp / 100 * nlv
        if not per:
            return f"risk ${risk:,.0f}"
        return f'<b>{int(risk // per)} spreads</b><div style="color:#8b98a8;font-size:11px">risk ${risk:,.0f} at ${per:,.0f} each</div>'
    out = f"<b>${blend / 100 * nlv:,.0f}</b>"
    if b.get("mode") != "intraday" and b.get("kind") != "ratio" and b.get("horizon"):
        out += f'<div style="color:#8b98a8;font-size:11px">options risk cap ${0.0075 * nlv:,.0f}</div>'
    return out


def block(limit=10):
    try:
        B = json.loads(SRC.read_text(encoding="utf-8"))
    except Exception:
        B = []
    nlv = _veh.nav(0.0) or None                         # None if the live figure cannot be read: dollars are then not shown
    head = ('<div class="sec" style="margin-top:4px;border-top:2px solid #56d364;padding-top:13px"><h2 style="color:#7ee787">&#10067; Query Machine briefs &middot; '
            f'{len(B)}</h2><div class="d">Briefs you built on the research site&#39;s <a href="{QM_URL}" target="_blank" style="color:#7ee787">Query Machine</a> and sent '
            'to the desk. <b style="color:#9aa7b8">Staged, not deployed</b> &mdash; say the word in chat to book one (house sizing rules apply - Brier only since 2026-11-02; a Brier size of 0 is an override). '
            + (f'Dollars are on live NLV ${nlv:,.0f}.' if nlv else '<b style="color:#f0b429">Live NLV unavailable: sizes shown as % of NAV.</b>') + '</div></div>')
    if not B:
        return head + '<div class="d" style="color:#8b98a8;margin:6px 0 14px">No briefs sent yet.</div>'
    rows = ""
    for b in B[:limit]:
        st, sz, rk = b.get("stats") or {}, b.get("sizing") or {}, b.get("risk") or {}
        dr = b.get("direction") or "none"
        col = "#56d364" if dr == "long" else "#f85149" if dr == "short" else "#8b98a8"
        flag = (' <span style="color:#f0b429" title="recent regime disagrees">&#9888; ' + H.escape(", ".join(b.get("regime_flag") or [])) + "</span>") if b.get("regime_flag") else ""
        q = H.escape(b.get("question") or b.get("desc") or "")
        rows += (f'<tr title="{q}"><td style="white-space:nowrap">{H.escape((b.get("sent") or "")[:16])}</td>'
                 f'<td><b>{H.escape(b.get("ticker") or "")}</b><div style="color:#8b98a8;font-size:11px;max-width:420px">{H.escape(b.get("desc") or "")}</div></td>'
                 f'<td style="color:{col};font-weight:800;text-transform:uppercase">{H.escape(dr)}</td><td>{H.escape(b.get("horizon_label") or ("+" + str(b.get("horizon")) + "d"))}</td>'
                 f'<td>{(st.get("up") or 0):.0f}% vs {(st.get("base") or 0):.0f}% <span style="color:#8b98a8">n{st.get("n")}</span></td>'
                 f'<td>{_p(st.get("med"))}</td><td>{_p(rk.get("stop_pct"))} / {_p(rk.get("target_pct"))}</td>'
                 f'<td>{sz.get("kelly")} / {sz.get("brier")} / <b>{sz.get("blend")}</b>%</td><td style="white-space:nowrap">{_size(b, nlv)}</td><td>{H.escape(b.get("verdict") or "")}{flag}</td>'
                 f'<td style="color:#8b98a8">{H.escape(b.get("id") or "")}</td></tr>')
    return (head + '<div style="overflow-x:auto;margin:6px 0 16px"><table style="width:100%;border-collapse:collapse;font-size:12.5px">'
            '<thead><tr style="color:#8b98a8;text-align:left"><th>Sent</th><th>Brief</th><th>Side</th><th>Horizon</th><th>Odds</th><th>Median</th>'
            '<th>Stop / target</th><th>Kelly (ref) / Brier / size</th><th>Size on live NLV</th><th>Verdict</th><th>ID</th></tr></thead><tbody>' + rows + "</tbody></table></div>")
