# Trade allocation (AlphaQuery Trade Allocation Policy)

Code for the Firm's *Trade Allocation Policy* (Compliance Manual component; source: `AlphaQuery Trade Allocation Policy.docx`,
brought in 2026-10-02). Every transaction is allocated by this engine once client accounts go live. Until then it runs in
**SHADOW mode**: the desk's real fills are replayed against a **TEST** account register (`config/accounts.json`, `mode: TEST`).

| File | What it does |
|---|---|
| `engine.py` | The policy as pure functions: futures full fill (s4), no-reduced-denomination rotation (s4), small partial and partial fills (s5), securities blocks (s6), proprietary accounts last in partial fills (s7), average price for every account (s4/s6) |
| `run.py` | Books an allocation: worksheet (JSON + CSV) in `records/YYYY-MM/`, rotation state (`state.json`), drift ledger (`drift_ledger.json`), exception and error logs (s9). `--shadow` replays the desk |
| `review.py` | The CCO's monthly review (s10). It recomputes every record from its stored inputs (s2, "verifiable after the fact"), checks conservation, one price per order, whole units, clients-first in partials, and within-one-unit of pro rata. It reports fairness by account and market, plus the month-end drift true-up (s4). Output goes to `reviews/YYYY-MM.{json,md}` |
| `config/policy.json` | Policy parameters. Bracketed values (`[date]`, `[FCM]`, `[vendor]`, `$[250,000]`) are still to be completed |
| `config/schedule_a.json` | Schedule A: market → allocation unit (micro or mini), ratio, and whether a reduced denomination exists. The policy's own examples are marked; the rest are DRAFT proposals |
| `config/accounts.json` | Account register: sequence number (never changes), trading level (futures basis), NLV (securities basis), proprietary flag, opened date, flows (additions and withdrawals by settle date) |
| `tests/test_policy.py` | One test per rule: `python -m unittest discover -s allocation/tests -t .` |

## Commands
- Run the shadow replay for a day: `python -m allocation.run --shadow --date 2026-10-02`. It is idempotent, and days must be booked in chronological order because rotation state depends on order.
- Allocate one order by hand: `python -m allocation.run --order '{"sleeve":"futures","market":"ES","side":"buy","desired":20,"fills":[[12,7740.5],[8,7741]],"date":"2026-10-02"}'`
- Run the monthly review: `python -m allocation.review --month 2026-10`
- Log an exception: `python -m allocation.run --exception "reason" --accounts 2,3 --approved-by "<CCO>"`. This needs the CCO's advance written approval (s9).
- Log an error: `python -m allocation.run --error "..." --accounts 3 --correction "made whole by ..."`

## How shadow mode sizes a block
The desk book is the proprietary account (`AQI-PROP`, trading level = the $1.25M desk NAV). Every account takes the same fraction of
its own trading level or NLV:
- **Futures:** block units = desk contracts × Schedule A ratio × total trading level ÷ desk NAV, in allocation units.
- **Securities:** block shares = desk shares × total NLV ÷ desk NAV. Option contracts on securities are allocated the same way, in whole contracts.

The desk's two-leg futures spreads and futures options are **skipped** in shadow mode; live, each leg is its own bunched order.

## Open questions: interpretations that need CCO sign-off before go-live
1. **Rounding band .4–.6 ("left unadjusted").** Implemented as: the account receives the whole-unit part, and the fraction (target −
   allocated) is posted to `drift_ledger.json`. Residual units go to accounts that are not yet full, lowest sequence first. At month
   end the review proposes a true-up for any account carrying |drift| ≥ 0.5 unit. *Is that the intended meaning?*
2. **One unit per $[250,000] of trading level (bracketed).** Used as the minimum-account calibration. Shadow sizing scales the desk's
   position by trading level; a $250k account receives a unit only when its pro-rata share rounds to one.
3. **Schedule A.** Only ES/MES, VX/VXM, CL/MCL and GC/MGC come from the policy. The rest (NQ, RTY, SI, HG, NG, grains, FDAX, 6E, CAC,
   and the no-micro markets: HO, RB, BZ, Treasuries, Bund/Buxl, Gilt) are proposals.
4. **Small partial fill.** The text says each account in sequence takes "the full number of contracts appropriate for that account",
   so one account can absorb a whole small fill. Implemented literally; rotation spreads this over time.
5. **Partial-fill residuals (s5)** go lowest → highest sequence with **no rotation** (as written). Securities residuals rotate (s6).
   The review's fairness table will show whether the static order favours low sequence numbers.
6. **Proprietary accounts in full fills** sit in the same pro-rata and residual rotation as clients (s7 bars priority, not
   participation). Clients-first is enforced only in partial fills, as written.
7. **No average price (VX, s4).** This needs the trade-accounting vendor's algorithm. The engine records the fills' VWAP and flags it.
8. **Options on futures, futures spreads and multi-leg option orders** are not addressed by the policy text. Each leg is allocated as
   its own bunched or block order. Confirm.
9. **Retention (s10).** Records are in this git repository, which is local only. Five-year retention needs an offsite copy.
