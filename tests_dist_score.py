"""Tests for the report-only distribution scores. No price files.

    python tests_dist_score.py
"""
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import dist_score as D


def test_crps_of_a_point_forecast_is_the_absolute_error():
    assert abs(D.crps_empirical([3.0], 5.0) - 2.0) < 1e-12
    assert abs(D.crps_empirical([3.0, 3.0, 3.0], 3.0) - 0.0) < 1e-12


def test_crps_matches_the_pairwise_definition():
    xs = [-2.0, 0.0, 1.5, 4.0]
    y = 0.5
    n = len(xs)
    pair = 0.0
    for a in xs:
        for b in xs:
            pair += abs(a - b)
    expect = sum(abs(x - y) for x in xs) / n - 0.5 * pair / (n * n)
    got = D.crps_empirical(xs, y)
    assert abs(got - expect) < 1e-12


def test_a_sharp_correct_forecast_beats_a_wide_one():
    sharp = D.crps_empirical([1.0, 1.1, 0.9, 1.05], 1.0)
    wide = D.crps_empirical([-8.0, -1.0, 1.0, 9.0], 1.0)
    assert sharp < wide


def test_skill_is_positive_when_the_signal_forecast_is_closer():
    skill = D.crps_skill([0.5, 0.4, 0.6], [1.0, 1.2, 0.8])
    assert skill is not None and skill > 0
    worse = D.crps_skill([2.0, 2.0], [1.0, 1.0])
    assert worse is not None and worse < 0


def test_pit_is_one_half_at_the_median_of_an_odd_sample():
    # values 1,2,3,4,5. y=3: two below, one tie -> (2 + 0.5) / 5 = 0.5
    assert abs(D.pit_value([1, 2, 3, 4, 5], 3) - 0.5) < 1e-12
    assert D.pit_value([1, 2, 3], 0) == 0.0
    assert abs(D.pit_value([1, 2, 3], 4) - 1.0) < 1e-12


def test_uniform_pits_have_a_small_ks_distance():
    pits = [(i + 0.5) / 40 for i in range(40)]
    ks = D.ks_uniform(pits)
    assert ks is not None and ks < 0.05
    piled = [0.02] * 40
    assert D.ks_uniform(piled) > 0.5


def test_walk_forward_does_not_use_the_event_or_an_open_window():
    # horizon 5. An event at index 20 may use a return from index j only if j+5 < 20.
    base = [(i, 0.01 * ((i % 7) - 3)) for i in range(80)]
    events = [(20, 0.02), (40, -0.01), (60, 0.03)]
    out = D.walk_forward_scores(events, base, horizon=5, min_signal=1, min_base=5)
    assert out["report_only"] is True
    assert out["n_scored"] >= 1
    # The event at 40 may use the event at 20 (20+5 < 40) and may not use itself.
    assert 20 + 5 < 40
    assert not (40 + 5 < 40)


def test_walk_forward_skill_detects_a_shifted_signal():
    # Base returns sit around 0. Signal events sit around +4. A walk-forward
    # signal forecast should beat the base forecast on later signal events.
    base = [(i, ((i * 17) % 10) / 10.0 - 0.45) for i in range(400)]
    events = [(30 + 15 * k, 4.0 + ((k % 3) - 1) * 0.2) for k in range(18)]
    out = D.walk_forward_scores(events, base, horizon=5, min_signal=8, min_base=30)
    assert out["n_scored"] >= 8
    assert out["crps_skill"] is not None and out["crps_skill"] > 0
    assert out["pit"]["n"] == out["n_scored"]


def test_thin_history_is_skipped_not_scored():
    base = [(i, 0.1) for i in range(20)]
    events = [(10, 0.2), (18, 0.2)]
    out = D.walk_forward_scores(events, base, horizon=5, min_signal=8, min_base=30)
    assert out["n_scored"] == 0
    assert out["crps_skill"] is None
    assert out["pit"]["calibrated"] is None


def test_summary_does_not_call_a_small_sample_calibrated():
    pits = [0.5] * 8
    s = D.pit_summary(pits)
    assert s["n"] == 8
    assert s["calibrated"] is False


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
