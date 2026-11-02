"""data_events.py - one shared log of DATA problems the fetchers see (Brad 2026-11-02: "we need to have alerts for incorrect data").

Every fetcher that misses a symbol, gets less history than it asked for, or drops a bad bar calls record(); integrity_check.py
reads the last 36 hours (recent()) into its "Data quality" check, which the terminal badge, the Flash data gate and the primary-idea
cards all read. Before this a miss was one line in a 100,000-line nightly log (HO / LE futures, 2026-11-01).

    record("fetch_miss", "ib_fetch.futures_many", "HO", "no bars for 15 Y")
    recent(hours=36) -> [{"at", "kind", "source", "sym", "detail"}, ...]  (newest last)

Kinds: fetch_miss (nothing came back), short_history (IBKR served less than asked - the file was spliced onto its older history),
fetch_failed (an exception / timeout), dropped_bar (an unfinished or bad bar was removed before storing).
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

LOG = Path(__file__).parent / "logs" / "data_events.jsonl"
KEEP_DAYS = 14


def record(kind, source, sym, detail=""):
    """Append one event; never raises (a logging failure must not break a fetch)."""
    try:
        LOG.parent.mkdir(exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "kind": kind, "source": source,
                                "sym": str(sym), "detail": str(detail)[:300]}) + "\n")
    except Exception:
        pass


def recent(hours=36):
    """Events from the last `hours`, oldest first. Trims the file to KEEP_DAYS as a side effect."""
    try:
        rows = [json.loads(x) for x in LOG.read_text(encoding="utf-8").splitlines() if x.strip()]
    except FileNotFoundError:
        return []
    except Exception:
        return []
    keep_cut = (datetime.now() - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    kept = [r for r in rows if r.get("at", "") >= keep_cut]
    if len(kept) < len(rows):
        try:
            LOG.write_text("".join(json.dumps(r) + "\n" for r in kept), encoding="utf-8")
        except Exception:
            pass
    cut = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
    return [r for r in kept if r.get("at", "") >= cut]
