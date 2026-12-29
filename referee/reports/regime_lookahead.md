# Look-ahead in the regime windows

Report only. The windows in `regimes.py` and the theme starts in `regime_blend.py` were not rewritten.

## What is dated with hindsight

`regimes.py` (Brad 2026-12-05, "consecutive, confirmed") cuts history at turns that were named after those turns were visible:

- 2023-10-30, the session after the October 2023 low
- 2024-11-05, election day
- 2025-03-01, the tariff window
- 2025-12-01 and 2026-03-01, later rotation and war windows
- 2026-07-01, the open "Situational Awareness" window

`regime_blend.py` starts energy and rates on 2026-03-01 and memory and semis on 2025-08-01. Those starts were chosen because the names had already moved: the file itself cites refiners at 82-93% and memory reversals at 88-100% inside the window that was then adopted.

## How the honest check uses them

`study_stats.py` calls an edge only when every regime with at least 10 episodes agrees in sign, the holdout agrees, and the Benjamini-Hochberg q is at most 0.20. A window that begins the day after a low puts the rebound inside that regime. A mean-reversion rule then gets a confirming vote from a stretch that was selected because the rebound was already known. A rule that failed inside a hindsight window can also be vetoed by a slice that would not have existed on the day the rule was written.

The Referee does not use these windows. Its split is fixed at 2015-01-01, and the four leads in this review were graded on that split.

## How large the bias can be

This is a bound, not a re-score of every study.

A 21-session hold that starts on 2023-10-30 owns the first month of the rebound. On a broad index that month was several percent. Moving the cut by even 10 sessions, to a date that could have been named in real time, moves that month into the previous regime and can flip which regimes clear the 5-point bar. The "every regime with 10+ episodes agrees" rule is sensitive to exactly that flip: one reassigned cluster of 10 episodes is enough to turn "holds" into "not robust", or the reverse.

The theme blend is more direct. Lambda = n_regime / (n_regime + 10), and the regime sample is the one whose hit rate was already observed when the start date was picked. If the in-regime hit rate is 90% and the all-history rate is 55%, a handful of regime events pulls the blended rate up by several points before any new data arrives. That lift is the selection, not a forecast.

Nothing in this note changes a gate. The windows stay as written until Bradley replaces them with starts that were fixed before the outcomes inside them were known.
