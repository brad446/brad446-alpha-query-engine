# AGENTS.md

Coding-agent map for this repo. Domain rules, vehicles, and history stay in [CLAUDE.md](CLAUDE.md). Do not copy them here.

## Map

| | |
|---|---|
| Architecture | `CLAUDE.md`, `vehicle.py` (LIVE vs frozen DEMO), `web/_worker.js`, `web/desk_gate.js` |
| Calculations | `tw_model.py` (truth test, Brier size), `study_stats.py`, `dist_score.py` (report-only CRPS and PIT), `book_numbers.py` (the only headline P&L), `pm_margin.py`, `regime_gate.py` (MA-stretch sizing overlay, default OFF), `allocation/engine.py` |
| Pipelines | `run_daily.bat`, `morning_refresh.ps1`, `hourly_update.ps1` (research), `pnl15.ps1` (live P&L and the terminal), `integrity_check.py` (desk schedule; reads the live book, so the fast command leaves it alone) |
| Tests | `tests_study_stats.py`, `tests_dist_score.py`, `tests_referee_diag.py`, `tests_idea_outcomes.py`, `tests_pm_margin.py`, `tests_regime_gate.py`, `tests_order_stage.py`, `tests_ibkr_compare.py`, `tests_flash_public.py`, `tests_advisor_format.py`, `tests_advisor_idea_lab.py`, `tests_advisor_editorial.py`, `tests_desk_gate.mjs`, `allocation/tests/test_policy.py`, `harness/test_core.py`, `harness/test_loop.py` |
| Verify | `python harness/verify.py` (`scripts/verify.sh` on Unix). Same command in `.github/workflows/verify.yml`. |
| Loop state | `.harness/state.json` (gitignored). Machine: `harness/state.py`. File graph: `harness/map.json`. |

The verify command fails if a path in `harness/map.json` is missing or dropped from this page.

## Task contract

Write this before any non-trivial change. On multi-step work, put the same fields in `.harness/state.json`:

- `goal` — the change, in one sentence
- `inputs` — files, fixtures, and commands you will read
- `output` — files you will change, and nothing else
- `constraints` — the hard boundaries below, plus any task-specific limits
- `done_when` — the verify command, or the named check, that must pass

## Verification loop

1. Write or name a failing check first (`harness/verify.py`, or an existing `tests_*.py` / `tests_desk_gate.mjs`).
2. Change code only to make that check pass. Re-run it. "Looks good" is not evidence.
3. On failure, report `EXPECTED` vs `SAW` (`harness.state.format_failure`). Do not paraphrase the miss away.
4. Multi-step work: append each dead end with `python harness/state.py dead "<what>" "<why>"`.
5. Stall exit: stop and escalate on the **same error twice**, or after **3 attempts**. `harness/state.py` exits 2 when either rule trips and will not record another try.

```bash
python harness/state.py fail <check> "<expected>" "<saw>"
python harness/state.py ok <check>
```

## Hard boundaries

Safe without asking: edit and read code, docs, and tests; run `python harness/verify.py`; inspect git history.

Stop and get a human yes before:

- **Deploy** — research site, trading terminal, or analog map. This harness does not deploy.
- **Live trading or brokerage** — TWS, `placeOrder`, transmitting an order (paper or live), or unfreezing `DEMO_FROZEN`.
- **Schema or data migration** — ledgers under `live/`, `web/data`, or `ledger/`, statement imports, or deleting data.
- **Secrets** — `.env`, `.dev.vars`, `clients.local.json`, `live/.flex*`, or credentials.

`order_stage.py` stays paper-only and untransmitted. Do not add a live switch.

## Verify

```bash
python harness/verify.py
```

Offline. No TWS, no network calls, no writes to `live/` or `web/data`. Imports for the margin and order-stage tests are in `requirements-verify.txt` (not a deploy set).
