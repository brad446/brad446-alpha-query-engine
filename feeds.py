"""
feeds.py - which RESEARCH FEED produced a position (Brad 2026-09-23: "connect research to results").

Every position is stamped with `feed` so the terminal can join Radar -> Desk -> Exits -> Completed -> Risk attribution and answer
the question the P&L tabs could not: which research feeds actually make money. An explicit `p["feed"]` always wins; otherwise the
feed is inferred from the id / sym / note conventions each deploy script has used since August (see FEED_RULES).

  feed_of(p)          -> feed name for a position dict
  FEED_COLOR[name]    -> the feed's chip colour (terminal-wide, one colour per feed)
  backfill(path)      -> stamp `feed` onto every position in option_positions.json that lacks one (idempotent)
"""
import json, re
from pathlib import Path

# (feed, test) - first match wins. Tests run on "id | sym | note" lower-cased.
FEED_RULES = [
    ("Best Trades",         lambda i, t: i.startswith("bt_") or "best trades" in t),
    ("Kelly Radar",         lambda i, t: i.startswith("kd_") or "kelly radar" in t),
    ("Testing 15",          lambda i, t: "_t15" in i or "testing 15" in t),
    ("Four-Day Lookbook",   lambda i, t: i.endswith("_4d") or "four-day lookbook" in t),                      # fourday_lookbook.py (Brad 2026-10-18)
    ("Sell the Bounce",     lambda i, t: i.endswith("_stb") or "sell-the-bounce" in t),                       # bounce rule on 4-day washouts (Brad 2026-10-19)
    ("Gap Study",           lambda i, t: i.startswith("gap_") or i.endswith("_gap") or "gap standout" in t or "gap-open" in t or "gap continuation" in t),
    ("Completed Reversals", lambda i, t: i.endswith("_rc") or "completed reversal" in t or "completed-reversal" in t),
    ("Ensemble 25",         lambda i, t: "ensemble" in t),
    ("Weekly Ideas",        lambda i, t: i.endswith(("_wcs", "_wps")) or "weekly #" in t),
    ("Daily Radar",         lambda i, t: "radar #" in t or "radar commodity" in t),
    ("Daily Testing",       lambda i, t: "daily testing" in t),
    ("STORM 50",            lambda i, t: i.startswith("storm_") or "storm top" in t),
    ("Research Board",      lambda i, t: "board top-20" in t or "board oversold" in t or "6% basket" in t or "stretch screen" in t or "action basket" in t),
    ("Event Studies",       lambda i, t: "aqi-es-2026" in t or "trade_brief" in t or "_trade_brief" in t),
    ("Radar Deploy",        lambda i, t: i.endswith("_dep") or "twap deploy" in t),
    ("Commodity Deploy",    lambda i, t: i.endswith("_deploy") and "futures" in t),
    ("AI Buy-Writes",       lambda i, t: "_bw_" in i or "washout buy-write" in t or "dip-buy" in t or "buy-write" in t),
    ("Spread Lab",          lambda i, t: "advisor ratio" in t or "ratio-spread model" in t),
    ("Desk Call",           lambda i, t: bool(re.search(r"\(brad|brad[,):]|brad 20|\bbrad\b.*\b(booked|sold|bought|call)\b", t))),
    ("Spread Lab",          lambda i, t: "ratio" in t or "pair" in t or "calendar" in t or "curve" in t),
]
DEFAULT_FEED = "Desk Call"

FEED_COLOR = {
    "Best Trades": "#c792ea", "Kelly Radar": "#7aa2f7", "Testing 15": "#f0b429", "Gap Study": "#39c5cf",
    "Completed Reversals": "#9ece6a", "Ensemble 25": "#2fd4c4", "Weekly Ideas": "#a371f7", "Daily Radar": "#58a6ff",
    "Daily Testing": "#79c0ff", "STORM 50": "#ff9e64", "Research Board": "#8b98a8", "Event Studies": "#e0af68",
    "Radar Deploy": "#6cb6ff", "Commodity Deploy": "#d29922", "AI Buy-Writes": "#bb9af7", "Spread Lab": "#ff8fb1",
    "Desk Call": "#c9d3df", "Macro Studies": "#e0af68", "Four-Day Lookbook": "#56d4bc", "Sell the Bounce": "#f47067",
}

def feed_of(p):
    if p.get("feed"): return p["feed"]
    i = (p.get("id") or "").lower()
    t = " | ".join(str(p.get(k) or "") for k in ("id", "sym", "note")).lower()
    for name, test in FEED_RULES:
        try:
            if test(i, t): return name
        except Exception:
            continue
    return DEFAULT_FEED

def backfill(path=Path(__file__).parent / "web" / "data" / "option_positions.json", dry=False):
    P = json.loads(Path(path).read_text(encoding="utf-8")); n = 0; tally = {}
    for p in P:
        f = feed_of(p); tally[f] = tally.get(f, 0) + 1
        if not p.get("feed"): p["feed"] = f; n += 1
    if not dry and n: Path(path).write_text(json.dumps(P, ensure_ascii=False, indent=1), encoding="utf-8")
    return n, tally

if __name__ == "__main__":
    import sys
    n, tally = backfill(dry="--dry" in sys.argv)
    print(f"feed stamped on {n} position(s)" + (" (dry run)" if "--dry" in sys.argv else ""))
    for k, v in sorted(tally.items(), key=lambda kv: -kv[1]): print(f"  {v:4}  {k}")
