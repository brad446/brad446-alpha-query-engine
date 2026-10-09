"""run_step.py - the STEP WATCHDOG (Brad 2026-10-09). Runs one pipeline step with a hard time limit so a hung step can't freeze a pass.

Why: 2026-10-08 an IBKR call with no timeout (TWS had lost its account link) hung the 10:30 half-hour pass until 18:14 - every later
pass skipped itself because "a pass is still running", so nothing was marked or exit-checked for ~8 hours; the same night the
nightly build stalled ~11h and a one-shot NKY add booked a price 10 hours late.

    python run_step.py <minutes> <script.py | exe> [args...]

A .py target (or a leading flag like -m) runs under this Python; anything else runs as given (e.g. npx.cmd for a deploy). Output passes
straight through to the caller's log. On timeout the step's whole process TREE is killed (taskkill /T /F), a WATCHDOG line is printed
and appended to logs/watchdog.log, and the exit code is 124. Otherwise the step's own exit code is returned.
integrity_check.py reads logs/watchdog.log and reports today's kills.
"""
import subprocess, sys, time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
LOG = BASE / "logs" / "watchdog.log"


def main():
    if len(sys.argv) < 3:
        print("usage: run_step.py <minutes> <script.py|exe> [args...]"); return 2
    limit = float(sys.argv[1]); cmd = sys.argv[2:]
    if cmd[0].lower().endswith(".py") or cmd[0].startswith("-"):
        cmd = [sys.executable] + cmd
    t0 = time.time()
    p = subprocess.Popen(cmd, cwd=str(BASE))
    try:
        return p.wait(timeout=limit * 60)
    except subprocess.TimeoutExpired:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        try:
            p.wait(timeout=30)
        except Exception:
            pass
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  KILLED {' '.join(sys.argv[2:])[:160]} after {(time.time() - t0) / 60:.1f} min (limit {limit:g} min) - hung step, pass continues"
        print("WATCHDOG: " + line, flush=True)
        try:
            LOG.parent.mkdir(exist_ok=True)
            with LOG.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass
        return 124


if __name__ == "__main__":
    sys.exit(main())
