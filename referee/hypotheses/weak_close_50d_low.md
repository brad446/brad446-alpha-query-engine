# Pre-registration: new 50-day low, weak close (Brad 2026-11-17: "yes run the 50 day low weak close study")

Written and committed BEFORE any result on the test data. Status: SEEN idea. It was found by looking, as the
"noreverse" control of range_reversal50.py on the Range-Close universe (+4.0 pts at 5 sessions, +3.0 at 10, both sides pooled).
That universe is therefore NOT evidence. The only evidence is the FRESH universe below, which has not been looked at.

## Trigger (exactly the control as it was seen)
- LONG: today's low < every low of the prior 50 sessions AND close in the bottom 10% of the day's range. Close sign not required.
- SHORT (mirror, tested separately): today's high > every high of the prior 50 sessions AND close in the top 10% of the range.
- Excluded: zero-range days; a >50% one-day move in the last 63 sessions (data suspect).
- Episodes: same name + side within 10 sessions of the episode start counts once.
- Entry = the trigger close. Horizons 5 (PRIMARY), 10, 21 sessions.

## Data
- FRESH universe (the test): the top-400 earnings universe names NOT in the Range-Close universe (165 names, many ADRs) plus
  theme_reversals names outside both. Yahoo daily OHLC (auto-adjusted), 2010-01-01 to the last close, fetched fresh.
- SEEN universe (Range-Close 324): reported for comparison only.
- Survivorship: both lists are today's large caps applied backwards (flatters longs). Stated, not corrected.

## Tests (FRESH universe, LONG side primary)
- K1 pooled hit-rate edge at 5 sessions vs each name's own base (same period), one observation per calendar week, t-test.
- K2 same-week placebo: for every event, a random OTHER name on the SAME date (200 draws). Tests whether the edge is the name
  or just the market bouncing that week.
- K3 the weak close matters: vs every new 50-day low regardless of close (same name, same episode rule).
- K4 market-adjusted: the trigger name's 5-session return minus SPY's over the same sessions, median and hit vs 0.
- K5 stability: since 2023-10-30 vs before; stocks vs ADRs; each calendar year's sign.

## Kill rule (any one kills the LONG side)
- K1 edge < +3 pts or p >= 0.10
- K1 edge minus the K2 same-week placebo median < +2 pts (it is the market, not the name)
- K1 edge minus K3 < +2 pts (the weak close adds nothing over any 50-day low)
- Since 2023-10-30 edge <= 0
The SHORT side is judged by the same rule, separately; the two are never pooled into one pass.

## If it survives
Trade ideas = today's triggers in BOTH universes, each passing its own house test (tw_model time-weighted, edge >= 5 pts,
p < 0.10, at the 5-session horizon only - no best-of-three), Brier size > 0, no earnings in the hold, not against the book.
If it is killed: CSV for the idea ledger only, zero size.
