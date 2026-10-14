# Decision records + per-node scorecard (DRAFT, 2026-10-14)

Brad 2026-10-14, after the Coatue "decision function" notes: build the North Star before adding any LLM step.
A hedge fund is f(external context, internal context) -> (what, size, when). AQI already runs most of f in code;
what is missing is (1) a record of every decision with the context it was made in, and (2) a score for every node
of the function, so each knob change can be judged instead of "fidgeting around".

Code only. No new page (6-week freeze): records live in the ledger, the scorecard renders in the Flash Report's
section 5 ("Are our procedures working?") and the Research Cockpit.

---

## 1. Decision record

One row per DECISION, not per fill. A decision = Brad or a rule choosing to enter, size, change, override, exit,
skip, or reverse. Stored in `ledger/decisions.db` (SQLite, git-tracked with -f like ideas.db; NOT in web/ - it holds
the reasons behind desk trades).

```
decisions(
  dec_id        TEXT PK      -- 'D2026-10-13-XLE-ENTER'
  ts            TEXT         -- when decided (ET)
  kind          TEXT         -- enter | size | exit | skip | override | reverse | restate | rule_change
  position_id   TEXT         -- option_positions.json id (NULL for skip / rule_change)
  sym, dir      TEXT
  source        TEXT         -- feed / protocol (Daily Testing, Range-Close, Event Study ticket, Desk call ...)
  idea_id       TEXT         -- ideas.db link when the decision came from a logged idea
  who           TEXT         -- runner: rule | brad | claude | rule+brad
  rule_says     TEXT         -- what the house rules alone would have done ('Blend 0 -> no trade', 'TP ladder sells 10')
  decided       TEXT         -- what was actually done
  override      INTEGER      -- 1 when decided != rule_says
  why           TEXT         -- one or two sentences, Brad's words where he gave them
  evidence      TEXT (JSON)  -- win, base, edge, n, neff, p, median, horizon, Blend/Kelly/Brier at decision time
  ext_context   TEXT (JSON)  -- price, IV, earnings/macro in window, regime theme, news flag (later: context agent)
  int_context   TEXT (JSON)  -- book exposure it adds to / conflicts with, NAV %, margin, open correlated positions
  plan          TEXT (JSON)  -- structure, size, entry rule, exits (target / stop / time), tranches
  counterfactual TEXT (JSON) -- what to score it against (see 3)
  outcome       TEXT (JSON)  -- filled later: realized P&L, R multiple, MAE/MFE, days held, exit reason
)
```

### How rows get written
- **Automatic (code):** every day-plan / night-plan leg at its first fill, every close_* script, every exit_guard / tripwires /
  ladder / time_rung exit, every reversal or restatement (the scripts that already write audit files). Evidence and plan come
  from the plan JSON and the position note; rule_says is computed by the same rule the script enforces.
- **Brad decisions in chat:** Claude writes the row in the same step that books the trade (why = Brad's words).
- **Skips count:** a primary TRADE on the Flash Report that is not taken by the next session = a `skip` row (so the
  "should have taken it" score exists).

### This week's decisions, as records (the backfill)

| dec_id | kind | who | rule said | decided | override | why (short) |
|---|---|---|---|---|---|---|
| D10-12-NKY-EXIT | exit | brad | L1 (-25%) not hit, hold | sold 3 @ 1,289.14, -$5,786 | 1 | Brad: remove entirely |
| D10-12-ZC-HOLD | restate+rule_change | brad | ticket TP closed all 14 | 4 covered @ 0.81, 10 ride to expiry | 1 | Brad: meant to ride to expiration |
| D10-12-ZC-REVERSE | reverse | brad | tripwires TP ladder sold 10 | reversed (system error), flag added | 1 | ladder ignored hold flag |
| D10-12-AMD-ENTER | enter | rule+brad | Blend 5.5% -> cap 0.75% | 3 Oct30 605/535 ps @ 25.19 | 0 | Daily Testing weighted, +15 pts, p 0.07 |
| D10-12-ITW-ENTER | enter | rule+brad | Blend 4.95% -> spread | spread -> stock 231 sh @ 266.64 | 1 | Brad: stock for liquidity; exit Oct 22 pre-earnings |
| D10-12-DHI/EW-SKIP | skip | rule | Blend 0 | not traded | 0 | Kelly f < 0 |
| D10-13-IWFIWD-EXIT | exit | brad | pair horizon not reached | closed both legs, -$5,581 | 1 | Brad: exit fully at 9:44 |
| D10-13-SI-SKIP | skip | brad | Blend 0 | scrapped before booking | 0 | Brad: scrap |
| D10-13-XLE-ENTER | override | brad | Blend 0 (trigger set 40% vs 62%) | 145 Nov20 67/72 cs @ 1.72, 2% NAV | 1 | ticket structure survives every analog |
| D10-13-RB-ENTER | override | brad | Blend 7.5% cap; 1 ct = 10.5% NAV | 1 RBZ6 @ 3.1354 | 1 | primary energy bet, no micro exists |
| D10-13-HO/CL-SKIP | skip | rule | same bet as RB | not traded | 0 | correlation cluster |
| D10-13-AMD-EXIT | exit | brad | time stop Oct 23 | close at 9:35 Oct 14 | 1 | both primary feeds flipped AMD long |

## 2. The decision function's nodes and their runners

| # | Node | Runner today | Output |
|---|---|---|---|
| N1 | Ingest (prices, chains, calendar, book) | code | data |
| N2 | Data gate | code | clean / degraded |
| N3 | Idea generation (Daily Testing, Range-Close, others) | code + stats | ideas (ideas.db) |
| N4 | Filter (truth test, Blend > 0, earnings, conflicts, data suspect, cluster) | code | TRADE / WATCH |
| N5 | Sizing (Kelly + Brier Blend, caps) | code | size |
| N6 | Structure (stock / spread / future, strikes, expiry) | code + Brad | plan |
| N7 | Approval / override | Brad | go / no / change |
| N8 | Execution (tranches, IBKR mid) | code | fills |
| N9 | Exits (ladders, ratchet, brief exits, time rung) | code | exits |
| N10 | Post-mortem | (missing) | decision record outcome |

Later candidates for an LLM runner (only once their node has a score): a CONTEXT CHECK between N4 and N7 (news / filings /
corporate actions per TRADE -> clear / flag / block) and an AUDIT after N8-N9 (every fill, mark and exit checked against its
own rule before the 7am push).

## 3. Per-node scorecard (the North Star)

Each node is scored against a counterfactual that does NOT use that node, so a knob change shows up as a number.

| Node | Score | Counterfactual | Source |
|---|---|---|---|
| N3 ideas | claimed win vs realized hit at own horizon; mean favourable return | the name's own base rate | ideas.db (exists) |
| N4 filter | realized hit + return of TRADE tier vs WATCH tier vs all primary ideas | "take every primary idea" | ideas.db + flash_meta history |
| N4 cluster rule | leader vs the members it demoted | equal-weight the cluster | ideas.db |
| N5 sizing | P&L of the Blend sizes vs the same trades at equal size; max drawdown | equal size | decisions + positions |
| N6 structure | option structure P&L vs the underlying's move over the same window | stock at the same risk | positions + rc_hist |
| N7 overrides | override decisions' P&L vs what rule_says would have produced | the rule | decisions |
| N8 execution | fill vs IBKR mid at decision time (bp) and vs close of the signal day | signal-day close | order_log + marks |
| N9 exits | realized vs MFE (capture %) and vs holding to the time exit | hold to horizon | pnl_history + rc_hist |
| N2 data gate | outcomes on degraded days vs clean days; data-error incidents per week | clean days | integrity + decisions |

Rules for the scorecard
- Every number shows its n. Below 10 decisions a node shows "too few" - no verdict.
- Scores are by decision, not by day; overlapping decisions are not independent and say so.
- The scorecard never changes a rule by itself. A node that lags its counterfactual for 30+ decisions is FLAGGED for Brad.

## 4. Build plan (if approved)

1. `decisions.py` - schema, `record()` helper, and the backfill above from order_log / positions / audit files.
2. Hook `record()` into: deploy_kelly_tranche (first fill per leg), close_opt_now / close_at / close_opt_at, exit_guard,
   tripwires, ladder_exec, time_rung, and the reversal / restatement scripts. Plus a nightly `skip` sweep of yesterday's
   primary TRADEs not taken.
3. `scorecard.py` (nightly, after idea_ledger) -> ledger/scorecard.json -> Flash Report section 5 + Cockpit.
4. Outcome filler: closes each decision's outcome when its position closes (P&L, R, MAE/MFE, days, exit reason).

No LLM in any of these steps. Nothing here places or changes a trade.
