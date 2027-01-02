#!/usr/bin/env python3
"""One offline verification command. No deploy, no brokerage, no live writes.

    python harness/verify.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from harness import checks
from harness.state import format_failure

COMMANDS = (
    ("loop", [sys.executable, "harness/test_loop.py"]),
    ("core", [sys.executable, "harness/test_core.py"]),
    ("study_stats", [sys.executable, "tests_study_stats.py"]),
    ("dist_score", [sys.executable, "tests_dist_score.py"]),
    ("referee_diag", [sys.executable, "tests_referee_diag.py"]),
    ("idea_outcomes", [sys.executable, "tests_idea_outcomes.py"]),
    ("flash_public", [sys.executable, "tests_flash_public.py"]),
    ("advisor_format", [sys.executable, "tests_advisor_format.py"]),
    ("advisor_front", [sys.executable, "tests_advisor_front.py"]),
    ("advisor_idea_lab", [sys.executable, "tests_advisor_idea_lab.py"]),
    ("advisor_editorial", [sys.executable, "tests_advisor_editorial.py"]),
    ("advisor_marketing", [sys.executable, "tests_advisor_marketing.py"]),
    ("ibkr_compare", [sys.executable, "tests_ibkr_compare.py"]),
    ("order_stage", [sys.executable, "tests_order_stage.py"]),
    ("pm_margin", [sys.executable, "tests_pm_margin.py"]),
    ("allocation", [sys.executable, "-m", "unittest", "discover", "-s", "allocation/tests", "-q"]),
    ("desk_gate", ["node", "--disable-warning=MODULE_TYPELESS_PACKAGE_JSON", "tests_desk_gate.mjs"]),
)

JS_PARSE = ("web/desk_gate.js", "web/_worker.js", "tests_desk_gate.mjs")


def _tail(text: str, n: int = 40) -> str:
    lines = text.strip().splitlines()
    return "\n".join(lines[-n:])


def syntax_problems() -> list[tuple[str, str]]:
    problems = []
    out = subprocess.check_output(["git", "ls-files", "-z", "*.py"], cwd=ROOT)
    paths = [p for p in out.decode().split("\0") if p]
    compiled = subprocess.run(
        [sys.executable, "-m", "compileall", "-q", *paths],
        cwd=ROOT, capture_output=True, text=True,
    )
    if compiled.returncode != 0:
        problems.append(("every tracked .py compiles", _tail(compiled.stdout + compiled.stderr)))
    for rel in JS_PARSE:
        parsed = subprocess.run(["node", "--check", rel], cwd=ROOT, capture_output=True, text=True)
        if parsed.returncode != 0:
            problems.append((f"{rel} parses", _tail(parsed.stdout + parsed.stderr, 20)))
    return problems


def command_problems(cmd: list[str]) -> list[tuple[str, str]]:
    ran = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if ran.returncode == 0:
        return []
    saw = _tail(ran.stdout + "\n" + ran.stderr)
    return [(f"{' '.join(cmd)} exits 0", f"exit {ran.returncode}\n{saw}")]


def main() -> int:
    t0 = time.perf_counter()
    steps = [
        ("map", checks.map_problems),
        ("contract", checks.contract_problems),
        ("boundaries", checks.boundary_problems),
        ("secrets", checks.secret_problems),
        ("syntax", syntax_problems),
    ]
    failures = []
    passed = 0
    for name, fn in steps:
        problems = fn()
        if problems:
            for expected, saw in problems:
                failures.append(name)
                print(f"FAIL {name}")
                print(format_failure(expected, saw))
        else:
            passed += 1
            print(f"ok   {name}")
    for name, cmd in COMMANDS:
        problems = command_problems(cmd)
        if problems:
            for expected, saw in problems:
                failures.append(name)
                print(f"FAIL {name}")
                print(format_failure(expected, saw))
        else:
            passed += 1
            print(f"ok   {name}")
    elapsed = time.perf_counter() - t0
    if failures:
        print(f"\n{len(failures)} FAILED, {passed} passed, {elapsed:.1f}s")
        return 1
    print(f"\n{passed} passed in {elapsed:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
