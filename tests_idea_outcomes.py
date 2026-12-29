"""Append-only forward outcome log. Uses a temporary database, never ledger/ideas.db.

    python tests_idea_outcomes.py
"""
import sqlite3
import sys
import tempfile
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import idea_ledger as L


def _db():
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    L.DB = Path(tmp.name)
    return L.db()


def _idea(c, idea_id, asof, horizon=5, win=70.0, direction="long"):
    c.execute(
        "INSERT INTO ideas VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (idea_id, asof, "2026-12-29 12:00", "Test", "test", "AAA", "AAA", direction,
         horizon, win, 50.0, 20.0, 1.0, 10.0, "sig", "{}"))
    c.commit()


def test_append_is_ignored_the_second_time_and_does_not_rewrite():
    c = _db()
    assert L.append_outcome(c, "a1", 5, 2.5, claimed_win=70.0, entry_date="2026-12-01", exit_date="2026-12-08") == 1
    assert L.append_outcome(c, "a1", 5, -9.0, claimed_win=10.0) == 0
    row = c.execute("SELECT realized_ret, hit, claimed_win, vs_claimed FROM outcome_log WHERE idea_id='a1'").fetchone()
    assert row[0] == 2.5 and row[1] == 1 and row[2] == 70.0
    assert abs(row[3] - (100.0 - 70.0)) < 1e-9
    c.close()


def test_forward_log_skips_ideas_from_before_the_start_date():
    c = _db()
    _idea(c, "old", "2026-10-09", horizon=5, win=75.0)
    _idea(c, "new", "2026-12-29", horizon=2, win=60.0)
    idx = pd.bdate_range("2026-12-29", periods=6)
    px = {"AAA": pd.Series([100.0, 101.0, 102.0, 99.0, 103.0, 104.0], index=idx)}
    done, unpriced, start = L.log_forward(c, prices=px, today="2026-12-29")
    assert start == "2026-12-29"
    assert done == 1 and unpriced == 0
    ids = [r[0] for r in c.execute("SELECT idea_id FROM outcome_log")]
    assert ids == ["new"]
    # the historical outcomes table is untouched
    assert c.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0] == 0
    hit, claimed, vs = c.execute("SELECT hit, claimed_win, vs_claimed FROM outcome_log WHERE idea_id='new'").fetchone()
    assert hit == 1 and claimed == 60.0 and abs(vs - 40.0) < 1e-9
    c.close()


def test_an_unfinished_horizon_is_not_filled_in():
    c = _db()
    _idea(c, "young", "2026-12-29", horizon=10, win=55.0)
    idx = pd.bdate_range("2026-12-29", periods=3)
    px = {"AAA": pd.Series([100.0, 101.0, 102.0], index=idx)}
    done, unpriced, _start = L.log_forward(c, prices=px, today="2026-12-29")
    assert done == 0
    assert c.execute("SELECT COUNT(*) FROM outcome_log").fetchone()[0] == 0
    c.close()


def test_forward_start_is_written_once():
    c = _db()
    assert L.forward_start(c, today="2026-12-29") == "2026-12-29"
    assert L.forward_start(c, today="2027-01-15") == "2026-12-29"
    c.close()


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for fn in fns:
        try:
            fn()
            print(f"ok  {fn.__name__}")
        except Exception:
            failed += 1
            import traceback
            print(f"FAIL {fn.__name__}")
            traceback.print_exc()
    if failed:
        sys.exit(1)
    print(f"{len(fns)} passed")
