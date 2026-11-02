"""risk_brief_view.py - terminal tab web_trading/risk_brief.html, the RISK BRIEFING (Brad 2026-10-17). Policy + thesis for running the
Traveler's Exhaustion Fund book in an IBKR Portfolio Margin account, built in Kenneth Grant's Trading Risk framework (our adaptation, not
his words), on the desk's own evidence: web/data/risk_brief.json (risk_brief.py) + backtest/pm_backtest.json (pm_backtest.py).
Replaces the stand-alone pm_backtest.html page (that URL redirects here)."""
import json
from html import escape as esc
from pathlib import Path
import pm_backtest_view as PBV

BASE = Path(__file__).resolve().parent
import vehicle as _veh
NAV = _veh.nav(1_250_000)   # LIVE net liquidation (2026-10-22); the sizing evidence is the demo track record
LEV = 1.89            # the 50%-of-equity PM multiplier from pm_backtest (the recommended operating ceiling)


def _m(v): return ("+" if v > 0 else "−" if v < 0 else "") + f"${abs(v):,.0f}"


def _tile(lbl, val, sub, tone=""):
    return f'<div class="hstat" style="min-width:150px"><span class="s">{lbl}</span><span class="v {tone}">{val}</span><span class="s">{sub}</span></div>'


def body():
    j = json.loads((BASE / "web/data/risk_brief.json").read_text(encoding="utf-8"))
    bt = json.loads((BASE / "backtest" / "pm_backtest.json").read_text(encoding="utf-8"))
    S = {s["name"]: s for s in bt["summary"]}
    st, do, ho, co, ca, km = j["sizes"]["stock"], j["sizes"]["debit_option"], j["holding"], j["concentration"], j["capital"], j["kelly_map"]

    tiles = "".join([
        _tile("PM margin used", f'{ca["avg_util"]}%', f'average · peak {ca["peak_util"]}% (Oct 1)'),
        _tile("Return on margin", f'{ca["ret_on_margin"]}%', f'{_m(ca["pnl"])} on ${ca["avg_maint"]:,} avg margin', "up"),
        _tile("Sizing skill", "FLAG", f'stocks: as sized {_m(st["actual"])} vs equal size {_m(st["equal"])}', "dn"),
        _tile("Top 10 trades", f'{co["top10_share"]}%', f'of realized P&L ({_m(co["top10"])} of {_m(co["total"])})', "xwarn"),
        _tile("Losers vs winners held", f'{ho["loss_med"]:g}d / {ho["win_med"]:g}d', "median days · cutting losers faster ✓", "up"),
        _tile("PM 50% · 1.9x", f'{S["PM 50% of equity"]["ret_pct"]:+.0f}%', f'vs desk {S["Desk as booked + IBKR financing"]["ret_pct"]:+.1f}% · DD {S["PM 50% of equity"]["max_dd_pct"]:.1f}%', "up"),
    ])

    def size_rows(t, unit):
        return "".join(f'<tr><td class="lng">{r["band"]}</td><td>{r["n"]}</td>' + (
            f'<td>{r["win"]}%</td><td class="{"up" if r["ret"]>=0 else "dn"}">{r["ret"]:+.2f}%</td><td class="{"up" if r["med_ret"]>=0 else "dn"}">{r["med_ret"]:+.2f}%</td>'
            f'<td class="{"up" if r["pnl"]>=0 else "dn"}">{_m(r["pnl"])}</td><td class="dim">{_m(r["pnl_equal"])}</td></tr>' if r["n"] else '<td colspan="5" class="dim">none</td></tr>')
            for r in t["rows"])
    km_rows = "".join(f'<tr><td class="lng">{r["band"]}</td><td>{r["n"]}</td><td>{r["claimed"]}%</td><td>{r["scored"]}</td>'
                      f'<td>{"—" if r["hit5"] is None else str(r["hit5"]) + "%"}</td><td class="{"up" if (r["ret5"] or 0)>=0 else "dn"}">{"—" if r["ret5"] is None else format(r["ret5"], "+.2f") + "%"}</td></tr>'
                      for r in km["rows"])

    # PM backtest charts (folded in from the old pm_backtest page) + the brake runs
    cv = bt["curves"]; x = [d for d, *_ in cv["desk"]]
    COL = dict(PBV.COL, pm75_lad="#8fd18a", pm100_lad="#c78bf0")
    PBV.LBL.update({"pm75_lad": "PM 75% + brake", "pm100_lad": "PM 100% + brake"})
    keys = ["pm50", "pm75", "pm100", "pm75_lad", "pm100_lad"]
    pnl = [("desk", [e - NAV for _, e in cv["desk"]], COL["desk"])] + [(k, [r[1] - NAV for r in cv[k]], COL[k]) for k in keys if k in cv]
    util = [("desk", [round(o["util"] * 100, 1) for o in bt["desk_days"]], COL["desk"])] + [(k, [r[2] for r in cv[k]], COL[k]) for k in keys if k in cv]
    order = ["Desk as booked + IBKR financing", "PM 50% of equity", "PM 75% of equity", "PM 75% + drawdown brake", "PM 100% of equity", "PM 100% + drawdown brake"]
    bt_rows = "".join(
        f'<tr><td class="lng">{esc(nm)}</td><td>{s["k"]:.2f}x</td><td class="{"up" if s["ret_pct"]>=0 else "dn"}">{s["ret_pct"]:+.1f}%</td><td>{_m(s["pnl"])}</td>'
        f'<td class="dn">{s["max_dd_pct"]:.1f}%</td><td class="dn">{_m(s["worst_day"][1])}</td><td>{s["peak_util_pct"]:.0f}%</td><td>{s["avg_util_pct"]:.0f}%</td>'
        f'<td>{s["lev_avg"]:.1f}x</td><td class="{"dn" if s["financing"]>0 else "up"}">{_m(-s["financing"])}</td></tr>'
        for nm in order if nm in S for s in [S[nm]])
    fm = bt.get("fut_margin") or {}; fs = bt.get("fut_sens") or []
    def _fs(sc, tg): return next((r for r in fs if r["scale"] == sc and r["target"] == tg), None)
    base50, base100 = S["PM 50% of equity"], S["PM 100% of equity"]
    sens_rows = "".join(f'<tr><td class="lng">{lbl}</td><td>{(r50 or {}).get("k", "—")}x</td><td>{(r50 or {}).get("ret_pct", "—")}%</td><td>{(r100 or {}).get("k", "—")}x</td><td>{(r100 or {}).get("ret_pct", "—")}%</td><td class="dim">{(r50 or {}).get("peak_day", "")}</td></tr>'
                        for lbl, r50, r100 in [("As modelled", {"k": base50["k"], "ret_pct": base50["ret_pct"], "peak_day": base50["peak_util_day"]}, {"k": base100["k"], "ret_pct": base100["ret_pct"]}),
                                               ("Half", _fs(0.5, 0.5), _fs(0.5, 1.0)), ("Zero", _fs(0.0, 0.5), _fs(0.0, 1.0))])
    src_line = (f'{fm.get("n_ibkr", 0)} futures positions on IBKR overnight what-if ({fm.get("ibkr_asof")}, {fm.get("ibkr_session")}), {fm.get("n_est", 0)} on desk estimates'
                if fm.get("n_ibkr") else f'all {fm.get("n_est", "")} futures positions on DESK ESTIMATES - IBKR overnight what-if (fut_margin_probe.py) runs with the next nightly build')
    fut_note = (f'<div class="d" style="margin:12px 0 4px"><b>Futures margin</b> · overnight maintenance, spread credits counted where IBKR gives them (same-exchange calendars and '
                f'inter-commodity spreads; none across exchanges: ES/DAX, Gilt/Bund, ES/ZB). Source now: {src_line}. How much the answer leans on it:</div>'
                f'<div style="overflow-x:auto;max-width:760px"><table><thead><tr><th style="text-align:left">Futures margin</th><th>Size at 50%</th><th>Return</th><th>Size at 100%</th><th>Return</th><th>Binding day (50%)</th></tr></thead><tbody>{sens_rows}</tbody></table></div>')
    b50, b100, b100l = S["PM 50% of equity"], S["PM 100% of equity"], S.get("PM 100% + drawdown brake", S["PM 100% of equity"])

    ex = [(0.8, "skip", "—", "Kelly under 1%: no trade (the edge is inside the estimate's noise)"),
          (2.4, "2% probe", f"{2*LEV:.1f}%", "floor applies"),
          (4.6, "4% standard", f"{4*LEV:.1f}%", ""),
          (9.0, "7% cap", f"{min(7*LEV, 10):.1f}%", "single stock capped at the 10% concentration limit")]
    ex_rows = "".join(f'<tr><td>{a:.1f}%</td><td class="lng">{b}</td><td><b>{c}</b></td><td class="fl">{d}</td></tr>' for a, b, c, d in ex)

    return f"""
<div class="sec"><h2>Risk Briefing · the Traveler Fund on Portfolio Margin</h2>
<div class="d">Policy and thesis for sizing and levering the desk book in a $1.25M IBKR Portfolio Margin account, built in Kenneth Grant's <i>Trading Risk</i>
framework (our adaptation of his ideas, not his words) and tested on our own ledger: {st["n"] + do["n"]} sized entries, {co["n"]} closed decisions,
{km["n"]:,} logged ideas, and the PM replay {bt["window"][0]} → {bt["window"][1]}. <b>Adopted October 17, 2026:</b> the TEF limit changes and the house band (skip / 2 / 4 / 6%, cap 7%) are live; the leverage dial, margin ceiling and drawdown brake activate when the Portfolio Margin account is live and verified.</div></div>
<div class="hero" style="display:flex;flex-wrap:wrap;gap:22px;margin:14px 0 6px">{tiles}</div>

<div class="sec"><h2>1 · The thesis</h2></div>
<div style="max-width:980px;font-size:13.5px;line-height:1.65;color:var(--body)">
<p><b>The Traveler's Exhaustion Fund takes behavioural risk with a known distribution.</b> We do not forecast destinations; we harvest the moment a crowd
over-extends, with the exit set before the entry. That edge has three properties that make leverage rational rather than reckless:</p>
<ol style="margin:0 0 10px 18px">
<li><b>Many short, independent, tested bets.</b> Every trade passes the truth test, lives 1–40 sessions and carries a ladder and a hard stop. The loss per bet is bounded and known before we take it.</li>
<li><b>Portfolio Margin charges for the stress loss, not the notional.</b> Our book is hedged and defined-risk: it posted <b>{ca["avg_util"]}% of equity on average and {ca["peak_util"]}% at the
peak</b>. In a cash account that capacity sits idle; 91% of our buying power earned nothing.</li>
<li><b>Our P&amp;L comes from a few large winners.</b> The top 10 trades made <b>{co["top10_share"]}%</b> of everything realized; the other {co["n"]-10} netted {_m(co["ex_top10"])}.
Growth therefore comes from <b>breadth</b> (more shots at the rare big winner) and <b>survival</b> (being there when it comes), not from concentration.</li>
</ol>
<p><b>So: Kelly decides <i>whether</i> and roughly <i>how much</i>; a compressed band decides the actual size; Portfolio Margin decides <i>how far</i> we lever;
and a drawdown brake decides <i>when we pull back</i>.</b> Leverage multiplies breadth; the margin ceiling and the brake protect survival. On the replay, running the
same trades at 1.9x (margin capped at 50% of equity) turns <b>{S["Desk as booked + IBKR financing"]["ret_pct"]:+.1f}%</b> into <b>{b50["ret_pct"]:+.0f}%</b> with a
{b50["max_dd_pct"]:.1f}% max drawdown, and never uses more than half the account's margin.</p></div>

<div class="sec"><h2>2 · The sizing ladder · Kelly → band → leverage</h2>
<div class="d">Sizes are % of equity at 1x ("unlevered"); the PM dial then multiplies them (1.9x at the 50% ceiling).</div></div>
<div style="overflow-x:auto;max-width:980px"><table><thead><tr><th style="text-align:left">Step</th><th style="text-align:left">Rule</th></tr></thead><tbody>
<tr><td class="lng">0 · Gate</td><td class="fl">Passes the truth test (edge ≥ +5 pts, p &lt; 0.10) <b>and</b> house Kelly/Brier Blend &gt; 0. Fail = no trade (rule of Oct 15).</td></tr>
<tr><td class="lng">1 · Minimum edge</td><td class="fl">Blend under <b>1%</b> → <b>skip</b>. Rounding a sub-1% Kelly up to a floor bets 2–4x the measured edge.</td></tr>
<tr><td class="lng">2 · Band</td><td class="fl">Compress Kelly into three sizes: Blend 1–3% → <b>2% probe</b> · 3–5% → <b>4% standard</b> · ≥5% → <b>6%</b>, hard cap <b>7%</b>.</td></tr>
<tr><td class="lng">3 · Leverage</td><td class="fl">× the PM dial (1.9 at the 50% margin ceiling). Single stock levered size ≤ 10% of equity (TEF concentration); pairs, spreads and futures are capped by <b>margin</b>, not notional.</td></tr>
<tr><td class="lng">4 · Brake</td><td class="fl">New risk × 0.75 at −3% from the equity peak, × 0.5 at −5%, × 0.25 at −8%; full size only after a new high. TEF: −3% day = halt, −6% month = review.</td></tr>
<tr><td class="lng">5 · Exits</td><td class="fl">Unchanged: 20/30/30/20 ladder, hard stop at the trade's own level, time rung; pair legs exit together (Oct 16).</td></tr>
</tbody></table></div>
<div style="overflow-x:auto;max-width:980px;margin-top:10px"><table><thead><tr><th>Kelly Blend</th><th style="text-align:left">Size (1x)</th><th>Levered (×{LEV})</th><th style="text-align:left">Note</th></tr></thead><tbody>{ex_rows}</tbody></table></div>

<div class="sec"><h2>3 · Why the floor is 2%, not 3% · and why the band is narrow</h2>
<div class="d">Grant's first question about sizing: <i>does the trader's size carry information?</i> Ours does not, yet.</div></div>
<div style="display:flex;flex-wrap:wrap;gap:22px">
<div style="overflow-x:auto;flex:1;min-width:440px"><div class="d" style="margin-bottom:4px"><b>Stocks</b> · opening capital as % of NAV ({st["n"]} trades)</div>
<table><thead><tr><th style="text-align:left">Size</th><th>n</th><th>Win</th><th>Mean ret</th><th>Median</th><th>P&amp;L</th><th>At equal size</th></tr></thead><tbody>{size_rows(st, "%")}</tbody></table></div>
<div style="overflow-x:auto;flex:1;min-width:440px"><div class="d" style="margin-bottom:4px"><b>Debit options</b> · premium as % of NAV ({do["n"]} trades)</div>
<table><thead><tr><th style="text-align:left">Size</th><th>n</th><th>Win</th><th>Mean ret</th><th>Median</th><th>P&amp;L</th><th>At equal size</th></tr></thead><tbody>{size_rows(do, "%")}</tbody></table></div></div>
<div style="overflow-x:auto;max-width:720px;margin-top:12px"><div class="d" style="margin-bottom:4px"><b>Logged ideas</b> · house quarter-Kelly from each idea's claimed stats, and what scored ideas did over 5 days</div>
<table><thead><tr><th style="text-align:left">Kelly</th><th>Ideas</th><th>Claimed win</th><th>Scored</th><th>5d hit</th><th>5d return</th></tr></thead><tbody>{km_rows}</tbody></table></div>
<ul style="font-size:12.5px;color:var(--body);line-height:1.6;margin:10px 0 0 18px;max-width:1000px">
<li><b>Bigger stock bets did not earn more.</b> The 40 trades sized above 7% (average {st["rows"][3]["avg_pct"]}%!) returned {st["rows"][3]["ret"]:+.2f}% on capital; the whole sleeve made
{_m(st["actual"])} as sized vs {_m(st["equal"])} at one equal size. Options show no size skill either way ({_m(do["actual"])} vs {_m(do["equal"])}).</li>
<li><b>The highest claimed edges are the least reliable</b> (the winner's curse the Protocols tab already shows): logged ideas with a 7%+ Kelly claimed {km["rows"][5]["claimed"]}% wins
and returned {km["rows"][5]["ret5"]:+.2f}% over 5 days; the 1–5% band did best. Early: {sum(r["scored"] for r in km["rows"])} scored outcomes from one week ({km["window"][0]} → {km["window"][1]}).</li>
<li><b>So:</b> keep the floor <b>meaningful</b> (2% × 1.9 leverage = 3.8% of equity, enough to matter) but stop rounding weak ideas up to 3%; cap at 7% and
<b>compress the middle</b>, because size differences have not paid. Widen the band only after logged Kelly-at-entry shows size predicts return.</li></ul>

<div class="sec" id="backtest"><h2>4 · The leverage dial · Portfolio Margin replay</h2>
<div class="d">Every desk trade replayed in a $1.25M PM account, one multiplier solved so the worst day's margin = 50 / 75 / 100% of equity, sizes compounding;
"+ brake" = the same multiplier with the step-4 drawdown brake on new risk. IBKR interest included.</div></div>
{PBV._chart(x, pnl, "money", 340, "PM replay P&L")}
<div class="d" style="margin:14px 0 4px"><b>Margin used</b> · PM maintenance / equity. On the current futures numbers Oct 1 binds every run (the ES/DAX pair $102k and Gilt/Bund $37k with no cross-exchange offset, plus GLD $39k and SLV $30k: pair legs in different names get no PM offset); with futures margin halved the binding day moves to Sep 28 (securities).</div>
{PBV._chart(x, util, "num1", 240, "Margin used %")}
{fut_note}
<div style="overflow-x:auto;margin-top:10px"><table><thead><tr><th style="text-align:left">Run</th><th>Size (start)</th><th>Return</th><th>P&amp;L</th><th>Max DD</th><th>Worst day</th>
<th>Peak margin</th><th>Avg margin</th><th>Gross avg</th><th>Interest</th></tr></thead><tbody>{bt_rows}</tbody></table></div>
<ul style="font-size:12.5px;color:var(--body);line-height:1.6;margin:10px 0 0 18px;max-width:1000px">
<li><b>Operating ceiling: 50% of equity in margin.</b> Amber at 50% (no new trades except hedges), red at 65% (cut the largest margin users to 50%). The 100% run is shown to
size the cliff, not to run: it had zero cushion on Oct 1.</li>
<li><b>The brake earns its keep where leverage is high:</b> at 100% it cuts peak margin from {b100["peak_util_pct"]:.0f}% to {b100l["peak_util_pct"]:.0f}% and the drawdown from {b100["max_dd_pct"]:.1f}%
to {b100l["max_dd_pct"]:.1f}%, for {b100["ret_pct"]-b100l["ret_pct"]:.0f} points of return. Cut fast, rebuild slowly.</li>
<li><b>Hindsight:</b> the multiplier is solved knowing the worst day. Live, set it from the trailing peak margin with room to spare and re-solve monthly.</li></ul>

<div class="sec"><h2>5 · Grant's other questions, on our ledger</h2></div>
<div style="overflow-x:auto;max-width:1000px"><table><thead><tr><th style="text-align:left">Question</th><th style="text-align:left">Our answer</th><th style="text-align:left">So what</th></tr></thead><tbody>
<tr><td class="lng">Are we paid for the capital we use?</td><td class="fl">{_m(ca["pnl"])} on ${ca["avg_maint"]:,} average PM margin = <b>{ca["ret_on_margin"]}%</b> return on margin in {ca["days"]} sessions; {100-ca["avg_util"]:.0f}% of capacity idle.</td><td class="fl">The case for leverage: the scarce input is ideas, not capital.</td></tr>
<tr><td class="lng">Where does the money come from?</td><td class="fl">Top 10 trades = <b>{co["top10_share"]}%</b> of realized ({", ".join(f"{a} {_m(b)}" for a, b in co["best"][:3])}); the worst 10% lost {_m(co["bottom10pct"])}.</td><td class="fl">Never truncate winners; the N9 flag (a third of green trades finished flat/red) is the costliest leak.</td></tr>
<tr><td class="lng">Do we sit in losers?</td><td class="fl">No: losers median <b>{ho["loss_med"]:g}d</b> vs winners <b>{ho["win_med"]:g}d</b>; {ho["loss_over_10d"]} of {ho["n_loss"]} losers lasted &gt;10 days.</td><td class="fl">Keep the hard stops and time rung as they are.</td></tr>
<tr><td class="lng">Does size carry information?</td><td class="fl">Not yet (section 3).</td><td class="fl">Narrow band; log Kelly/Brier/Blend + tier on every new position so this becomes testable.</td></tr>
<tr><td class="lng">What happens in a losing streak?</td><td class="fl">Brake tested in section 4.</td><td class="fl">Risk capital shrinks with drawdown and only rebuilds at a new high.</td></tr>
<tr><td class="lng">How efficiently do we use margin?</td><td class="fl">Pair legs in different names margin as two outright bets: GLD and SLV posted $69k between them on Oct 1 (corrected 2026-10-17 from $137k, which wrongly applied the book concentration test to each name).</td><td class="fl">Express metals pairs as GC/SI futures (CME spread credit, to confirm on IBKR what-if) and index pairs inside the broad-index group (SPY / QQQ / IWF / IWD / RSP / DIA, 90% offset).</td></tr>
</tbody></table></div>

<div class="sec"><h2>6 · Decided October 17, 2026</h2></div>
<ul style="font-size:12.5px;color:var(--body);line-height:1.6;margin:0 0 0 18px;max-width:1000px">
<li><b>TEF gross limit 3.0x</b>: gross is now measured margin-blended (rates futures face value spiked replay gross past 9x on Sep 24) and the book is governed by margin.</li>
<li><b>TEF 10% single-asset cap</b>: single stocks at levered size; pairs, spreads and futures limited by the margin they consume.</li>
<li><b>House band</b>: the 3.5–7.5% Kelly clamp is replaced by skip under 1% / 2 / 4 / 6%, cap 7% (1x), on the Brier estimate alone (capped 7.5%, no floor; Brier only since 2026-11-02 - was the Blend of quarter-Kelly and Brier); tw_model.blend_size. TEF's per-layer bands become risk sub-caps per layer.</li>
<li><b>Still to do (go-live):</b> (1) PM account live and IBKR what-if checked against pm_margin.py; (2) dial at 1.0 → 1.5 → 1.9 over the first month; (3) brake and ceiling enforced in deploy_kelly_tranche.</li></ul>
<div class="d" style="margin:14px 0;font-size:11.5px;color:var(--faint)">Sources: risk_brief.py → web/data/risk_brief.json · pm_backtest.py → backtest/pm_backtest.json · ledger/decisions.db · ledger/ideas.db.
Model ledger, not broker fills; futures margins are desk estimates; the PM model is unconfirmed until the PM account is live.</div>
"""


def live_body():
    """the LIVE tab (Brad 2026-10-26: "all pages only utilize the data starting on the live account"): the adopted RULES (sizing ladder,
    Oct 17 decisions) applied to the live IBKR account's own numbers. The demo-era EVIDENCE that set those rules (size buckets, PM replay,
    Grant's questions on the Aug 3 - Oct 21 ledger) stays in the Demo archive (web_trading/demo/risk_brief.html)."""
    import vehicle as V
    full = body()
    i2, i3 = full.find('<div class="sec"><h2>2 ·'), full.find('<div class="sec"><h2>3 ·')
    i6 = full.find('<div class="sec"><h2>6 ·'); i_end = full.find('<div class="d" style="margin:14px 0;font-size:11.5px;color:var(--faint)">Sources')
    policy = full[i2:i3] if 0 <= i2 < i3 else ""; decided = full[i6:i_end] if 0 <= i6 < i_end else ""
    try: A = json.loads((V.LIVE / "account.json").read_text(encoding="utf-8"))
    except Exception: A = {}
    try: pts = [p for p in json.loads((V.LIVE / "nav.json").read_text(encoding="utf-8"))["points"] if p.get("nlv")]
    except Exception: pts = []
    try: BP = json.loads((V.LIVE / "desk" / "buying_power.json").read_text(encoding="utf-8"))
    except Exception: BP = {}
    try: rows = json.loads((V.desk_dir() / "option_positions.json").read_text(encoding="utf-8"))
    except Exception: rows = []
    nlv = A.get("nlv") or 0; first = pts[0]["nlv"] if pts else nlv; peak = max([p["nlv"] for p in pts] + [nlv])
    dd = (nlv / peak - 1) * 100 if peak else 0.0
    brake = "full size" if dd > -3 else "new risk x 0.75" if dd > -5 else "new risk x 0.5" if dd > -8 else "new risk x 0.25"
    closed = [r for r in rows if r.get("closed")]; n_open = sum(1 for r in rows if not r.get("closed"))
    real = sum(float(r.get("realized") or 0) for r in closed)
    maint = A.get("maint_margin") or 0; regime = BP.get("regime", "-")
    dial = "1.0x (the PM dial is OFF: the account is margined on Reg T, not Portfolio Margin)" if not str(regime).startswith("PORTFOLIO") else "PM account live - dial per the ladder"
    tile = lambda k, v, s="": f'<div class="hstat"><span class="s">{k}</span><span class="v">{v}</span><span class="s">{s}</span></div>'
    return f"""
<div class="sec"><h2>Risk Briefing · the LIVE account</h2>
<div class="d">The adopted sizing and risk rules (Oct 17, 2026), run on the <b>live IBKR account only</b> (go-live Oct 22, 2026). The demo-era evidence that set
these rules - size buckets, the Portfolio Margin replay, Grant's questions on the Aug 3 &ndash; Oct 21 model ledger - is kept in the
<a href="demo/risk_brief.html" style="color:#7aa2c8">Demo archive</a>. The live record re-tests them once it holds 30+ closed trades.</div></div>
<div class="hero" style="display:flex;flex-wrap:wrap;gap:22px;margin:14px 0 6px">
{tile("Net liquidation (IBKR)", f"${nlv:,.0f}", f"first sync ${first:,.0f} &middot; peak ${peak:,.0f}")}
{tile("Drawdown from peak", f"{dd:+.2f}%", f"brake: <b>{brake}</b> (-3% / -5% / -8%)")}
{tile("Margin used (IBKR maint)", f"${maint:,.0f}", f"{maint / nlv * 100:.1f}% of NLV &middot; ceiling 50%" if nlv else "")}
{tile("Margin regime", regime, f"leverage dial {dial.split(' (')[0]}")}
{tile("Live record", f"{len(closed)} closed &middot; {n_open} open", f"realized ${real:,.0f} since go-live")}
</div>
<div class="d" style="font-size:12px;margin:0 0 8px">Leverage dial: {dial}. Re-testing the band needs <b>{max(0, 30 - len(closed))}</b> more closed live trades.</div>
{policy}
{decided}
<div class="d" style="margin:14px 0;font-size:11.5px;color:var(--faint)">Sources: live/account.json, live/nav.json (IBKR read-only sync), live/desk (the live ledger), live/desk/buying_power.json.
The rules text is the Oct 17 adoption; nothing here reads the demo ledger.</div>"""
