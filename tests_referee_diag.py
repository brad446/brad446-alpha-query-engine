"""Referee condition and seen-rule checks. No network, no ledger writes.

    python tests_referee_diag.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import research_referee as R


def _frame(closes, highs=None):
    idx = pd.bdate_range("2020-01-01", periods=len(closes))
    c = np.asarray(closes, float)
    h = c if highs is None else np.asarray(highs, float)
    return pd.DataFrame({"Open": c, "High": h, "Low": c, "Close": c}, index=idx)


def test_off_high_uses_only_the_window_known_at_the_close():
    # 25 sessions at 100, then a close 8% under the high. A later crash must not change the flag.
    closes = [100.0] * 25 + [92.0]
    highs = [100.0] * 26
    df = _frame(closes, highs)
    m = R.cond_mask(df, {"kind": "off_high", "n": 25, "pct": 7})
    assert bool(m[-1])
    later = _frame(closes + [50.0], highs + [50.0])
    m2 = R.cond_mask(later, {"kind": "off_high", "n": 25, "pct": 7})
    assert bool(m2[25]) == bool(m[25])
    # 6% off the high does not meet a 7% rule
    shallow = _frame([100.0] * 25 + [94.0], [100.0] * 26)
    assert not bool(R.cond_mask(shallow, {"kind": "off_high", "n": 25, "pct": 7})[-1])


def test_not_new_high_is_the_complement_of_new_high_once_warm():
    closes = [100.0] * 10 + [101.0] + [100.5]
    df = _frame(closes)
    hi = R.cond_mask(df, {"kind": "new_high", "n": 5})
    no = R.cond_mask(df, {"kind": "not_new_high", "n": 5})
    # after the window is warm, exactly one of the two is true
    for i in range(6, len(closes)):
        assert bool(hi[i]) != bool(no[i])
    assert bool(hi[10]) and not bool(no[10])


def test_ma_snap_requires_a_prior_freeze_and_ignores_the_future():
    # Build a path that sits on its average, drops 8% under a 5-day average, then reclaims +4%.
    closes = [100.0] * 20
    closes += [92.0, 91.0, 90.0]          # freeze
    closes += [100.0, 108.0]              # reclaim
    df = _frame(closes)
    spec = {"kind": "ma_snap", "n": 5, "freeze": 6, "breakout": 3, "within": 10}
    m = R.cond_mask(df, spec)
    assert m.any()
    first = int(np.where(m)[0][0])
    later = _frame(closes + [70.0, 70.0])
    m2 = R.cond_mask(later, spec)
    assert bool(m2[first]) == bool(m[first])
    # a reclaim with no prior freeze does not fire
    calm = _frame([100.0] * 20 + [104.0, 105.0])
    assert not R.cond_mask(calm, spec).any()


def test_cross_series_condition_aligns_by_date_and_does_not_look_ahead():
    trade = _frame([100.0] * 30)
    other_closes = [100.0] * 25 + [90.0] + [100.0] * 4
    other = _frame(other_closes, [100.0] * 30)
    spec = {"conditions": [{"kind": "off_high", "n": 25, "pct": 7, "on": "OTH"}]}
    sig = R.signal_mask(trade, spec, {"OTH": other})
    assert bool(sig[25])
    assert not bool(sig[24])
    # shifting the other series' future cannot change an earlier aligned flag
    other2 = _frame(other_closes + [10.0], [100.0] * 31)
    sig2 = R.signal_mask(trade, spec, {"OTH": other2})
    assert list(sig) == list(sig2)


def test_seen_ideas_cannot_promote_and_spend_no_budget():
    # The decision branch is the referee's: seen -> SEEN-PASS / SEEN-FAIL, alpha left empty.
    src = (HERE / "research_referee.py").read_text(encoding="utf-8")
    assert 'verdict = "SEEN-PASS" if ok_shape and o["p"] < ALPHA else "SEEN-FAIL"' in src
    assert "alpha = None; disc = 0" in src
    assert "feed" in src and 's.get("feed") is False' in src


def test_single_ticker_and_ratio_universes_resolve():
    assert R.universe("^NDX") == (["^NDX"], False)
    assert R.universe("XLG/IJR") == (["XLG/IJR"], False)
    need, tick, surv = R.needed_tickers({
        "universe": "SPY",
        "conditions": [{"kind": "new_high", "n": 200, "on": "JNK"},
                       {"kind": "not_new_high", "n": 200, "on": "QQQ"}],
    })
    assert tick == ["SPY"] and surv is False
    assert need == ["SPY", "JNK", "QQQ"]


def test_episode_starts_wait_for_the_signal_to_go_quiet():
    # Signal on for days 0-4, then off, then on again at day 20.
    # The referee counts one start at 0 and one at 20.
    idx = [0, 1, 2, 3, 4, 20]
    assert R._episode_starts(idx, 10) == [0, 20]
    # a restart only 5 sessions after the cluster ends is still the same episode
    assert R._episode_starts([0, 1, 2, 8], 10) == [0]
    # non-overlap then drops a second episode inside the horizon
    assert R._space([0, 20, 40], 21) == [0, 40]


def test_episode_report_is_marked_report_only():
    closes = list(np.linspace(100, 140, 400))
    df = _frame(closes)
    spec = {"horizon": 5, "thesis": "long", "conditions": [{"kind": "move", "n": 1, "side": "up", "pct": 0}]}
    # move-up fires often; the report must still declare itself report-only
    rep = R.episode_report(spec, {"X": df}, {"X": df})
    assert rep["report_only"] is True
    assert rep["dist"]["report_only"] is True
    assert "oos" in rep["nonoverlap"]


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
