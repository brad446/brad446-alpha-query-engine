"""Loop state for a multi-step agent run.

Stall when the same error is seen twice in a row, or when a check has been
attempted MAX_ATTEMPTS times. The state file is .harness/state.json (gitignored).

    python harness/state.py fail <check> "<expected>" "<saw>"
    python harness/state.py dead "<what>" "<why>"
    python harness/state.py ok <check>
    python harness/state.py show
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

MAX_ATTEMPTS = 3
SAME_ERROR_LIMIT = 2

ROOT = Path(__file__).resolve().parents[1]


def format_failure(expected, saw) -> str:
    return f"EXPECTED: {expected}\nSAW: {saw}"


def empty() -> dict:
    return {
        "goal": "",
        "inputs": "",
        "output": "",
        "constraints": "",
        "done_when": "",
        "attempts": {},
        "dead_ends": [],
        "stall": False,
        "stall_reason": "",
        "stall_check": "",
        "last_report": "",
    }


def default_path() -> Path:
    return ROOT / ".harness" / "state.json"


def load(path: Path | None = None) -> dict:
    path = path or default_path()
    if not path.is_file():
        return empty()
    data = json.loads(path.read_text(encoding="utf-8"))
    base = empty()
    base.update(data)
    return base


def save(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def _judge(row: dict) -> str:
    sigs = row["sigs"]
    if len(sigs) >= SAME_ERROR_LIMIT and len(set(sigs[-SAME_ERROR_LIMIT:])) == 1:
        return "same error twice"
    if row["n"] >= MAX_ATTEMPTS:
        return f"{MAX_ATTEMPTS} attempts"
    return ""


def record_failure(state: dict, check: str, expected, saw) -> dict:
    """Record one failed attempt. Sets stall when the loop must stop."""
    row = state.setdefault("attempts", {}).setdefault(check, {"n": 0, "sigs": []})
    sig = " ".join(f"{expected}\n{saw}".split())[:240]
    row["n"] += 1
    row["sigs"].append(sig)
    reason = _judge(row)
    state["last_report"] = format_failure(expected, saw)
    state["stall"] = bool(reason)
    state["stall_reason"] = reason
    state["stall_check"] = check if reason else ""
    return state


def record_pass(state: dict, check: str) -> dict:
    state.setdefault("attempts", {}).pop(check, None)
    if state.get("stall_check") in ("", check):
        state["stall"] = False
        state["stall_reason"] = ""
        state["stall_check"] = ""
    return state


def record_dead_end(state: dict, what: str, why: str) -> dict:
    state.setdefault("dead_ends", []).append({"what": what, "why": why})
    return state


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Loop state for a multi-step agent run")
    p.add_argument("--file", type=Path, default=None)
    sub = p.add_subparsers(dest="cmd", required=True)
    fail = sub.add_parser("fail")
    fail.add_argument("check")
    fail.add_argument("expected")
    fail.add_argument("saw")
    dead = sub.add_parser("dead")
    dead.add_argument("what")
    dead.add_argument("why")
    ok = sub.add_parser("ok")
    ok.add_argument("check")
    sub.add_parser("show")
    args = p.parse_args(argv)
    path = args.file or default_path()
    state = load(path)
    if args.cmd == "show":
        print(json.dumps(state, indent=2))
        return 2 if state.get("stall") else 0
    if args.cmd == "dead":
        save(path, record_dead_end(state, args.what, args.why))
        return 2 if state.get("stall") else 0
    if args.cmd == "ok":
        save(path, record_pass(state, args.check))
        return 0
    if state.get("stall"):
        print(f"STALL: {state.get('stall_reason')}")
        print("escalate; not recording another attempt")
        return 2
    state = record_failure(state, args.check, args.expected, args.saw)
    save(path, state)
    print(state["last_report"])
    if state["stall"]:
        print(f"STALL: {state['stall_reason']}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
