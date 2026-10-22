"""vehicle.py - which trading vehicle the desk scripts may write to (Brad 2026-10-21: "store all the demo trades and pnl etc as a separate vehicle
(Demo) and begin a new process starting with our live trades tomorrow").

DEMO = the model ledger run Aug -> Oct 21 2026 (web/data/option_positions.json, order_log.json, option_marks.json and everything derived).
FROZEN at the Oct 21 2026 close (Brad's choice): open demo positions stay as they are, valued at their final marks - no closing fills are
booked (fills only at real prints, never back-dated). The frozen record is snapshotted in demo/ and git tag demo-final-2026-10-21.

LIVE = the IBKR professional account (firm proprietary capital), live from Oct 22 2026. Brad places every order in TWS; live_sync.py READS the
account (positions, executions, commissions, net liquidation) read-only into live/ (repo root - never web/, which is public). Nothing in this
repo transmits orders.

Every script that marks, books or exits DEMO positions calls vehicle.guard(__file__) first: while DEMO_FROZEN exists it prints why and exits 0.
"""
import json, sys
from pathlib import Path
BASE = Path(__file__).resolve().parent
FLAG = BASE / "DEMO_FROZEN"
LIVE = BASE / "live"

def demo_frozen():
    return FLAG.exists()

def frozen_info():
    try: return json.loads(FLAG.read_text(encoding="utf-8"))
    except Exception: return {}

def guard(script=""):
    """Stop a DEMO writer while the demo vehicle is frozen (exit 0 so scheduled passes carry on)."""
    if demo_frozen():
        i = frozen_info()
        print(f"{Path(script).name or 'script'}: the DEMO vehicle is frozen ({i.get('frozen_at', '?')}) - nothing marked, booked or exited. "
              f"Live trading runs from the IBKR account (live_sync.py).")
        sys.exit(0)
