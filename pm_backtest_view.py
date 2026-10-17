"""pm_backtest_view.py - terminal page web_trading/pm_backtest.html (Brad 2026-10-17: "build the page with the equity curves").
Reads backtest/pm_backtest.json (pm_backtest.py) - the desk book replayed in a $1.25M IBKR Portfolio Margin account at 50 / 75 / 100% of
equity (one multiplier, compounding). Written by aqi_trading.py under the Risk tab; linked from the Risk page."""
import json
from html import escape as esc
from pathlib import Path
import plchart as PLC

BASE = Path(__file__).resolve().parent
NAV = 1_250_000
COL = {"desk": "#9aa7b8", "pm50": "#39c5cf", "pm75": "#d4a24e", "pm100": "#f0716a"}
LBL = {"desk": "Desk as booked", "pm50": "PM 50% of equity", "pm75": "PM 75% of equity", "pm100": "PM 100% of equity"}


def _svg(x, series, fmt):
    """static fallback: one polyline per series (the engine draws the interactive chart over it)."""
    VW, VH, PX, PR, PY, PH = 960, 300, 64, 940, 16, 250
    ys = [v for _, y, _ in series for v in y if v is not None]
    mn, mx = min(ys + [0]), max(ys + [0]); mx = mx if mx > mn else mn + 1
    n = len(x); sx = lambda i: PX + (PR - PX) * i / max(n - 1, 1); sy = lambda v: PY + (mx - v) / (mx - mn) * PH
    lab = (lambda v: f"${v/1e6:.2f}M" if abs(v) >= 1e6 else f"${v/1e3:.0f}k") if fmt == "money" else (lambda v: f"{v:.0f}%" if fmt == "pct" else f"{v:.1f}x")
    s = [f'<svg viewBox="0 0 {VW} {VH+24}" class="eq" xmlns="http://www.w3.org/2000/svg">']
    for k in range(5):
        gv = mn + (mx - mn) * k / 4
        s.append(f'<line x1="{PX}" y1="{sy(gv):.1f}" x2="{PR}" y2="{sy(gv):.1f}" stroke="#1c2430"/><text x="{PX-8}" y="{sy(gv)+4:.1f}" text-anchor="end" class="axl">{lab(gv)}</text>')
    for _, y, c in series:
        pts = " ".join(f"{sx(i):.1f},{sy(v):.1f}" for i, v in enumerate(y) if v is not None)
        s.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="2"/>')
    for i in (0, n // 2, n - 1):
        s.append(f'<text x="{sx(i):.1f}" y="{PY+PH+20}" text-anchor="middle" class="axl">{x[i][5:]}</text>')
    return "".join(s) + "</svg>"


def _chart(x, series, fmt, h=320, title=""):
    spec = {"x": x, "s": [{"y": y, "c": c, "w": 2.2 if nm != "desk" else 1.8, "name": LBL.get(nm, nm), **({"dash": "5 4"} if nm == "desk" else {})}
                          for nm, y, c in series], "fmt": fmt, "h": h}
    return PLC.plc(spec, _svg(x, [(n, y, c) for n, y, c in series], fmt), title)


def body():
    j = json.loads((BASE / "backtest" / "pm_backtest.json").read_text(encoding="utf-8"))
    cv = j["curves"]; x = [d for d, *_ in cv["desk"]]
    pnl = [("desk", [e - NAV for _, e in cv["desk"]], COL["desk"])] + [(k, [r[1] - NAV for r in cv[k]], COL[k]) for k in ("pm50", "pm75", "pm100")]
    util = [("desk", [round(o["util"] * 100, 1) for o in j["desk_days"]], COL["desk"])] + [(k, [r[2] for r in cv[k]], COL[k]) for k in ("pm50", "pm75", "pm100")]
    lev = [("desk", [o["lev"] and round(o["lev"], 2) for o in j["desk_days"]], COL["desk"])] + [(k, [r[3] for r in cv[k]], COL[k]) for k in ("pm50", "pm75", "pm100")]
    S = {s["name"]: s for s in j["summary"]}
    order = [("Desk as booked + IBKR financing", "desk"), ("PM 50% of equity", "pm50"), ("PM 75% of equity", "pm75"), ("PM 100% of equity", "pm100")]
    m = lambda v: ("+" if v > 0 else "−" if v < 0 else "") + f"${abs(v):,.0f}"
    cards = "".join(
        f'<div class="hstat" style="border-left:3px solid {COL[k]};padding-left:10px"><span class="s">{esc(nm.replace(" + IBKR financing", ""))}</span>'
        f'<span class="v {"up" if S[nm]["pnl"] >= 0 else "dn"}">{S[nm]["ret_pct"]:+.1f}%</span>'
        f'<span class="s">{m(S[nm]["pnl"])} · DD {S[nm]["max_dd_pct"]:.1f}% · size {S[nm]["k"]:.2f}x</span></div>' for nm, k in order)
    trs = "".join(
        f'<tr><td class="lng" style="color:{COL[k]}">{esc(nm)}</td><td>{s["k"]:.2f}x</td><td>${s["end_equity"]:,}</td><td class="{"up" if s["pnl"]>=0 else "dn"}">{m(s["pnl"])}</td>'
        f'<td class="{"up" if s["ret_pct"]>=0 else "dn"}">{s["ret_pct"]:+.1f}%</td><td class="dn">{m(s["max_dd"])} ({s["max_dd_pct"]:.1f}%)</td>'
        f'<td class="dn">{m(s["worst_day"][1])} <span class="dim">{s["worst_day"][0][5:]}</span></td><td class="up">{m(s["best_day"][1])} <span class="dim">{s["best_day"][0][5:]}</span></td>'
        f'<td>{s["peak_util_pct"]:.1f}% <span class="dim">{s["peak_util_day"][5:]}</span></td><td>{s["avg_util_pct"]:.1f}%</td><td>{s["days_util_over_90"]}</td>'
        f'<td>{s["lev_avg"]:.1f}x / {s["lev_max"]:.1f}x</td><td class="{"dn" if s["financing"]>0 else "up"}">{m(-s["financing"])}</td></tr>'
        for nm, k in order for s in [S[nm]])
    liq = "".join(f'<tr><td class="lng">{esc(r["sym"])}</td><td class="tag">{r["kind"]}</td><td>{r["desk_qty"]:,}</td><td><b>{r["scaled_qty"]:,}</b></td></tr>' for r in j["liquidity"][:12])
    return f"""
<div class="sec"><h2>Portfolio Margin backtest · the desk book at full IBKR PM size</h2>
<div class="d">Every desk trade from {j["window"][0]} (the ledger's first fill - no July trades exist) to {j["window"][1]}, replayed in a $1.25M cash account
under IBKR Portfolio Margin. One multiplier for the whole book, solved so the <b>worst day's</b> PM maintenance equals 50 / 75 / 100% of equity;
sizes compound with equity. {j["trades"]} trades · built {j["asof"]}.</div></div>
<div class="hero" style="display:flex;flex-wrap:wrap;gap:22px;margin:14px 0 6px">{cards}</div>

<div class="sec"><h2>Cumulative P&amp;L</h2><div class="d">Equity minus the $1.25M start, at each session's close. Dashed grey = the desk as booked (1x, no financing).</div></div>
{_chart(x, pnl, "money", 340, "PM backtest P&L")}

<div class="sec"><h2>Margin used · PM maintenance / equity</h2><div class="d">The constraint. Oct 1 binds every run: the desk book alone used 22.5% of equity that day
(ES/DAX $102k and Gilt/Bund $37k with no cross-exchange offset, GLD $39k + SLV $30k with no cross-name offset). At 100% that day leaves zero excess liquidity.</div></div>
{_chart(x, util, "num1", 260, "Margin used %")}

<div class="sec"><h2>Gross exposure · x equity</h2><div class="d">Delta-adjusted stock + option exposure plus outright futures face value (futures spreads excluded).
The Sep 24 spike is 24 two-year note futures (ZT): huge face value on little margin.</div></div>
{_chart(x, lev, "num1", 220, "Gross exposure x")}

<div class="sec"><h2>The four runs</h2></div>
<div style="overflow-x:auto"><table><thead><tr><th style="text-align:left">Run</th><th>Size vs desk (start)</th><th>End equity</th><th>P&amp;L</th><th>Return</th><th>Max drawdown</th>
<th>Worst day</th><th>Best day</th><th>Peak margin</th><th>Avg margin</th><th>Days &gt;90%</th><th>Gross avg / max</th><th>Interest</th></tr></thead><tbody>{trs}</tbody></table></div>
<div class="d" style="margin-top:6px;font-size:11.5px;color:var(--muted)">The desk row includes IBKR interest (net credit: the book holds short stock and defined-risk options, so cash was positive most days).
"Size vs desk" is the multiplier at the start; with compounding the 100% run is trading about 9x desk size by mid-October.</div>

<div class="sec"><h2>Read this before trusting the 100% row</h2></div>
<ul style="font-size:12.5px;color:var(--body);line-height:1.6;margin:0 0 0 18px;max-width:1000px">
<li><b>Hindsight.</b> The multiplier is solved knowing Oct 1 was the worst day. Live, a worse day at the 100% setting is a forced liquidation. The 50% run is the realistic one.</li>
<li><b>Closes only.</b> Margin is measured at each close; intraday swings and same-day trades (opened and closed in one session) never carry margin here.</li>
<li><b>No slippage or market impact</b> on the larger orders (largest below).</li>
<li><b>Futures margins are the desk's estimates</b> (margin_per / ladder margin), not IBKR quotes. Check on Oct 16: securities margin matches the live Risk tab exactly ($74.8k);
futures come out $53k vs IBKR's $41.7k, so the futures side is conservative. The PM model itself is unconfirmed until the PM account is live (today's IBKR account is Reg T).</li>
<li><b>Interest</b>: IBKR Pro tiers on debit cash (Fed funds +1.5% / +1.0% / +0.75%), credit at Fed funds −0.5%, 0.25% borrow on short stock; {esc(j["effr_src"])}. Hard-to-borrow fees not modelled.</li>
<li>The Nikkei call spread is left out of the stress on 3 days (no index price available).</li>
</ul>

<div class="sec"><h2>Largest scaled orders · 100% run, at entry</h2><div class="d">Liquidity check: what the desk traded vs what this size would have needed.</div></div>
<div style="overflow-x:auto;max-width:820px"><table><thead><tr><th style="text-align:left">Trade</th><th style="text-align:left">Kind</th><th>Desk qty</th><th>Scaled qty</th></tr></thead><tbody>{liq}</tbody></table></div>
<div class="d" style="margin:14px 0;font-size:11.5px;color:var(--faint)">Source: pm_backtest.py -> backtest/pm_backtest.json · rules: pm_margin.py (IBKR TIMS stresses, concentration test) · model ledger, not broker fills.</div>
"""
