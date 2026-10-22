"""live_view.py -> the terminal's LIVE tab (web_trading/live.html, built inside aqi_trading.py). Reads live/ (live_sync.py: the IBKR professional
account, read-only). Brad places every order in TWS; this page shows what the BROKER says: net liquidation, today's P&L, open positions at IBKR's
marks, and every fill with its commission. The Demo model ledger (frozen at the Oct 21 2026 close) stays on the other tabs.
"""
import html, json
from pathlib import Path
from datetime import datetime
BASE = Path(__file__).resolve().parent; LIVE = BASE / "live"

def _j(n, d):
    try: return json.loads((LIVE / n).read_text(encoding="utf-8"))
    except Exception: return d
def _m(v, d=0, plus=False):
    if v is None: return "&mdash;"
    s = f"{abs(v):,.{d}f}"; return ("+" if plus and v > 0 else "-" if v < 0 else "") + "$" + s
def _c(v): return "" if v is None else ("up" if v >= 0 else "dn")
def _e(s): return html.escape(str(s if s is not None else ""))

def _desc(p):
    if p.get("sec_type") == "OPT" or p.get("sec_type") == "FOP":
        return f'{_e(p["symbol"])} {_e(p.get("expiry") or "")} {p.get("strike") or ""}{_e(p.get("right") or "")}'
    if p.get("sec_type") == "FUT": return _e(p.get("local_symbol") or p["symbol"])
    return _e(p.get("local_symbol") or p["symbol"])

def body():
    A = _j("account.json", {}); P = _j("positions.json", {"positions": []}); F = _j("fills.json", {"fills": []}); N = _j("nav.json", {"points": []})
    pos, fills, pts = P.get("positions", []), F.get("fills", []), N.get("points", [])
    today = datetime.now().strftime("%Y-%m-%d"); ftoday = [f for f in fills if (f.get("time_et") or "").startswith(today)]
    pnl = A.get("pnl") or {}; nlv = A.get("nlv")
    first = next((p for p in pts if p.get("nlv")), None)
    since = (nlv - first["nlv"]) if nlv and first else None
    conn = A.get("connected")
    status = (f'<span class="chip"><i style="background:#3fb950"></i>IBKR connected <b>{_e(A.get("account", ""))}</b></span>' if conn else
              f'<span class="chip"><i style="background:#f85149"></i>Not synced <b>{_e(A.get("note") or "TWS not reachable")}</b></span>')
    comm = sum(f.get("commission") or 0 for f in ftoday)
    h = f"""<div class="sec"><h2>Live &middot; IBKR professional account</h2><div class="d">Firm capital, live from {_e(A.get("go_live") or "2026-10-22")}. Orders are placed by Brad in TWS;
      this page READS the account (read-only API) every pass &mdash; positions at IBKR's own marks, every fill with its commission. Nothing here can place an order.
      Last sync {_e(A.get("checked") or "never")}. The Demo model ledger (frozen at the Oct 21, 2026 close) is on the other tabs.</div></div>
      <div class="chips" style="margin:6px 0 12px">{status}</div>
      <div class="hero" style="display:flex;flex-wrap:wrap;gap:22px;padding:14px 16px;background:var(--panel);border:1px solid var(--line);border-radius:12px">
        <div class="hstat"><span class="s">Net liquidation</span><span class="v">{_m(nlv)}</span></div>
        <div class="hstat"><span class="s">Today's P&amp;L</span><span class="v {_c(pnl.get('daily'))}">{_m(pnl.get('daily'), plus=True)}</span></div>
        <div class="hstat"><span class="s">Unrealized</span><span class="v {_c(pnl.get('unrealized'))}">{_m(pnl.get('unrealized'), plus=True)}</span></div>
        <div class="hstat"><span class="s">Realized (today)</span><span class="v {_c(pnl.get('realized'))}">{_m(pnl.get('realized'), plus=True)}</span></div>
        <div class="hstat"><span class="s">NLV change since first sync</span><span class="v {_c(since)}">{_m(since, plus=True)}</span></div>
        <div class="hstat"><span class="s">Gross positions</span><span class="v">{_m(A.get('gross_position_value'))}</span></div>
        <div class="hstat"><span class="s">Maint. margin</span><span class="v">{_m(A.get('maint_margin'))}</span></div>
        <div class="hstat"><span class="s">Excess liquidity</span><span class="v">{_m(A.get('excess_liquidity'))}</span></div>
        <div class="hstat"><span class="s">Fills today &middot; commissions</span><span class="v">{len(ftoday)} &middot; {_m(-comm, 2) if comm else "$0"}</span></div>
      </div>"""
    rows = "".join(f"""<tr><td style="text-align:left"><b>{_desc(p)}</b><div class="dim" style="font-size:11px">{_e(p.get("sec_type"))}{(" &middot; " + _e((p.get("tag") or {}).get("feed", ""))) if p.get("tag") else " &middot; <span style='color:var(--warn)'>untagged</span>"}</div></td>
        <td>{p.get("qty"):,.0f}</td><td>{_m(p.get("avg_cost"), 2)}</td><td>{_m(p.get("mark"), 2)}</td><td>{_m(p.get("market_value"))}</td>
        <td class="{_c(p.get('unrealized_pnl'))}"><b>{_m(p.get("unrealized_pnl"), plus=True)}</b></td><td>{"" if p.get("pct_nlv") is None else f"{p['pct_nlv']:.1f}%"}</td><td>{_e(p.get("first_fill") or "")}</td></tr>"""
        for p in pos)
    h += f"""<div class="sec"><h2>Open positions &middot; {len(pos)}</h2><div class="d">IBKR's marks and average cost (options and futures: avg cost is per contract, including the multiplier).
      Tag each trade with its research source (Daily Testing, Range-Close, Query Machine ...) so the scorecard keeps working - say it in chat and it goes into live/tags.json.</div></div>
      <div style="overflow-x:auto"><table><thead><tr><th style="text-align:left">Position</th><th>Qty</th><th>Avg cost</th><th>Mark</th><th>Mkt value</th><th>Unrealized</th><th>% NLV</th><th>First fill</th></tr></thead>
      <tbody>{rows or '<tr><td colspan="8" style="text-align:center" class="dim">No open positions.</td></tr>'}</tbody></table></div>"""
    frows = "".join(f"""<tr><td style="text-align:left">{_e(f.get("time_et"))}</td><td style="text-align:left"><b>{_e(f.get("local_symbol") or f.get("symbol"))}</b> <span class="dim">{_e(f.get("sec_type"))}</span></td>
        <td class="{'up' if f.get('side') == 'BOT' else 'dn'}">{_e(f.get("side"))}</td><td>{(f.get("qty") or 0):,.0f}</td><td>{_m(f.get("price"), 4 if f.get("sec_type") in ("FOP", "FUT") else 2)}</td>
        <td>{_m(-(f.get("commission") or 0), 2) if f.get("commission") is not None else "&mdash;"}</td><td class="{_c(f.get('realized_pnl'))}">{_m(f.get("realized_pnl"), plus=True) if f.get("realized_pnl") else "&mdash;"}</td><td>{_e(f.get("exchange"))}</td></tr>"""
        for f in reversed(fills[-200:]))
    h += f"""<div class="sec"><h2>Fills &middot; {len(fills)} since go-live</h2><div class="d">Every execution IBKR reports (de-duplicated by execution id), newest first: this is the live ledger of record. Commission and IBKR's realized P&amp;L arrive with each fill's commission report.</div></div>
      <div style="overflow-x:auto;max-height:520px"><table><thead><tr><th style="text-align:left">Time (ET)</th><th style="text-align:left">Contract</th><th>Side</th><th>Qty</th><th>Price</th><th>Commission</th><th>Realized</th><th>Exchange</th></tr></thead>
      <tbody>{frows or '<tr><td colspan="8" style="text-align:center" class="dim">No fills yet.</td></tr>'}</tbody></table></div>"""
    if len([p for p in pts if p.get("nlv")]) >= 2:
        xs = [p["ts"] for p in pts if p.get("nlv")]; ys = [p["nlv"] for p in pts if p.get("nlv")]
        lo, hi = min(ys), max(ys); rng = (hi - lo) or 1; W, H = 900, 180
        path = " ".join(f"{i / (len(ys) - 1) * W:.1f},{H - (y - lo) / rng * (H - 10) - 5:.1f}" for i, y in enumerate(ys))
        h += f"""<div class="sec"><h2>Net liquidation since go-live</h2><div class="d">Every sync's NLV ({_e(xs[0])} to {_e(xs[-1])}); deposits and withdrawals are not separated out yet.</div></div>
          <svg viewBox="0 0 {W} {H}" class="eq" role="img" aria-label="Live net liquidation"><polyline points="{path}" fill="none" stroke="#56d4c0" stroke-width="2"/></svg>
          <div class="dim" style="font-size:11px">low {_m(lo)} &middot; high {_m(hi)}</div>"""
    return h
