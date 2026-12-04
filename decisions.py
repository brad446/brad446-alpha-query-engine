"""decisions.py - the DECISION LEDGER (Brad 2026-10-14; spec docs/decision_records_spec.md).

One row per DECISION (enter / exit / override / skip / reverse / restate / rule_change), not per fill, in ledger/decisions.db
(git-tracked with -f like ideas.db; NOT in web/ - it holds the reasons behind desk trades).

    python decisions.py            sweep the blotter + positions, log today's primary ideas, record skips, fill outcomes
    python decisions.py --show     print the ledger

Where rows come from
  SWEEP (code)   every booking / exit script already writes web/data/order_log.json, so one sweep covers them all:
                 the first fill of each position = its ENTER decision; each day's closing fills = an EXIT decision, classified
                 'rule' (AUTO ladder / take-profit / stop / ratchet / time rung / margin ladder / brief exits) or 'brad'
                 (DESK close / user exit level). Entries whose note says OVERRIDE are kind 'override', who 'brad'.
  MANUAL         decisions made in chat, written with their reasons (MANUAL below = this week's backfill). A manual row with
                 the same dec_id replaces the swept one (richer rule_says / why).
  SKIPS          a Flash Report primary TRADE (primary_log) with no position opened in the next session = 'skip', who 'brad'.
  OUTCOMES       an ENTER/override row gets its outcome when the position closes: realized $, return on the capital its opening
                 fills used, days held, exit reasons, best/worst P&L (pnl_history) and capture = realized / best.
Nothing here places or changes a trade.
"""
import json, re, sqlite3, sys
from datetime import datetime, date
from pathlib import Path

ROOT = Path(__file__).parent
import vehicle as _veh
# LIVE build (Brad 2026-10-26: "Oct 22"): the sweep reads the LIVE ledger (live/desk) - every live order is Brad's, placed in TWS. Demo rows
# already in decisions.db (ts < go-live) stay as the record; scorecard.py scores only decisions from GO_LIVE on.
LIVE, GO_LIVE = _veh.demo_frozen(), "2026-10-22"
D = _veh.desk_dir()
DB = ROOT / "ledger" / "decisions.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions(
  dec_id TEXT PRIMARY KEY, ts TEXT, kind TEXT, position_id TEXT, sym TEXT, dir TEXT, source TEXT, idea_id TEXT,
  who TEXT, rule_says TEXT, decided TEXT, override INTEGER, why TEXT,
  evidence TEXT, ext_context TEXT, int_context TEXT, plan TEXT, counterfactual TEXT, outcome TEXT,
  origin TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS primary_log(
  asof TEXT, sym TEXT, dir TEXT, tier TEXT, src TEXT, blend REAL, logged TEXT, PRIMARY KEY(asof, sym, dir));
"""
RULE_EXIT = re.compile(r"AUTO|LADDER|TAKE PROFIT|STOP|RATCHET|TIME RUNG|TIME STOP|EXHAUSTION|BREAKEVEN|TRAIL|TRIPWIRE|EXIT-GUARD|"
                       r"captured >= TP|cut to preserve|R1|L2|margin|BUYWRITE", re.I)
BRAD_EXIT = re.compile(r"DESK close|user exit|Brad|desk exit|EXITED at|manual", re.I)
OPEN_ACTIONS = {"buy", "open", "add", "sell", "cover", "short"}


def J(x): return json.dumps(x, ensure_ascii=False, separators=(",", ":")) if x is not None else None
def load(p, d=None):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception: return d


def db():
    c = sqlite3.connect(DB); c.executescript(SCHEMA); return c


def upsert(c, r, keep_manual=True):
    """write a decision; a swept row never overwrites a MANUAL row with the same dec_id."""
    if keep_manual and r.get("origin") == "sweep":
        o = c.execute("SELECT origin FROM decisions WHERE dec_id=?", (r["dec_id"],)).fetchone()
        if o and o[0] == "manual":
            return
    cols = ["dec_id", "ts", "kind", "position_id", "sym", "dir", "source", "idea_id", "who", "rule_says", "decided", "override", "why",
            "evidence", "ext_context", "int_context", "plan", "counterfactual", "outcome", "origin", "updated"]
    r = dict(r); r["updated"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    for k in ("evidence", "ext_context", "int_context", "plan", "counterfactual", "outcome"):
        if isinstance(r.get(k), (dict, list)): r[k] = J(r[k])
    old = c.execute("SELECT outcome FROM decisions WHERE dec_id=?", (r["dec_id"],)).fetchone()
    if old and old[0] and not r.get("outcome"): r["outcome"] = old[0]           # keep a filled outcome
    c.execute(f"INSERT OR REPLACE INTO decisions({','.join(cols)}) VALUES({','.join('?' * len(cols))})", [r.get(k) for k in cols])


def pdir(p):
    st = p.get("structure") or ""
    if st in ("put_spread", "long_put", "bear_call_spread", "short_index", "short_equity"): return "short"
    if st in ("short_call",) and "covered" not in str(p.get("sym", "")).lower(): return "short"
    return "long"


# ── 1. sweep: positions + blotter -> enter / exit decisions ─────────────────────────────────────────────────────────────
def sweep(c):
    P = load(D / "option_positions.json", []) or []; O = load(D / "order_log.json", []) or []
    byid = {}
    for o in O: byid.setdefault(o.get("id"), []).append(o)
    n = 0
    for p in P:
        rows = sorted(byid.get(p["id"], []), key=lambda o: str(o.get("ts")))
        if not rows: continue
        note = str(p.get("note") or "")
        first = next((o for o in rows if o.get("action") in OPEN_ACTIONS and o.get("realized") in (None, 0)), rows[0])
        ovr = "OVERRIDE" in note.upper()
        who = "brad" if (ovr or LIVE) else ("rule+brad" if (p.get("feed") in ("Desk Call", "Event Studies") or "Brad" in note[:400]
                                                  or note.startswith(("Day plan", "Night plan"))) else "rule")
        upsert(c, dict(dec_id=f"{str(first.get('ts'))[:10]}|{p['id']}|enter", ts=first.get("ts"), kind="override" if ovr else "enter",
                       position_id=p["id"], sym=p.get("ticker"), dir=pdir(p), source=p.get("feed"), who=who,
                       rule_says=("house sizing said no trade / smaller size (Blend 0 or above the cap)" if ovr else "trade"),
                       decided=f"{p.get('structure')} {p.get('orig_qty') or p.get('contracts') or p.get('shares')} @ {p.get('entry_prem')}",
                       override=1 if ovr else 0, why=note[:300], plan=J({"structure": p.get("structure"), "horizon_d": p.get("horizon_d"),
                       "brief_exits": p.get("brief_exits"), "ladder_exempt": p.get("ladder_exempt"), "hold_to_expiry": p.get("hold_to_expiry")}),
                       origin="sweep"))
        n += 1
        # exits: one decision per (date, who)
        groups = {}
        close_act = "cover" if p.get("side") == "Short" else "sell"
        for o in rows:
            if o is first: continue
            if LIVE:                                                     # live blotter: a closing fill is the opposite side (IBKR often reports realized late / 0)
                if o.get("action") != close_act: continue
            elif o.get("realized") in (None,) or o.get("action") not in ("sell", "cut", "trim", "cover"): continue
            det = str(o.get("detail") or "")
            w = "brad" if LIVE or (BRAD_EXIT.search(det) and not RULE_EXIT.search(det[:40])) else "rule"
            k = (str(o.get("ts"))[:10], w); g = groups.setdefault(k, {"qty": 0, "realized": 0, "ts": o.get("ts"), "why": []})
            g["qty"] += o.get("qty") or 0; g["realized"] += o.get("realized") or 0
            if len(g["why"]) < 3: g["why"].append(det[:120])
        if LIVE and groups:                                              # live realized = the position's own (average cost, fills) split by closed qty
            tq = sum(g["qty"] for g in groups.values()) or 1
            for g in groups.values(): g["realized"] = float(p.get("realized") or 0) * g["qty"] / tq
        for (d0, w), g in groups.items():
            upsert(c, dict(dec_id=f"{d0}|{p['id']}|exit|{w}", ts=g["ts"], kind="exit", position_id=p["id"], sym=p.get("ticker"), dir=pdir(p),
                           source=p.get("feed"), who=w, rule_says=("rule exit" if w == "rule" else "Brad's exit in TWS (live account)" if LIVE else "rules would hold"),
                           decided=f"closed {g['qty']} for {g['realized']:+,.0f}", override=0 if (w == "rule" or LIVE) else 1,
                           why=" | ".join(g["why"]), outcome=J({"realized": round(g["realized"])}), origin="sweep"))
            n += 1
    return n


# ── 2. this week's decisions made in chat (backfill, Brad 2026-10-12..14) ──────────────────────────────────────────────
MANUAL = [
    dict(dec_id="2026-12-04|research|commodity_sleeve|design", ts="2026-12-04 12:00", kind="rule_change", position_id="", sym="COMMODITY MOMENTUM SLEEVE", dir="",
         source="research_ride/prereg_commodity_sleeve_2026-12-04.json + commodity_sleeve.py", who="brad", rule_says="on a T2 PASS the registration offers a commodity momentum sleeve design, shadow first (momentum is off the TEF fade mandate)",
         decided="Brad: start the shadow design now rather than wait for the forward feed; pre-registered trade-level replay (next-close fills, 3 exits, random-entry placebo) -> neither side viable by its own rule (long +1.1 pts p 0.12, short pair -0.3) -> no shadow book built; forward feed commodity_accel keeps running", override=0,
         why="trigger PASS was on weekly cross-sectional samples; traded on next-close fills vs random entry dates the edge is not significant"),
    dict(dec_id="2026-12-02|terminal|risk_navigation|build", ts="2026-12-02 22:00", kind="rule_change", position_id="", sym="AQI TERMINAL", dir="",
         source="risk_nav.py + risk_nav_view.py (terminal tab Risk Navigation, risknav.html)", who="brad", rule_says="no position-level risk navigator in the terminal (Risk tab = account-level model)",
         decided="new top-level terminal tab 'Risk Navigation' laid out like IBKR's TWS Risk Navigator (dashboard, product tabs, drill-down reports, custom scenario, relative P&L graph, Edit Beta, what-if include/add), fed by the read-only sync; AQI model numbers, labelled as not IBKR's", override=0,
         why="Brad: IBKR released a strong risk tool under Risk Navigator; mimic its structure for our connector and account in a separate new tab. Display only - nothing stages or sends an order."),
    dict(dec_id="2026-12-01|research|qm_small_samples|rule_change", ts="2026-12-01 10:00", kind="rule_change", position_id="", sym="QUERY MACHINE", dir="",
         source="web/_worker.js qmLean (Query Machine pass rule)", who="brad", rule_says="engine verdict text uses a 10-episode minimum; the pass rule (tested) has none",
         decided="small samples accepted going forward: the Query Machine pass rule keeps no minimum episode count", override=0,
         why="QQQ down-3% month with a +3% final-3-day rally (Nov 2026): 8 past cases, +5d 25% vs 61% (p 0.063) reads tested; Brad chose to keep accepting small samples (post-COVID recency preference)."),
    dict(dec_id="2026-11-30|CVX|iron_condor|override", ts="2026-11-30 10:25", kind="override", position_id="", sym="CVX", dir="neutral",
         source="chat study: CVX spike-and-fade (high >= +1.5% over prior close, close in bottom 25% of range) fired Fri Nov 27; episodes since Q4 2025 (Brad's window, Iran war)", who="brad",
         rule_says="trigger never ran through the house test = no size (Brier 0)",
         decided="deliberate OVERRIDE: SELL 9 CVX Dec 11 2026 197.5/205/222.5/230 iron condors at LMT 1.80 credit (floor 1.55), max loss ~5.70/condor = ~$5.1k = 0.69% NAV (option cap 0.75%); take profit buy back at 0.45, close if CVX closes outside 205/222.5, time exit Dec 10 close; Brad places the order", override=1,
         why="Since Q4 2025 the 10 episodes moved a median 2.1% in 10 sessions vs 3.5% normal, none >= 6.5%; the Dec 11 straddle priced 3.95%. Replay at Nov 30 prices: iron condor 10/10 wins, +36% avg of max loss. n10, reconstructed trigger, thin Dec 11 strikes."),
    dict(dec_id="2026-11-29|QQQ|call_backspread|override", ts="2026-11-29 20:00", kind="override", position_id="", sym="QQQ", dir="long",
         source="Query Machine: QQQ up >= 5.5% over 4 sessions (live Nov 27, part of the Nov 11 episode)", who="brad",
         rule_says="Brier size 0 (fails the odds test; payoff pass at +5d is to the DOWNSIDE) = no trade",
         decided="deliberate sizing OVERRIDE at probe size (house option cap 0.75% NAV = about 1 spread): Jan 15 2027 call backspread, sell 1 650C / buy 2 685C for ~4.66 credit, max loss ~30.3 at 685, profit above ~715; recheck on Monday Nov 30's live chain before any order (Brad places it)", override=1,
         why="Brad wants to own the outlier asymmetry after the rally (2 of 6 episodes since Oct 2023 moved 12-17% in 33 sessions). Long straddles/strangles lost in every window (implied 28-31% vs 23.5% realized); the backspread sells the rich ATM call and buys the cheaper upside wing: since Oct 2023 n6 50% win +2% of max loss, since 2011 53% win -10% (median +9%). The iron condor (the opposite bet) scored best."),
    dict(dec_id="2026-11-29|research|payoff_route|rule_change", ts="2026-11-29 19:00", kind="rule_change", position_id="", sym="FEEDS", dir="",
         source="payoff_route.py (Daily Testing, Weekly Ideas, Range-Close)", who="brad", rule_says="odds test only (+5 pts, p<0.10) decides a trade idea",
         decided="add a size-of-move SECOND ROUTE (median vs era-matched random dates; avg win bigger with avg loss not worse) to the trade-idea feeds, LEDGER ONLY - no size, no Flash, until the forward record shows it pays", override=0,
         why="Brad: a 55% vs 52% signal fails the odds test even when its gains are significantly larger. Placebo: daily stretched lows pass 30% vs 9-10% random (vol-matched too); weekly candles 7% vs 9% random = nothing."),
    dict(dec_id="2026-11-29|research|ride_triggers|skip", ts="2026-11-29 12:00", kind="skip", position_id="", sym="TEF", dir="",
         source="ride_study.py (pre-registered research_ride/prereg_2026-11-29.json)", who="rule", rule_says="no trigger PASSES = no ride sleeve, no TEF filter",
         decided="no momentum ride sleeve and no Hurst filter from this study; accelerating-breakout underperformance (T2 long reversed) flagged as a lead for a fresh registration", override=0,
         why="Brad asked for momentum trigger functions (West/SFI scaling, Miller) so the TEF can ride trends. 3 of 72 cells passed the bar (chance ~7); post-2020 momentum flat; accelerating breakouts lagged in all 12 cells."),
    dict(dec_id="2026-11-28|research|rs_crossover|restate", ts="2026-11-28 12:00", kind="restate", position_id="", sym="COMPASS", dir="",
         source="rs_crossover.py (pre-registered research_rs/prereg_2026-11-28.json)", who="brad", rule_says="all 8 crossover verdicts FAIL = no Compass section, no size",
         decided="no Crossovers section; the stretch-then-turn fade (+63d only) re-registered as a forward test, ledger only (rs_turn_feed.py, prereg_rs_turn_forward_2026-11-28)", override=0,
         why="Brad asked for momentum RS crossovers on the Compass ETFs + top-50 vs XLG for more outputs. 2 of 64 cells passed (chance ~6); momentum crossovers leaned to fade; Brad chose option 1: track the +63d stretch roll-over forward."),
    dict(dec_id="2026-11-23|research|vix_curve|skip", ts="2026-11-23 12:00", kind="skip", position_id="", sym="VX", dir="",
         source="vix_studies.py (AQI-ES-2026-VIX-01, pre-registered research_vix/prereg_2026-11-23.json)", who="rule", rule_says="fails the house test = no structure, no size; one pass in 15 tests = shadow only",
         decided="no VX trade from the curve signals (H1a/H1b/H2/H5 fail); H3 contango calendar passes odds at 10d (75.9 vs 64.9, p 0.045) -> shadow-track only; desk plumbing (step 3) not started", override=0,
         why="Brad asked for volatility trades tied to the VIX futures curve. Short VX wins 62-71% on carry alone; no curve timing reliably beats it; Nov 5 cross / Nov 9 turn shorts lost 28% / 46% by Nov 20."),
    dict(dec_id="2026-11-20|research|ytd_round_qqq|skip", ts="2026-11-20 16:30", kind="skip", position_id="", sym="QQQ", dir="long",
         source="Query Machine ytd_round + ytd_roundtrip_pooled.py (AQI-ES-2026-QQQ-01)", who="rule", rule_says="fails the house test (>=10 episodes, >=5 pts over base, p<0.10) = no structure, no size",
         decided="no trade on the YTD round trip (QQQ up 20%+ YTD, now negative, Q4); NDX + SOX + semis subset + 1980 history all fail too", override=0,
         why="Brad asked what happens over 126 sessions after QQQ round-trips a 20% YTD gain in Q4. QQQ n=2 (-60% / +23%); pooled 556 cases: 67.4% up vs 68.6% normal, beat SPY 62.2% vs 62.3% (survivorship); 1980+ 938 cases +1.5 pts p 0.35; post-2020 ~0. Only the SIZE of the move is larger (20.5% vs 17.5% median) - a vol view untested vs implied."),
    dict(dec_id="2026-11-02|policy|sizing_brier_only|restate", ts="2026-11-02 09:00", kind="restate", position_id="", sym="ALL", dir="",
         source="Sizing policy", who="brad", rule_says="desk size = house band on the Kelly+Brier Blend (both must see an edge; size = their average) since 2026-09-28",
         decided="desk size = house band on BRIER ALONE (Kelly shown for reference only); house test, bands 2/4/6, 7% cap and 0.75% option risk unchanged", override=0,
         why="Brad: 'switch to Brier' after the Auto Zone twin books (entries Sep 25 - Oct 9): ideas Kelly took that Brier refused lost $298k (118, 49% win); ideas Brier took that the Blend refused made $45k (107, 58% win); shared ideas sized alike. Review at 30 closed live trades."),
    dict(dec_id="2026-10-19|plan|snow_bcs|skip", ts="2026-10-19 08:40", kind="skip", position_id="d19_snow_1030_315_337p5_t15", sym="SNOW", dir="short",
         source="Testing 15", who="brad", rule_says="day plan 2026-10-19: 5 SNOW Oct30 315/337.5 bear calls at 09:58", decided="pulled; re-armed as sell-the-bounce (SNOW close >= 333.60 by Oct 30)", override=1,
         why="Four-Day Lookbook: SNOW washed out (-14.8%, 2nd pct); shorting single stocks at the washout close beat drift only 41-43% (bounce test 2026-10-19); Brad: 'Pull it, wait for bounce'"),
    dict(dec_id="2026-10-19|plan|intc_bcs|skip", ts="2026-10-19 08:40", kind="skip", position_id="d19_intc_1030_93_101_t15", sym="INTC", dir="short",
         source="Testing 15", who="brad", rule_says="day plan 2026-10-19: 15 INTC Oct30 93/101 bear calls at 09:58", decided="pulled; re-armed as sell-the-bounce (INTC close >= 95.60 within 10 sessions)", override=1,
         why="same washout-timing evidence (INTC own record leans the other way - kept falling after washouts); Brad: 'Pull it, wait for bounce'"),
    dict(dec_id="2026-10-19|plan|etn_4d|enter", ts="2026-10-19 08:40", kind="enter", position_id="d19_etn_4d", sym="ETN", dir="long",
         source="Four-Day Lookbook", who="brad", rule_says="new protocol (house practice: shadow first)", decided="ETN long $75k (full 6%), 3 sessions, stop -4.1% / target +5.0%, today's tranches", override=1,
         why="Four-Day Lookbook desk-ready (group BH-surviving + own record 75% vs 54% n24 + Blend 6.9%); Brad: 'Add to today's plan'"),
    dict(dec_id="2026-10-19|policy|sell_the_bounce", ts="2026-10-19 08:40", kind="override", position_id="", sym="BOOK", dir="short",
         source="Sell the Bounce", who="brad", rule_says="new protocol -> shadow first; house band sizes it 0 (median move 0.4-0.7% -> Kelly negative)",
         decided="desk now (sizing pending Brad's explicit Blend-0 override)", override=1,
         why="bounce test 2026-10-19: single stocks, short at a 50% retrace within 10 sessions of a 4-day washout: 57.7-58.7% of class-weeks beat drift at 5-10d (p<=0.0001) vs placebo 52-54%; Brad: 'Desk now'"),
    dict(dec_id="2026-10-18|policy|t15_bt_pause_lifted", ts="2026-10-18 17:30", kind="override", position_id="", sym="BOOK", dir="",
         source="Testing 15", who="brad", rule_says="bt_rules.PAUSED_FEEDS = Testing 15, Best Trades, STORM 50 (desk pause 2026-10-06; Testing 15 live 29% win n14, Best Trades 25% n12)",
         decided="pause LIFTED for Testing 15 + Best Trades (STORM 50 stays retired); Monday 2026-10-19 adds SNOW/ORCL/INTC bear call spreads, MPC bull put, IDXX long - each <= 0.75% NAV option risk / house band", override=1,
         why="Brad: 'lets lift the pause and put them into production' - same session that kept the pause hours earlier; structures from the fixed (defined-risk only) trade_types board"),
    dict(dec_id="2026-10-18|primary|trv|skip", ts="2026-10-18 16:00", kind="skip", position_id="", sym="TRV", dir="long",
         source="Daily Testing", who="brad", rule_says="Flash primary TRADE (asof 2026-10-16): TRV long, standard 4% NAV (Blend 3.75%)",
         decided="not traded Monday 2026-10-19 - left on the watch list", override=1,
         why="Brad chose 'Drop TRV' after the weekly-extremes screen: TRV's top-5% weeks were followed by an up week only 37% vs 57% normal (n41, p 0.007); last week's +5.6% likely its earnings reaction"),
    dict(dec_id="2026-10-18|policy|t15_pause_kept", ts="2026-10-18 16:00", kind="skip", position_id="", sym="BOOK", dir="",
         source="Testing 15", who="brad", rule_says="bt_rules.PAUSED_FEEDS = Testing 15, Best Trades, STORM 50 (desk pause 2026-10-06)",
         decided="pause KEPT: IDXX long, INTC short, HO=F long, XLF long (the clean one-per-cluster Testing 15 ideas) not planned; Monday = Flash primaries only (RB=F)", override=0,
         why="Brad chose 'Keep pause, Flash only' - Testing 15 live record 29% win on 14 booked trades, Best Trades 25% on 12"),
    dict(dec_id="2026-10-17|policy|house_band_tef", ts="2026-10-17 10:30", kind="override", position_id="", sym="BOOK", dir="",
         source="Risk Briefing", who="brad", rule_says="house band 3.5-7.5% NAV (Kelly clamp); TEF gross 3.0x, single asset 10% NAV, layer NAV bands",
         decided="house band skip <1% / 2 / 4 / 6%, cap 7%; gross margin-blended, 10% for single stocks levered, pairs/spreads/futures by margin, layer bands = risk sub-caps", override=1,
         why="Brad: 'lets go with your proposal on TEFs, and the current house band skip' - Risk Briefing evidence: size carried no information (stocks as sized +29k vs equal +76k)"),
    dict(dec_id="2026-10-16|eszb_d14_zb|reverse", ts="2026-10-16 22:35", kind="reverse", position_id="eszb_d14_zb", sym="ES/ZB", dir="long",
         source="Testing 15", who="brad", rule_says="exit_guard 1b per-leg margin ladder sold all 4 ZB (+5,406) and left the ES short alone",
         decided="ZB reinstated as though never sold (4 long @ 104.25); the pair now ladders as ONE unit (exit_guard 1c)", override=1,
         why="Brad: 'never close the zb portion; either both or none' -> chose Reinstate ZB (both)"),
    dict(dec_id="2026-10-12|d06_nky01_dec10_72000_80000_cs|exit|brad", ts="2026-10-12 07:59", kind="exit", position_id="d06_nky01_dec10_72000_80000_cs",
         sym="N225", dir="long", source="Desk Call", who="brad", rule_says="hold - L1 (-25%) not hit (-19%)", decided="sold 3 @ 1,289.14 = -5,786", override=1,
         why="Brad: 'we should now be stopped out of our Nikkei trade, if not, please price and remove entirely'"),
    dict(dec_id="2026-10-12|d01_zc_nov20_520_540_bcs|restate", ts="2026-10-12 09:10", kind="restate", position_id="d01_zc_nov20_520_540_bcs",
         sym="ZC", dir="short", source="Event Studies", who="brad", rule_says="ticket take-profit 1.60 closes all 14", decided="4 covered @ 0.81 (+463), 10 ride to expiry",
         override=1, why="Brad: 'it should have bought back 4 spreads and kept 10' - the trade was meant to ride to expiration"),
    dict(dec_id="2026-10-12|d01_zc_nov20_520_540_bcs|reverse", ts="2026-10-12 09:40", kind="reverse", position_id="d01_zc_nov20_520_540_bcs",
         sym="ZC", dir="short", source="Event Studies", who="brad", rule_says="tripwires TP ladder sells 10 @ 84% captured", decided="reversed as a system error; tripwires honours hold_to_expiry",
         override=1, why="Brad approved the reversal - keep it on to expiration"),
    dict(dec_id="2026-10-12|d12_itw_nov20_260_290_cs|rule_change", ts="2026-10-12 10:22", kind="override", position_id="d12_itw_long",
         sym="ITW", dir="long", source="Daily Testing", who="brad", rule_says="Daily Testing structure: Nov20 260/290 call spread", decided="6 spreads closed @ 10.10 (+108); 231 shares @ 266.64",
         override=1, why="Brad: 'adjust ITW into a stock trade for liquid purposes'; exit Oct 22 before earnings"),
    dict(dec_id="2026-10-12|DHI|skip", ts="2026-10-12 09:25", kind="skip", sym="DHI", dir="long", source="Daily Testing", who="rule",
         rule_says="Blend 0 (Kelly f -0.042)", decided="not traded", override=0, why="truth-test pass but the payoff is too small for Kelly"),
    dict(dec_id="2026-10-12|EW|skip", ts="2026-10-12 09:25", kind="skip", sym="EW", dir="long", source="Daily Testing", who="rule",
         rule_says="Blend 0 (Kelly f -0.139)", decided="not traded", override=0, why="truth-test pass but the payoff is too small for Kelly"),
    dict(dec_id="2026-10-13|iwfiwd_d02_iwf|exit|brad", ts="2026-10-13 09:44", kind="exit", position_id="iwfiwd_d02_iwf", sym="IWF/IWD", dir="long",
         source="Spread Lab", who="brad", rule_says="hold - pair horizon / ladder not reached", decided="both legs closed at the IBKR mid, -5,581", override=1,
         why="Brad: 'iwf/iwd should be exited fully at 9:44'"),
    dict(dec_id="2026-10-13|SI|skip", ts="2026-10-13 10:00", kind="skip", sym="SI=F", dir="short", source="Daily Testing", who="brad",
         rule_says="Blend 0 (Kelly f -1.36); 2 full contracts = 48% NAV", decided="scrapped before booking", override=0, why="Brad: 'scrap the trade'"),
    dict(dec_id="2026-10-13|d13_xle_nov20_67_72_cs|enter", ts="2026-10-13 15:44", kind="override", position_id="d13_xle_nov20_67_72_cs",
         sym="XLE", dir="long", source="Event Studies", who="brad", rule_says="Blend 0 (20 trigger days: 40% vs 62% base); options cap 0.75% NAV",
         decided="145 Nov20 67/72 call spreads @ 1.72 = $24,940 (2% NAV)", override=1,
         why="AQI-ES-2026-XLE-01: the only long that survives all four analog sets; Brad chose the ticket's 2% size knowing Blend 0",
         evidence={"win": 40, "base": 62, "n": 20, "fav_bucket": "12/12 up at <=12% stretch (one episode)"}),
    dict(dec_id="2026-10-13|d13_rbz6_long|enter", ts="2026-10-13 18:56", kind="override", position_id="d13_rbz6_long",
         sym="RB=F", dir="long", source="Daily Testing", who="brad", rule_says="Blend capped 7.5% NAV = $93,750; 1 ct = $131.7k (10.5%)",
         decided="1 RBZ6 @ 3.1354 on Globex", override=1, why="Brad: 'buy 1 RBZ6 tonight' - the primary energy bet, no micro RB exists",
         evidence={"win": 74.1, "base": 62, "n": 52, "neff": 51.5, "p": 0.043, "med": 7.76, "h": 21, "note": "all analogs in the 2026 energy regime"}),
    dict(dec_id="2026-10-13|HO=F|skip", ts="2026-10-13 18:50", kind="skip", sym="HO=F", dir="long", source="Daily Testing", who="rule",
         rule_says="same bet as RB=F (energy theme)", decided="not traded", override=0, why="one bet per correlated cluster"),
    dict(dec_id="2026-10-13|CL=F|skip", ts="2026-10-13 18:50", kind="skip", sym="CL=F", dir="long", source="Daily Testing", who="rule",
         rule_says="same bet as RB=F (corr 0.76, energy theme)", decided="not traded", override=0, why="one bet per correlated cluster"),
    dict(dec_id="2026-10-14|d12_amd_oct30_605_535_ps|hold", ts="2026-10-14 08:45", kind="override", position_id="d12_amd_oct30_605_535_ps",
         sym="AMD", dir="short", source="Daily Testing", who="brad", rule_says="Flash book check: CONFLICT - both primary feeds flipped AMD long (Oct 13)",
         decided="kept on; the 9:35 close (decided Oct 13) cancelled before it fired", override=1,
         why="Brad: 'lets keep the AMD put spread on' - reverses his Oct 13 'close the short put'; exits unchanged (time stop Oct 23, house ladder)"),
    dict(dec_id="2026-10-14|d14_qqq_cpi_long|enter", ts="2026-10-14 09:37", kind="override", position_id="d14_qqq_cpi_long",
         sym="QQQ", dir="long", source="Event Studies", who="brad", rule_says="Blend 0 (p* 0.61 on n 7, b 0.64); study enters at the gap-day OPEN",
         decided="QQQ long 7% NAV ($87,500; 2x the recommended 3.5% at Brad's call) in 5 tranches 09:44-11:39 at IBKR mids; stop -2%; exit Oct 15 close", override=1,
         why="Brad: 'lets buy the QQQ over the next 2 hours in the size u recommend' - AQI-ES-2026-QQQ-CPI-01 CPI gap-down relief (3/3 in band, 7/7 broader)",
         evidence={"in_band_n": 3, "in_band_med_d1": 2.05, "broader_n": 7, "broader_med_d1": 1.92, "all_cpi_up_d1": 73, "base_up_d1": 57}),
    dict(dec_id="2026-10-13|gldslv_d13_gld|enter", ts="2026-10-13 16:00", kind="override", position_id="gldslv_d13_gld",
         sym="GLD/SLV", dir="long", source="Spread Lab", who="brad", rule_says="no GLD/SLV signal in the desk feeds (no Blend); fills are never back-dated",
         decided="long GLD 164 @ 381.67 / short SLV 1,168 @ 53.49 (5% NAV per leg), BACK-DATED to the Oct 13 close", override=1,
         why="Brad: 'we should have purchased the GLD/SLV ratio on the close of trading yesterday given the breakout trade' - ratio 7.135 = new 20-day high; ratio ~7.44 (+4.2%) when booked",
         evidence={"ratio_close": 7.135, "high_20d_prior": 7.135, "high_65d": 7.255, "ratio_at_booking": 7.44}),
    dict(dec_id="2026-10-14|d14_qqq_cpi_long|exit|brad", ts="2026-10-14 16:00", kind="exit", position_id="d14_qqq_cpi_long", sym="QQQ", dir="long",
         source="Event Studies", who="brad", rule_says="brief time exit = Oct 15 close (D+1); -2% stop 723.73 not hit", decided="sold 119 @ 728.95 (Oct 14 close) = -807", override=1,
         why="Brad: 'make sure we exited the QQQ and SPY/RSP on the close' - back-dated to the Oct 14 official close at his instruction"),
    dict(dec_id="2026-10-14|spyrsp_d02_spy|exit|brad", ts="2026-10-14 16:00", kind="exit", position_id="spyrsp_d02_spy", sym="SPY/RSP", dir="long",
         source="Spread Lab", who="brad", rule_says="hold - pair ladder / horizon not reached", decided="closed both legs at the Oct 14 close = -3,324", override=1,
         why="Brad: 'make sure we exited the QQQ and SPY/RSP on the close' - back-dated to the Oct 14 official close at his instruction"),
    dict(dec_id="2026-10-14|eszb_d14_es|enter", ts="2026-10-14 16:00", kind="override", position_id="eszb_d14_es", sym="ES/ZB", dir="short",
         source="Testing 15", who="brad", rule_says="no ES/ZB signal (no Blend); fills are never back-dated",
         decided="short 1 ESZ6 @ 7770.75 / long 4 ZBZ6 @ 104.25 (64% NAV gross), back-dated to the Oct 14 close", override=1,
         why="Brad: 'short es/long zb at market close ... a; its an extension of the TLT/spy buy signal' - same view as tltspy_d28 at ~20x the size"),
    dict(dec_id="2026-10-15|DELL|skip", ts="2026-10-15 07:45", kind="skip", sym="DELL", dir="short", source="Query Machine", who="brad",
         rule_says="truth test FAILS (57% vs 34%, n7, p 0.24); Query Machine showed Blend 5.15% only via the 3.5% Kelly floor", decided="no trade", override=0,
         why="Brad: 'if it doesnt pass the test, then no trade' - Query Machine now shows no size / no trade ideas for untested leans"),
    dict(dec_id="2026-10-15|d15_dell_short|enter", ts="2026-10-15 09:32", kind="override", position_id="d15_dell_short", sym="DELL", dir="short",
         source="Query Machine", who="brad", rule_says="FAILS the truth test (n7, p 0.24) -> no trade, by Brad's own rule set the same morning",
         decided="short 200 DELL @ 507.93 (Oct 14 close, BACK-DATED - DELL was -4.5% pre-market when decided) + sold 2 Nov6 470 puts @ 30.85 (09:32 IBKR mid); stop close > 560; out Nov 6", override=1,
         why="Brad: 'we are selling 200 shares short and selling the $470 strike put at todays open with a November 6 expiry' - chose the live open over the back-dated close after the hindsight flag"),
    dict(dec_id="2026-10-20|d20_amgn_long|enter", ts="2026-10-20 16:00", kind="enter", position_id="d20_amgn_long", sym="AMGN", dir="long",
         source="Daily Testing", who="rule+brad", rule_says="passes (+31 pts, p 0.019); house band full tier 6% NAV ($75k, ~171 sh); 7% hard cap",
         decided="long 200 AMGN @ 438.94 (Oct 20 close, back-dated) = 7.02% NAV; time exit Nov 2 close (earnings Nov 3)", override=1,
         why="Brad: 'add a straight long of 300 shares of AMGN on the market close yesterday per our daily study' then '200 shares' after the 7% cap flag"),
    dict(dec_id="2026-11-16|SPY|skip", ts="2026-11-16 22:20", kind="skip", sym="SPY", dir="short", source="Query Machine", who="brad",
         rule_says="inside_run fired today (Nov 5 -4.41% day, 6 sessions inside its range, Nov 16 -1.91% close inside) - first and only occurrence since 1993, so no history: the house test cannot pass",
         decided="no trade; keep the definition tight (no loosened or pooled version)", override=0,
         why="Brad: 'no, keep it tight from the big sell day 7 sessions ago'"),
]


def manual(c):
    for r in MANUAL: upsert(c, dict(r, origin="manual"), keep_manual=False)
    return len(MANUAL)


# ── 3. primary log + skips ─────────────────────────────────────────────────────────────────────────────────────────────
def primary_and_skips(c):
    m = load(ROOT / "candidates" / "flash_meta.json", {}) or {}
    a = str(m.get("primary_asof") or "")[:10]
    for r in m.get("primary") or []:
        c.execute("INSERT OR REPLACE INTO primary_log VALUES(?,?,?,?,?,?,?)", (a, r["sym"], r["dir"], r["tier"], r.get("src"), r.get("blend"),
                                                                             datetime.now().strftime("%Y-%m-%d %H:%M")))
    P = load(D / "option_positions.json", []) or []
    opened = {}
    for p in P:
        t = str(p.get("ticker") or "").upper(); t = "RB=F" if t.startswith("RB") and p.get("asset_class") == "future" else t
        opened.setdefault(t, []).append(str(p.get("open_dt") or "")[:10])
    import numpy as np
    today = date.today().isoformat(); n = 0
    c.execute("DELETE FROM decisions WHERE kind='skip' AND origin='sweep' AND substr(ts,1,10) >= ?",
              (str(np.busday_offset(np.datetime64(today), -1, roll="backward")),))     # not yet past its next session
    for asof, sym, d_, tier, src, bl in c.execute("SELECT asof, sym, dir, tier, src, blend FROM primary_log WHERE tier='trade'").fetchall():
        if str(np.busday_offset(np.datetime64(asof), 1, roll="forward")) >= today: continue   # its next session must have CLOSED
        if LIVE and asof < GO_LIVE: continue                                                   # demo-era primaries vs the live book: not a skip
        if any(o >= asof for o in opened.get(sym.upper(), [])): continue
        dec = f"{asof}|{sym}|skip"
        if c.execute("SELECT 1 FROM decisions WHERE dec_id=?", (dec,)).fetchone(): continue
        upsert(c, dict(dec_id=dec, ts=asof, kind="skip", sym=sym, dir=d_, source=src, who="brad", rule_says=f"Flash primary TRADE (Blend {bl})",
                       decided="not taken", override=1, why="primary trade not opened by the next session", origin="sweep"))
        n += 1
    return n


# ── 4. outcomes ────────────────────────────────────────────────────────────────────────────────────────────────────────
def outcomes(c):
    P = {p["id"]: p for p in load(D / "option_positions.json", []) or []}
    O = load(D / "order_log.json", []) or []
    H = (load(D / "pnl_history.json", {}) or {}).get("trades", {})
    n = 0
    for dec_id, pid, ts in c.execute("SELECT dec_id, position_id, ts FROM decisions WHERE kind IN ('enter','override') AND position_id IS NOT NULL").fetchall():
        p = P.get(pid)
        if not p or not p.get("closed"): continue
        rows = [o for o in O if o.get("id") == pid]
        cap = sum(abs(o.get("usd") or 0) for o in rows if o.get("realized") in (None, 0) and o.get("action") in OPEN_ACTIONS) or None
        rl = float(p.get("realized") or 0)
        exits = sorted({re.sub(r"\s+", " ", str(o.get("detail") or ""))[:60] for o in rows if o.get("realized") not in (None,)})[:4]
        last = max((str(o.get("ts"))[:10] for o in rows), default=None)
        s = (H.get(pid) or {}).get("summary") or {}
        best = s.get("best"); worst = s.get("worst")
        try: days = (date.fromisoformat(last) - date.fromisoformat(str(p.get("open_dt"))[:10])).days if last else None
        except Exception: days = None
        out = {"realized": round(rl), "capital": round(cap) if cap else None, "ret_pct": round(rl / cap * 100, 2) if cap else None,
               "win": rl > 0, "days": days, "closed": last, "best": best, "worst": worst,
               "capture_pct": round(rl / best * 100, 1) if best and best > 0 else None, "exits": exits}
        c.execute("UPDATE decisions SET outcome=?, updated=? WHERE dec_id=?", (J(out), datetime.now().strftime("%Y-%m-%d %H:%M"), dec_id))
        n += 1
    return n


def main():
    c = db()
    s = sweep(c); m = manual(c); k = primary_and_skips(c); o = outcomes(c)
    c.commit()
    tot = c.execute("SELECT COUNT(*), SUM(override), SUM(outcome IS NOT NULL) FROM decisions").fetchone()
    print(f"decisions: {tot[0]} rows ({tot[1]} overrides, {tot[2]} with outcomes) | swept {s}, manual {m}, new skips {k}, outcomes {o}")
    if "--show" in sys.argv:
        for r in c.execute("SELECT ts, kind, who, sym, decided, override FROM decisions ORDER BY ts DESC LIMIT 40"): print(r)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
