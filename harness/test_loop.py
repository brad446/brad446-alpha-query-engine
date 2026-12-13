"""Stall rules for harness/state.py. No fixtures outside a temp directory.

    python harness/test_loop.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

import harness.state as S


def test_format_names_both_sides():
    text = S.format_failure("exit 0", "exit 1")
    assert text == "EXPECTED: exit 0\nSAW: exit 1"


def test_same_error_twice_stalls():
    state = S.empty()
    S.record_failure(state, "verify", "exit 0", "boom")
    assert state["stall"] is False
    S.record_failure(state, "verify", "exit 0", "boom")
    assert state["stall"] is True
    assert state["stall_reason"] == "same error twice"
    assert state["last_report"].startswith("EXPECTED:")


def test_three_different_errors_stall():
    state = S.empty()
    for i in range(S.MAX_ATTEMPTS):
        S.record_failure(state, "verify", "exit 0", f"boom {i}")
    assert S.MAX_ATTEMPTS == 3
    assert S.SAME_ERROR_LIMIT == 2
    assert state["stall"] is True
    assert state["stall_reason"] == "3 attempts"


def test_a_pass_clears_only_that_check():
    state = S.empty()
    S.record_failure(state, "verify", "exit 0", "boom")
    S.record_failure(state, "verify", "exit 0", "boom")
    assert state["stall"] is True
    S.record_pass(state, "other")
    assert state["stall"] is True
    S.record_pass(state, "verify")
    assert state["stall"] is False
    assert "verify" not in state["attempts"]


def test_dead_ends_are_kept():
    state = S.empty()
    S.record_dead_end(state, "tried a live port", "order_stage refuses 7496")
    assert state["dead_ends"] == [{"what": "tried a live port", "why": "order_stage refuses 7496"}]
    assert state["stall"] is False


def test_cli_stalls_and_refuses_another_try():
    with tempfile.TemporaryDirectory() as d:
        path = str(Path(d) / "state.json")
        cmd = [sys.executable, str(HERE / "state.py"), "--file", path]
        first = subprocess.run(cmd + ["fail", "verify", "exit 0", "boom"], capture_output=True, text=True)
        assert first.returncode == 0, first.stdout + first.stderr
        assert "EXPECTED: exit 0" in first.stdout and "SAW: boom" in first.stdout
        second = subprocess.run(cmd + ["fail", "verify", "exit 0", "boom"], capture_output=True, text=True)
        assert second.returncode == 2, second.stdout
        assert "same error twice" in second.stdout
        third = subprocess.run(cmd + ["fail", "verify", "exit 0", "different"], capture_output=True, text=True)
        assert third.returncode == 2
        assert "not recording another attempt" in third.stdout
        saved = json.loads(Path(path).read_text(encoding="utf-8"))
        assert saved["attempts"]["verify"]["n"] == 2
        dead = subprocess.run(cmd + ["dead", "gave up", "same boom"], capture_output=True, text=True)
        assert dead.returncode == 2
        saved = json.loads(Path(path).read_text(encoding="utf-8"))
        assert saved["dead_ends"][-1]["what"] == "gave up"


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
