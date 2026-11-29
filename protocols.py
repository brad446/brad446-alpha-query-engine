"""protocols.py - the PROTOCOL REGISTRY & SCORECARD (Brad 2026-10-06: "we have developed so many testing protocols that it is getting
difficult to manage"). READ-ONLY: it changes no trading; it puts every protocol's claim next to its live record so retire / promote
decisions are made on evidence, one protocol at a time.

For every registered protocol:
  DESK record   completed desk trades attributed to its feed (feeds.feed_of): n, win %, banked $, expectancy, t-stat of the mean
                trade (is the banked number distinguishable from noise?), plus open trades and their marked P&L.
  SHADOW record its Auto Zone book (Kelly variant; paper $1M since 2026-09-25): return, open / closed, the edge its open positions
                CLAIMED (average win %) vs the share actually in profit now.
  OVERLAP       for the ranking boards: how many of a board's current names another board also holds (Jaccard) - five rankers
                re-ranking one pool is one bet, not five.
  SUGGESTED     lifecycle status from fixed rules (Research -> Shadow -> Desk-eligible -> Retired). A suggestion only; Brad decides.

Writes web/data/protocols.json; aqi_trading.py renders the terminal's Protocols tab from it (protocols_html()).
"""
import json, math, statistics as stt
from datetime import datetime
from pathlib import Path
from html import escape as esc

BASE = Path(__file__).resolve().parent
D = BASE / "web" / "data"

# kind: generator (universe-wide signal study) | ranker (re-ranks other studies' ideas) | discretionary (desk thesis / brief) |
#       event (one-off study tied to a single episode) | lens (overlay / context, places no trades) | macro (rates / FX studies)
REGISTRY = [
    # ── discretionary / thesis-driven ──
    ("desk_call", "Desk Call", "discretionary", [], "Desk Call", None, "Brad's own calls, sized by the house Blend (or a knowing override)."),
    ("event_studies", "Event Studies (AQI-ES briefs)", "discretionary", [], "Event Studies", None, "One tested event per brief (SI-01 silver reclaim, ZC-01 corn, ...)."),
    ("commodity_deploy", "Commodity Deploy", "discretionary", [], "Commodity Deploy", None, "Commodity futures deployments from the futures base-rate work."),
    ("ai_buywrites", "AI Buy-Writes", "discretionary", ["dip_buy.py"], "AI Buy-Writes", None, "Washout / dip-buy names held as buy-writes."),
    ("spread_lab", "Spread Lab (pairs)", "discretionary", ["ratio_regime.py"], "Spread Lab", None, "Ratio spreads from the Spread Lab z-scores; regime-tested fade vs momentum."),
    # ── universe-wide signal studies ──
    ("gap", "Gap Study", "generator", ["gap_regime.py"], "Gap Study", "gap", "Forward 60-min paths after significant gap opens, regime-split."),
    ("daily_testing", "Daily Testing", "generator", ["daily_testing.py"], "Daily Testing", "dt", "Long after a 21d or 200d stretched low (Brad 2026-11-06; all else retired) -> forward-probability ideas."),
    ("weekly_unusual", "Weekly Unusual Moves (strategy)", "generator", ["weekly_strategy.py"], None, None, "Weekly bars (Brad 2026-11-15): weekly return / consecutive weeks / 4-week return in each instrument's own tails since 2021, tested long and short at 1/2/4 weeks on the house model, TEF gate, liquid spreads, 20/30/30/20 replay. Saturdays; IDEA LEDGER ONLY until it earns a forward record."),
    ("market_analog", "Analog Map (history)", "lens", ["market_analog.py"], None, None, "When has the market looked like this before: a 13-leg cross-asset fingerprint over 5 / 21 / 42 / 65 / 90 sessions matched against every stretch since 1995, with a hand-written episode library (what was priced, what ended it, how the exit unfolded). A history project on the Regime Protocol page: display only, no ideas, no ledger."),
    ("unusual_moves", "Unusual Moves (screen)", "lens", ["unusual_moves.py"], None, None, "Daily screen: every instrument whose close-to-close move is in its own top / bottom 10% since 2023 (tiers 10 / 2.5 / 1%), clustered, with a vol multiple. Morning Desk section + daily PDF; flags go to the idea ledger only (move direction, 5 sessions)."),
    ("commodity_accel", "Commodity acceleration, both ways (forward test)", "lens", ["commodity_accel_feed.py"], None, None, "Pre-registered forward test (research_ride/prereg_commodity_accel_forward_2026-11-29.json): 15 commodity ETFs - long accelerating 126-day breakouts for 21 sessions; short accelerating breakdowns vs DBC for 63 sessions. Leads from commodity_momo.py; ledger only; momentum = outside the TEF."),
    ("accel_fade", "Fade accelerating breakouts (forward test)", "lens", ["accel_fade_feed.py"], None, None, "Pre-registered forward test (research_ride/prereg_accel_fade_forward_2026-11-29.json): new 126-day closing high on an accelerating 63-day run -> short vs RSP for 63 sessions. Found reversed in ride_study.py; ledger only, decided at 30 signal-weeks or 2027-06-30."),
    ("rs_turn", "Compass stretch roll-over (forward test)", "lens", ["rs_turn_feed.py"], None, None, "Pre-registered forward test (research_rs/prereg_rs_turn_forward_2026-11-28.json): a Compass fund whose 21-day peer RSI rolls back below 60 within 10 sessions of a top-5% stretch, short fund / long proxy for 63 sessions. Found in rs_crossover.py (in-sample +63d only); ledger only, decided at 30 signal-weeks or end-2027."),
    ("signal_board", "Signal Board", "lens", ["signal_board.py"], None, None, "Today's most extreme MA stretches and ratio X-day moves on the Flash page, graded by both house tests. Research display; passes go to the idea ledger only."),
    ("dt_shadow_stretch", "Daily Testing, dropped: moves + stretch", "lens", ["dt_shadow_stretch.py"], None, None, "Frozen Nov 5 code: extreme days and 5/21/65/200d stretches, both tails. Forward record only (Brad 2026-11-09)."),
    ("dt_shadow_setups", "Daily Testing, dropped: candle setups", "lens", ["dt_shadow_setups.py"], None, None, "Frozen pre-Nov 5 code: hammers, stars, Reversal Day, Open & Go, 2%/5% screen. Forward record only (Brad 2026-11-09)."),
    ("weekly", "Weekly Ideas", "generator", ["weekly_testing.py"], "Weekly Ideas", "wk", "Weekly-bar setups on equities."),
    ("weekly_spreads", "Weekly Spreads", "generator", ["weekly_spreads.py"], None, "wks", "Weekly-bar setups on commodities and ratio spreads."),
    ("range_close", "Range-Close / Completed Reversals", "generator", ["range_close.py"], "Completed Reversals", "rc", "Close-in-range + intraday reversal, top 250 stocks + 75 ETFs."),
    ("outside_rev", "Outside Reversals", "generator", ["outside_reversal.py", "outside_reversal_day.py"], None, "outrev", "Weekly / daily outside-reversal bars incl. ratio spreads."),
    ("rev_band", "Reversal Band", "generator", ["reversal_band.py"], None, "revband", "Bearish reversal at new 20-day highs, regime-tested."),
    ("semi_top5", "Top-5 Days (semis & memory)", "generator", ["semi_top5.py"], None, "semi5", "Follow-through after a top-5 up-day of the trailing year."),
    ("hilo", "High/Low Breaks", "generator", ["high_low_breaks.py"], None, "hilo", "New-high / new-low breaks."),
    ("touch_go", "65d Touch & Go", "generator", ["touch_go.py"], None, "touch", "Pullback to a rising 65-day MA in an uptrend."),
    ("stretch", "MA Stretch", "generator", ["stretch_model.py"], "MA Stretch", "stretch", "2-of-3 MA stretch extremes, mean reversion."),
    ("query_machine", "Query Machine", "discretionary", ["query_machine.py", "qm_ingest.py"], "Query Machine", None, "Brad's own plain-English condition questions, graded by the truth test in every regime window; briefs sent to the desk (feed 'Query Machine'). Booked only on Brad's call."),
    ("referee", "Research Referee", "generator", ["research_referee.py"], None, "referee", "Pre-registered hypotheses (SHA-locked), one causal harness (drift-adjusted, weekly de-dup, IS<2015 / OOS 2015+, placebo), LORD++ global false-discovery budget. PROMOTE and SEEN-PASS signals paper-trade here at a fixed 5% with the pre-registered horizon as the only exit - the live record decides any desk use."),
    ("peer_rsi", "Peer-RSI Lookbook", "generator", ["compass_lookbook.py", "lookbook_vol.py"], None, "peerrsi", "Compass funds at a peer-relative RSI extreme; GROUP test first (pre-registered fade, weekly de-dup, BH, consistent across horizons). Washed-out side only so far. Shadow first."),
    ("stretch_lab", "MA Stretch Lab", "generator", ["ma_stretch_lab.py"], None, "stretchlab", "Total odds after a 21/65/200 MA stretch; fade vs momentum measured per GROUP, multiple-testing corrected, OOS-confirmed. Shadow first."),
    ("reversal_trend", "Reversal & Trend", "generator", ["reversal_trend.py"], None, None, "4% intraday reversals in context."),
    ("trigger_portal", "Trigger Portal", "generator", ["trigger_portal.py"], None, None, "Standardized trigger scan across products and ratios."),
    ("large_movers", "Large Movers", "generator", ["large_movers.py"], None, None, "Volatility-adjusted multi-horizon move scanner."),
    ("rvx", "RVX Duration", "generator", ["rvx_duration.py"], None, None, "Sub-20 RVX regime duration (IWM)."),
    # ── rankers (re-rank other studies' ideas) ──
    ("t15", "Testing 15", "ranker", ["testing15.py"], "Testing 15", "t15", "Top 15 ideas pooled across every Testing bucket."),
    ("ensemble", "Ensemble 25", "ranker", ["ensemble.py"], "Ensemble 25", "ens", "Edge-over-base x confluence board."),
    ("storm50", "STORM 50", "ranker", ["storm50.py"], "STORM 50", "storm50", "5-dimension STORM rigor ranking across all feeds."),
    ("stormbook", "STORM Book", "ranker", ["storm_book.py"], None, "stormbook", "Weighted top-10 model portfolio from the scanners."),
    ("best_trades", "Best Trades (trade-type engine)", "ranker", ["trade_types.py"], "Best Trades", "bt", "Best option structure per Testing idea by empirical Kelly."),
    ("board", "Research Board", "ranker", ["the_board.py"], "Research Board", "board", "Union of every scanner's extreme readings."),
    ("radar", "Radars (Kelly / Daily / Radar Deploy)", "ranker", ["build_radar_slate.py"], ["Kelly Radar", "Daily Radar", "Radar Deploy"], None, "The Radar slate deployments."),
    # ── macro ──
    ("macro", "Macro Studies", "macro", ["fx_dollar_study.py", "fx_exhaustion_study.py", "global_rates_study.py", "rates_universe.py", "macro_divergence.py", "analog_regime.py"],
     "Macro Studies", None, "Rates curves, FX stretch / exhaustion, macro divergence, analog regimes."),
    # ── lenses (context, no trades of their own) ──
    ("regime_protocol", "Regime Protocol", "lens", ["regime_protocol.py"], None, None, "Regime admission + 60-session health monitor (filter, not a signal)."),
    ("testing_hub", "Testing Hub", "lens", ["testing_hub.py"], None, None, "Every bucket on one bench + confluence grid."),
    ("smh_ew", "SMH Equal-Weight", "lens", ["smh_ew.py"], None, None, "Semis concentration lens."),
    # ── one-off event studies ──
    ("copper_event", "Copper record-close event", "event", ["copper_event.py"], None, None, "One episode (record close under resistance)."),
    ("iwd_island", "IWD island top", "event", ["iwd_island.py"], None, None, "One analog signal study (AQ-QNT-2026-0708-IWD)."),
    ("pltr_washout", "PLTR washout", "event", ["pltr_washout.py"], None, None, "Single-name washout-reversal study."),
    ("soybean_storm", "Soybean summer thrust", "event", ["soybean_storm.py"], None, None, "July 2026 soybean STORM note."),
    ("ai_degross", "AI capex de-grossing", "event", ["ai_degross.py"], None, None, "GS-desk basket study (Sep 15 2026)."),
    ("squeeze_shorts", "JPM 3Q26 shorts screen", "event", ["squeeze_shorts.py"], None, None, "A bank's quarterly short list run through our stretch."),
]
RANKER_BOOKS = ["t15", "ens", "storm50", "stormbook", "bt", "board", "rc", "wk", "dt"]


def desk_records():
    import feeds
    import vehicle as _veh                                          # LIVE desk record only (Brad 2026-10-26: "all pages only utilize the
    DD = _veh.desk_dir()                                            # data starting on the live account") - the demo record is in the Demo archive
    P = json.loads((DD / "option_positions.json").read_text(encoding="utf-8"))
    try:
        live = {p["id"]: p for p in json.loads((DD / "trading_book.json").read_text(encoding="utf-8"))["live"]}
    except Exception:
        live = {}
    rec = {}
    for p in P:
        f = feeds.feed_of(p)
        r = rec.setdefault(f, {"closed": [], "open_n": 0, "open_pnl": 0.0, "first": None, "last": None})
        d = str(p.get("open_dt") or "")[:10]
        if d: r["first"] = min(r["first"] or d, d); r["last"] = max(r["last"] or d, d)
        if p.get("closed"):
            r["closed"].append(float(p.get("realized") or 0))
        elif int(p.get("contracts") or p.get("shares") or 0) > 0:
            r["open_n"] += 1; r["open_pnl"] += float((live.get(p["id"]) or {}).get("pnl") or 0)
    out = {}
    for f, r in rec.items():
        x = r["closed"]; n = len(x)
        mean = sum(x) / n if n else 0.0
        sd = stt.pstdev(x) if n > 1 else 0.0
        t = (mean / (sd / math.sqrt(n))) if (n > 1 and sd > 0) else 0.0
        out[f] = {"n": n, "win": round(sum(1 for v in x if v > 0) / n * 100) if n else None, "banked": round(sum(x)),
                  "exp": round(mean), "t": round(t, 2), "open_n": r["open_n"], "open_pnl": round(r["open_pnl"]), "first": r["first"], "last": r["last"]}
    return out


def shadow_records():
    try:
        z = json.loads((D / "zone" / "zone_ledger.json").read_text(encoding="utf-8"))
    except Exception:
        return {}, {}, None
    nav0 = float(z.get("nav0") or 1e6); out = {}; syms = {}
    for k, b in z.get("books", {}).items():
        # from go-live Oct 22 (Brad 2026-10-26), as the Auto Zone tab: only trades ENTERED since, on a fresh base
        FROM = "2026-10-22"
        pos = [p for p in (b.get("positions") or []) if str(p.get("entry_ts", ""))[:10] >= FROM]
        cl = [p for p in (b.get("closed") or []) if str(p.get("entry_ts", ""))[:10] >= FROM]
        def upnl(p):
            s = 0.0
            for l in p.get("legs", []):
                m, e = l.get("mark"), l.get("entry")
                if m is None or e is None: continue
                s += float(l.get("side", 1)) * (float(m) - float(e)) * float(l.get("qty") or 0)
            return s
        inprof = [upnl(p) > 0 for p in pos]
        claims = [float(p["win"]) for p in pos if p.get("win") is not None]
        eq = nav0 + sum(float(p.get("pnl") or 0) for p in cl) + sum(upnl(p) * (100 if p.get("kind") == "option" else 1) for p in pos)
        out[k] = {"ret": round((eq / nav0 - 1) * 100, 2), "open": len(pos), "closed": len(cl),
                  "claimed_win": round(sum(claims) / len(claims)) if claims else None,
                  "now_in_profit": round(sum(inprof) / len(inprof) * 100) if inprof else None}
        syms[k] = {p.get("sym") for p in pos if p.get("sym")}
    return out, syms, "2026-10-22 (go-live; ledger since " + str(z.get("started"))[:10] + ")"


def overlap(syms):
    rows = []
    for a in RANKER_BOOKS:
        A = syms.get(a) or set(); best = (None, 0.0)
        for b in RANKER_BOOKS:
            if b == a: continue
            B = syms.get(b) or set()
            j = len(A & B) / len(A | B) if (A | B) else 0.0
            if j > best[1]: best = (b, j)
        rows.append({"book": a, "n": len(A), "most_like": best[0], "jaccard": round(best[1] * 100)})
    return rows


def suggest(kind, desk, shadow, ov, feeds=(), key=""):
    try:
        from bt_rules import PAUSED_FEEDS
    except Exception:
        PAUSED_FEEDS = set()
    if any(f in ("STORM 50", "Ensemble 25") for f in feeds):
        return ("Retired", "retired everywhere 2026-10-10 (Brad): re-ranked the same scanner feeds and lost money live; open Auto Zone paper positions run off")
    if any(f in PAUSED_FEEDS for f in feeds):
        return ("Paused (desk)", "no new desk trades (bt_rules.PAUSED_FEEDS, Brad 2026-10-06); still running as an Auto Zone paper book to earn its way back")
    if kind == "lens": return ("Lens", "places no trades - keep as context")
    if key in ("reversal_trend", "rvx"):
        return ("Archived", "research-only scanner archived out of the nightly 2026-10-11 (Brad: full prune); page kept as a record")
    if kind == "event": return ("Archived", "one-off episode study - archived out of the nightly 2026-10-11 (Brad); page kept as a record")
    if desk and desk["n"] >= 8:
        if desk["banked"] < 0: return ("Move to shadow", f"{desk['n']} desk trades, {desk['win']}% win, banked {desk['banked']:+,} - stop desk deployment, keep it in Auto Zone to earn its way back")
        if desk["t"] >= 2: return ("Desk-eligible", f"banked {desk['banked']:+,} over {desk['n']} trades, t {desk['t']} - distinguishable from noise")
        return ("Earning, unproven", f"banked {desk['banked']:+,} over {desk['n']} trades but t {desk['t']} < 2 - could still be luck")
    if ov and ov["jaccard"] >= 40: return ("Redundant?", f"{ov['jaccard']}% of its names overlap {ov['most_like']} - one bet, not two")
    if desk and desk["n"] > 0: return ("Too few trades", f"only {desk['n']} completed desk trades - keep in shadow until 20-30")
    if shadow: return ("Shadow only", "no desk trades yet - judged on its Auto Zone record")
    return ("Research only", "no desk trades and no shadow book - no live record at all")


def build():
    desk = desk_records(); shadow, syms, zstart = shadow_records(); ov = {r["book"]: r for r in overlap(syms)}
    rows = []
    for key, name, kind, scripts, feed, zbook, hyp in REGISTRY:
        fl = feed if isinstance(feed, list) else ([feed] if feed else [])
        ds = [desk[f] for f in fl if f in desk]
        dr = None
        if ds:
            n = sum(x["n"] for x in ds); banked = sum(x["banked"] for x in ds)
            dr = {"n": n, "banked": banked, "win": round(sum((x["win"] or 0) * x["n"] for x in ds) / n) if n else None,
                  "exp": round(banked / n) if n else 0, "t": max((x["t"] for x in ds), default=0) if len(ds) == 1 else round(sum(x["t"] for x in ds) / len(ds), 2),
                  "open_n": sum(x["open_n"] for x in ds), "open_pnl": sum(x["open_pnl"] for x in ds)}
        sh = shadow.get(zbook) if zbook else None
        st, why = suggest(kind, dr, sh, ov.get(zbook) if zbook else None, fl, key)
        rows.append({"key": key, "name": name, "kind": kind, "scripts": scripts, "feeds": fl, "zone": zbook, "hyp": hyp,
                     "desk": dr, "shadow": sh, "overlap": ov.get(zbook) if zbook else None, "status": st, "why": why})
    tot = {"protocols": len(rows), "by_kind": {k: sum(1 for r in rows if r["kind"] == k) for k in ("discretionary", "generator", "ranker", "macro", "lens", "event")},
           "by_status": {}}
    for r in rows: tot["by_status"][r["status"]] = tot["by_status"].get(r["status"], 0) + 1
    out = {"asof": datetime.now().strftime("%Y-%m-%d %H:%M"), "zone_started": zstart, "rows": rows, "overlap": list(ov.values()), "tot": tot}
    (D / "protocols.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


# ───────────────────────── terminal tab ─────────────────────────
ST_COL = {"Archived": "#6e7681", "Retired": "#6e7681", "Paused (desk)": "#a371f7", "Desk-eligible": "#3fb950", "Earning, unproven": "#7ee787", "Move to shadow": "#f85149", "Redundant?": "#e3b341", "Too few trades": "#9aa7b8",
          "Shadow only": "#7aa2c8", "Research only": "#6b7686", "Archive candidate": "#d29922", "Lens": "#5f6b7a"}
KIND_LBL = {"discretionary": "Thesis / desk", "generator": "Signal study", "ranker": "Ranker", "macro": "Macro", "lens": "Lens", "event": "One-off event"}


def protocols_html(d=None):
    d = d or json.loads((D / "protocols.json").read_text(encoding="utf-8"))
    def m(v): return "&mdash;" if v is None else (("+" if v > 0 else ("-" if v < 0 else "")) + f"${abs(v):,.0f}")
    css = """<style>
.pr-chips{display:flex;flex-wrap:wrap;gap:8px;margin:6px 0 14px}.pr-chip{background:#0d1219;border:1px solid #1c2430;border-radius:10px;padding:9px 13px;min-width:120px}
.pr-chip b{display:block;font-size:20px;color:#e8eef5;font-variant-numeric:tabular-nums}.pr-chip span{font-size:11px;color:#9aa7b8}
.pr-st{display:inline-block;font-size:10.5px;font-weight:800;padding:2px 9px;border-radius:20px;border:1px solid currentColor;white-space:nowrap}
.pr-why{font-size:11px;color:#9aa7b8;white-space:normal;text-align:left;min-width:220px;max-width:360px}
.pr-k{font-size:10px;color:#9aa7b8;text-transform:uppercase;letter-spacing:.05em}
.pr-bar{display:inline-block;height:8px;border-radius:4px;vertical-align:middle;margin-right:6px}
</style>"""
    rows = sorted(d["rows"], key=lambda r: (["Archived", "Retired", "Paused (desk)", "Move to shadow", "Redundant?", "Archive candidate", "Desk-eligible", "Earning, unproven", "Too few trades", "Shadow only", "Research only", "Lens"].index(r["status"]),
                                               -((r["desk"] or {}).get("banked") or 0)))
    mx = max([abs((r["desk"] or {}).get("banked") or 0) for r in rows] + [1])
    trs = ""
    for r in rows:
        dk, sh, ov = r["desk"], r["shadow"], r["overlap"]; col = ST_COL.get(r["status"], "#9aa7b8")
        b = (dk or {}).get("banked")
        bar = (f'<span class="pr-bar" style="width:{max(2, abs(b)/mx*90):.0f}px;background:{"#3fb950" if b >= 0 else "#f85149"}"></span>' if b else "")
        trs += (f'<tr><td class="pos" title="{esc(r["hyp"])}">{esc(r["name"])}<div class="pr-k">{KIND_LBL[r["kind"]]}</div></td>'
                f'<td><span class="pr-st" style="color:{col}">{r["status"]}</span></td>'
                f'<td class="num">{dk["n"] if dk else "&mdash;"}</td><td class="num">{(str(dk["win"]) + "%") if dk and dk["win"] is not None else "&mdash;"}</td>'
                f'<td class="num" style="text-align:left">{bar}<b class="{"up" if (b or 0) >= 0 else "dn"}">{m(b) if dk else "&mdash;"}</b></td>'
                f'<td class="num">{dk["t"] if dk and dk["n"] > 1 else "&mdash;"}</td>'
                f'<td class="num">{(str(dk["open_n"]) + " / " + m(dk["open_pnl"])) if dk and dk["open_n"] else "&mdash;"}</td>'
                f'<td class="num">{(("+" if sh["ret"] >= 0 else "") + str(sh["ret"]) + "%") if sh else "&mdash;"}</td>'
                f'<td class="num">{(str(sh["claimed_win"]) + "% / " + str(sh["now_in_profit"]) + "%") if sh and sh["claimed_win"] is not None and sh["now_in_profit"] is not None else "&mdash;"}</td>'
                f'<td class="num">{(str(ov["jaccard"]) + "% " + str(ov["most_like"])) if ov and ov["most_like"] else "&mdash;"}</td>'
                f'<td class="pr-why">{esc(r["why"])}</td></tr>')
    T = d["tot"]; bs = T["by_status"]
    chips = "".join(f'<div class="pr-chip"><b style="color:{ST_COL.get(k, "#e8eef5")}">{v}</b><span>{k}</span></div>' for k, v in sorted(bs.items(), key=lambda kv: -kv[1]))
    head = (f'<div class="hero" style="padding:12px 20px"><div><div class="hl">Protocol Registry &amp; Scorecard</div>'
            f'<div class="hv" style="font-size:26px">Which of our {T["protocols"]} protocols are earning?</div></div>'
            f'<div class="hstat" style="margin-left:auto"><span class="v" style="font-size:13px">as of {d["asof"]}</span><span class="s">read-only &middot; suggestions, Brad decides</span></div></div>')
    note = ('<div class="sec"><div class="d">Every protocol, its <b>LIVE desk record</b> (IBKR account since go-live 2026-10-22; the demo record is in the Demo archive) (completed trades attributed to its feed: n, win, banked, and the <b>t-stat</b> of the mean trade &mdash; '
            'below 2 the banked number can still be luck) and its <b>shadow record</b> (its Auto Zone paper book since ' + str(d.get("zone_started") or "")[:10] +
            ': return, and the win rate its open positions <i>claimed</i> vs the share actually in profit now). <b>Overlap</b> = how much of a ranker\'s current names another '
            'ranker also holds. <b>Status</b> follows fixed rules: losing on the desk over 8+ trades &rarr; move to shadow; t &ge; 2 &rarr; desk-eligible; one-off episodes &rarr; archive candidate; '
            'heavy overlap &rarr; redundant. Nothing here changes trading.</div></div>')
    tbl = ('<div class="tw"><table><thead><tr><th>Protocol</th><th>Suggested status</th><th>Desk n</th><th>Win</th><th style="text-align:left">Banked</th><th>t</th>'
           '<th>Open (n / P&amp;L)</th><th>Shadow return</th><th>Claimed / in profit</th><th>Most overlap</th><th style="text-align:left">Why</th></tr></thead><tbody>' + trs + '</tbody></table></div>')
    return css + head + f'<div class="pr-chips">{chips}</div>' + note + tbl


if __name__ == "__main__":
    o = build()
    print(f"protocols: {o['tot']['protocols']} registered | " + " | ".join(f"{k} {v}" for k, v in o["tot"]["by_status"].items()))
