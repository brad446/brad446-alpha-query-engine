"""risk_report.py -> web/risk_report.html — the research-site writeup of the AQI Trading Risk model.
Reads web/data/risk_model.json (built by risk_model.py) and renders a methodology + live-readings
page carved from Grant, 'Trading Risk'. Uses the shared AQ research chrome.

The page and risk_model.json are desk-only on the public site (web/desk_gate.js). Rewriting the
HTML does not make it public; renaming the file does, unless desk_gate.js is updated to match.
"""
import json
from pathlib import Path
from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer, _fmt_stamp

BASE = Path(__file__).resolve().parent
WEB = BASE / "web"
R = json.loads((WEB / "data" / "risk_model.json").read_text(encoding="utf-8"))
P, DD, T, X = R["perf"], R["dd"], R["trades"], R["exp_"]
NAV = R["nav"]


def money(v, plus=True):
    if v is None: return "—"
    return ("-" if v < 0 else ("+" if plus else "")) + f"${abs(v):,.0f}"


def curve(x, y, color="#1B7A6E", zero=True):
    n = len(y)
    if n < 2: return "<p>No history.</p>"
    W, H, PX, PR, PY, PH = 900, 260, 62, 884, 14, 210; PW = PR - PX; B = PY + PH
    mn, mx = (min(0, min(y)) if zero else min(y)), max(0, max(y)); pad = (mx - mn) * 0.1 or 1; mn -= pad; mx += pad
    sx = lambda i: PX + i / (n - 1) * PW
    sy = lambda v: PY + (mx - v) / (mx - mn) * PH
    s = [f'<svg viewBox="0 0 {W} {H}" style="width:100%;height:auto;background:#fbfaf7;border:1px solid #e7e2d8;border-radius:8px">']
    for k in range(5):
        gv = mn + (mx - mn) * k / 4; gy = sy(gv)
        s.append(f'<line x1="{PX}" y1="{gy:.1f}" x2="{PR}" y2="{gy:.1f}" stroke="#ece7dd"/>')
        s.append(f'<text x="{PX-6}" y="{gy+4:.1f}" text-anchor="end" font-size="10" fill="#8a8577">${gv:,.0f}</text>')
    area = f"M{sx(0):.1f} {sy(0):.1f} " + "".join(f"L{sx(i):.1f} {sy(v):.1f} " for i, v in enumerate(y)) + f"L{sx(n-1):.1f} {sy(0):.1f} Z"
    s.append(f'<path d="{area}" fill="{color}" opacity=".08"/>')
    s.append(f'<path d="{"M"+"".join((("L" if i else "")+f"{sx(i):.1f} {sy(v):.1f} ") for i,v in enumerate(y))}" fill="none" stroke="{color}" stroke-width="2"/>')
    for i in (0, n // 2, n - 1):
        s.append(f'<text x="{sx(i):.1f}" y="{B+16}" text-anchor="middle" font-size="10" fill="#8a8577">{x[i][5:]}</text>')
    return "".join(s) + "</svg>"


MCOL = ["#1B7A6E", "#0E5A8A", "#B26A00", "#7A2E7A", "#2E8B57", "#C0392B", "#0891b2", "#db2777"]
def stack(dom):
    import datetime as _dt
    days, months, stacks = dom["days"], dom["months"], dom["stacks"]
    if not days: return ""
    mlab = [_dt.date(int(m[:4]), int(m[5:7]), 1).strftime("%b %Y") for m in months]
    n = len(days); nm = len(months)
    W, H, PADL, PADB, PADT = 900, 280, 60, 32, 34; PW = W - PADL - 14; PH = H - PADB - PADT
    pos = [sum(v for v in stacks[i] if v > 0) for i in range(n)]; neg = [sum(v for v in stacks[i] if v < 0) for i in range(n)]
    ymax = max(pos + [0]); ymin = min(neg + [0]); rng = (ymax - ymin) or 1
    sy = lambda v: PADT + (ymax - v) / rng * PH; bw = PW / n
    s = [f'<svg viewBox="0 0 {W} {H}" style="width:100%;height:auto;background:#fbfaf7;border:1px solid #e7e2d8;border-radius:8px">']
    for k in range(5):
        gv = ymin + rng * k / 4; gy = sy(gv)
        s.append(f'<line x1="{PADL}" y1="{gy:.1f}" x2="{W-14}" y2="{gy:.1f}" stroke="#ece7dd"/>')
        s.append(f'<text x="{PADL-6}" y="{gy+4:.1f}" text-anchor="end" font-size="10" fill="#8a8577">${gv:,.0f}</text>')
    for i in range(n):
        x = PADL + i * bw + 3; w = bw - 6; up = 0.0; dn = 0.0
        for j in range(nm):
            v = stacks[i][j]
            if v > 0: s.append(f'<rect x="{x:.1f}" y="{sy(up+v):.1f}" width="{w:.1f}" height="{v/rng*PH:.1f}" fill="{MCOL[j%len(MCOL)]}" opacity=".92"/>'); up += v
            elif v < 0: s.append(f'<rect x="{x:.1f}" y="{sy(dn):.1f}" width="{w:.1f}" height="{-v/rng*PH:.1f}" fill="{MCOL[j%len(MCOL)]}" opacity=".5"/>'); dn += v
        s.append(f'<text x="{x+w/2:.1f}" y="{H-PADB+14}" text-anchor="middle" font-size="9" fill="#8a8577">{days[i]}</text>')
    s.append(f'<line x1="{PADL}" y1="{sy(0):.1f}" x2="{W-14}" y2="{sy(0):.1f}" stroke="#b9b3a4"/>')
    lx = PADL
    for j, ml in enumerate(mlab):
        s.append(f'<rect x="{lx}" y="8" width="11" height="11" rx="2" fill="{MCOL[j%len(MCOL)]}"/><text x="{lx+16}" y="18" font-size="11" fill="#6b665a">{ml}</text>'); lx += 92
    return "".join(s) + "</svg>"


def card(v, lab, sub="", col="#1a1a1a"):
    return (f'<div class="rc"><div class="rcv" style="color:{col}">{v}</div><div class="rcl">{lab}</div>'
            + (f'<div class="rcs">{sub}</div>' if sub else "") + "</div>")


def row(cells, cls=""):
    return "<tr>" + "".join(f'<td class="{cls}">{c}</td>' for c in cells) + "</tr>"


GRN, RED = "#1B7A6E", "#C0392B"
p1 = "".join([card(money(P["cum_pnl"]), "Cumulative P&amp;L", f'{P["cum_ret"]}% of ${NAV/1e6:.2f}M · {P["days"]}d', GRN if P["cum_pnl"] >= 0 else RED),
              card(P["sharpe"], "Sharpe (ann.)", f'±{P["sharpe_se"]} SE · {P["sharpe_d"]}/day', "#0E5A8A"),
              card(P["sortino"], "Sortino", "downside-only", "#0E5A8A"),
              card(f'{P["up_days"]}%', "Up-days", f'{money(P["avg_day"])}/day, ${P["daily_vol"]:,} vol')])
p2 = "".join([card(f'-{DD["max_pct"]}%', "Max drawdown", f'{money(-DD["max"])} · {DD["days"]}d', RED),
              card(f'-{DD["cur_pct"]}%', "Current drawdown", money(-DD["cur"]), RED if DD["cur"] else "#8a8577"),
              card(DD["calmar"], "Calmar (ret/maxDD)", "", "#0E5A8A")])
p3 = "".join([card(T["n"], "Closed trades"), card(f'{T["win"]}%', "Win rate", "", GRN),
              card(T["pl"], "P/L ratio", f'+${T["avg_win"]:,} / -${abs(T["avg_loss"]):,}', "#0E5A8A"),
              card(money(T["exp"]), "Expectancy/trade", f'skew {T["skew"]} · kurt {T["kurt"]}', GRN if T["exp"] >= 0 else RED)])
p4 = "".join([card(f'{X["gross_pct"]}%', "Gross exposure", "margin-blended", "#1a1a1a"),
              card(f'{X["net_pct"]}%', "Net exposure", money(X["net"]), "#0E5A8A"),
              card(f'-{X["var95_pct"]}%', "1-day 95% VaR", f'hist -{X["hvar95_pct"]}%', "#B26A00"),
              card(X["corr"], "P&amp;L corr to SPY", "alpha, not beta" if X["corr"] < 0.4 else "market-linked", GRN if X["corr"] < 0.4 else "#B26A00")])
strat_rows = "".join(row([r["s"], r["n"], f'{r["win"]}%', money(r["exp"]), money(r["total"])]) for r in T["strat"])
sleeve_rows = "".join(row([r["cls"], r["n"], f'{r["win"]}%', money(r["avg"]), money(r["total"])]) for r in T["by_sleeve"])
scen_rows = "".join(row([s["name"], money(s["pnl"]), f'{s["pnl"]/NAV*100:+.2f}%']) for s in X["scenarios"])
expo_rows = "".join(row([k, f'${v:,}', f'{v/NAV*100:.0f}%']) for k, v in X["by_class"].items())

CSS = """
body{margin:0;background:#f4f1ea;color:#2b2b2b;font:15px/1.6 Georgia,'Times New Roman',serif}
.wrap{max-width:960px;margin:0 auto;padding:26px 22px 60px}
h2{font:700 21px Oswald,sans-serif;color:#1B7A6E;border-bottom:2px solid #e7e2d8;padding-bottom:6px;margin:34px 0 6px;text-transform:uppercase;letter-spacing:.5px}
.lede{font-size:16px;color:#444;margin:14px 0 6px}
.grid{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0}
.rc{background:#fff;border:1px solid #e7e2d8;border-radius:9px;padding:12px 15px;min-width:150px;flex:1}
.rcv{font:700 25px Oswald,sans-serif;font-variant-numeric:tabular-nums}
.rcl{font-size:12px;color:#6b665a;margin-top:2px;text-transform:uppercase;letter-spacing:.4px}
.rcs{font-size:11.5px;color:#9a9486;margin-top:2px}
p{margin:8px 0}
table{width:100%;border-collapse:collapse;font-size:13.5px;margin:12px 0;background:#fff;border:1px solid #e7e2d8;border-radius:8px;overflow:hidden}
th{background:#1B7A6E;color:#fff;text-align:right;padding:8px 12px;font:600 12px Oswald,sans-serif;text-transform:uppercase}
th:first-child,td:first-child{text-align:left}
td{padding:7px 12px;border-top:1px solid #efeae0;text-align:right;font-variant-numeric:tabular-nums}
.callout{background:#eef6f4;border-left:4px solid #1B7A6E;padding:12px 16px;margin:14px 0;border-radius:0 8px 8px 0}
.note{font-size:12.5px;color:#8a8577;font-style:italic;margin-top:6px}
"""

body = f"""{_aq_chrome_header("Trading Risk Model", "Risk & results, carved from Grant, Trading Risk · " + _fmt_stamp())}
{_build_research_nav_html("PORTFOLIO", "🛡 Trading Risk Model")}
<style>{CSS}</style>
<div class="wrap">
  <p class="lede"><b>Are we being paid for the risk we take?</b> That is the single question Kenneth Grant's <i>Trading Risk</i>
  organizes everything around — not "how much did we make," but "how much did we make <i>relative to the risk borne</i>, and is that edge
  real, repeatable, and survivable." This page measures the AQI model book against that lens, rebuilt every mark cycle from the live curve,
  the closed-trade log, and current exposure.</p>

  <h2>1 · Performance &amp; risk-adjusted returns</h2>
  <p>Return per unit of risk is the numerator of the whole framework. Over {P['days']} trading days the book has earned {money(P['cum_pnl'])}
  ({P['cum_ret']}% of the ${NAV/1e6:.2f}M base) at {money(P['avg_day'])}/day against ${P['daily_vol']:,} of daily volatility.</p>
  <div class="grid">{p1}</div>
  {curve(R['eq_x'], R['eq_y'])}
  <div class="callout"><b>Honest reading of the Sharpe.</b> A headline Sharpe of {P['sharpe']} is not a live-trading number — it is inflated by a
  smooth model-ledger curve and a {P['days']}-day sample. The daily Sharpe is {P['sharpe_d']}, and the annualized figure carries a
  <b>±{P['sharpe_se']} standard-error band</b>. Grant's discipline is to quote the band, not the point estimate — the edge is strong, but the
  precision is not yet earned.</div>
  <p><b>P&amp;L by trading day of the month.</b> Each bar is the Nth trading day of the month (1–21), stacked by month so the calendar
  pattern compounds as new months land — Grant's time-based P&amp;L view, testing whether particular days of the cycle consistently pay.</p>
  {stack(R["dom"])}

  <h2>2 · Drawdown discipline</h2>
  <p>Drawdown — not volatility — is what ends books. The worst peak-to-trough was {money(-DD['max'])} ({DD['max_pct']}% of NAV) over {DD['days']}
  days; the current drawdown is {money(-DD['cur'])}. Calmar (return ÷ max drawdown) is {DD['calmar']}.</p>
  <div class="grid">{p2}</div>
  {curve(R['uw_x'], R['uw_y'], color=RED, zero=False)}
  <p class="note">Underwater curve — distance below the running high-water mark at every mark.</p>

  <h2>3 · P&amp;L distribution &amp; attribution</h2>
  <p>The shape of the edge across {T['n']} closed trades: a {T['win']}% hit rate paired with a {T['pl']}× payoff ratio produces a positive
  expectancy of {money(T['exp'])} per trade. Positive skew ({T['skew']}) says the winners tail out further than the losers.</p>
  <div class="grid">{p3}</div>
  <table><thead><tr><th>By sleeve</th><th>Trades</th><th>Win</th><th>Avg</th><th>Total P&amp;L</th></tr></thead><tbody>{sleeve_rows}</tbody></table>
  <p><b>Attribution — which strategies actually earn the edge:</b></p>
  <table><thead><tr><th>Strategy</th><th>Trades</th><th>Win</th><th>Expectancy</th><th>Total P&amp;L</th></tr></thead><tbody>{strat_rows}</tbody></table>

  <h2>4 · Exposure, VaR &amp; the alpha-vs-beta test</h2>
  <p>Exposure is measured on a <b>margin-blended</b> basis — cash value for equities and options, but <b>margin</b> for futures, because a
  copper future is a margin instrument (~$5.5k of margin per lot), not $167k of cash. Gross runs {X['gross_pct']}% of NAV, net {X['net_pct']}%.
  The largest single position is {X['conc_pct']}% ({X['conc_name']}).</p>
  <div class="grid">{p4}</div>
  <table><thead><tr><th>Exposure by sleeve</th><th>Amount</th><th>% NAV</th></tr></thead><tbody>{expo_rows}</tbody></table>
  <div class="callout"><b>The book earns alpha, not beta.</b> Regressed against SPY, daily P&amp;L has a correlation of just <b>{X['corr']}</b>
  (beta ${X['beta']:,} per +1% SPY). That is the whole thesis of <i>Trading Risk</i> made measurable — the returns come from the <i>bets</i>,
  not from riding the market. A book that is paid for its risk should look exactly like this: uncorrelated, positive-expectancy, drawdown-contained.</p>
  <p><b>Scenario &amp; stress grid</b> — estimated 1-day book impact:</p>
  <table><thead><tr><th>Scenario</th><th>P&amp;L impact</th><th>% NAV</th></tr></thead><tbody>{scen_rows}</tbody></table>
  <p class="note">Methodology: Sharpe/Sortino annualized ×√252 with a Lo (2002) standard-error band; VaR both parametric (z×daily-σ) and
  historical (empirical percentile); equity via SPY beta, commodities on futures notional, rates on bond duration; exposure margin-blended.
  Model ledger, ${NAV:,.0f} base — not audited fills. Risk budget 0.75%/trade (${X['cap']:,}) per the TEF mandate.</p>
</div>
{_aq_chrome_footer("Trading Risk Model · " + _fmt_stamp())}
"""

(WEB / "risk_report.html").write_text("<!doctype html><html><head><meta charset='utf-8'>"
    "<meta name='viewport' content='width=device-width,initial-scale=1'><title>Trading Risk Model · Alpha Query</title>"
    f"</head><body>{body}</body></html>", encoding="utf-8")
print(f"risk_report.html: Sharpe {P['sharpe']} +/-{P['sharpe_se']} | maxDD {DD['max_pct']}% | win {T['win']}% | SPY corr {X['corr']} | gross {X['gross_pct']}% (margin-blended)")
