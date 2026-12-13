"""House-model and headline-date checks. No price files, no account files.

    python harness/test_core.py
"""
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import book_numbers as B
import tw_model as T


def test_truth_needs_five_points_of_edge():
    ok, edge, p = T.truth(60, 50, 200)
    assert ok and edge >= 5 and p < 0.10
    ok2, edge2, _p2 = T.truth(52, 50, 200)
    assert not ok2 and edge2 < T.EDGE_MIN


def test_house_bands():
    assert T.house_size(0.009) == 0.0
    assert T.house_size(0.01) == 0.02
    assert T.house_size(0.029) == 0.02
    assert T.house_size(0.03) == 0.04
    assert T.house_size(0.049) == 0.04
    assert T.house_size(0.05) == 0.06
    assert T.house_size(0.20) == 0.06


def test_brier_sets_the_size_and_kelly_does_not():
    strong = T.blend_size(70, 50, 100, 6)
    assert strong["brier"] > 0 and strong["kelly"] > 0
    assert strong["blend_raw"] == strong["brier"]
    assert strong["blend"] == 0.06 and strong["tier"] == "full"
    # High win rate, no edge over the name's own base: Kelly is positive, size is still zero.
    flat = T.blend_size(70, 70, 100, 6)
    assert flat["kelly"] > 0
    assert flat["brier"] == 0.0 and flat["blend"] == 0.0 and flat["tier"] == "skip"


def test_prior_close_is_the_previous_weekday_at_1615():
    assert B._prior_close(datetime(2026, 12, 14, 9, 30)) == datetime(2026, 12, 11, 16, 15)
    assert B._prior_close(datetime(2026, 12, 12, 12, 0)) == datetime(2026, 12, 11, 16, 15)
    assert B._prior_close(datetime(2026, 12, 11, 10, 0)) == datetime(2026, 12, 10, 16, 15)


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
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
