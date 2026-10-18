"""
bt_rules.py - ONE rulebook for turning the Best Trades board into what the desk would actually deploy.

Used by build_bt_plan.py (the tranche plan) AND build_radar_slate.py (the Radar cards), so the Radar can never again show a trade
the rules would not place (Brad 2026-09-23: the cards showed a VLO naked short straddle, naked short puts and MU while held).

  deployable(board, held) -> one row per board idea:
     status  "deploy" | "held" | "skip"
     reason  why it was skipped / converted
     s       the structure to deploy (after the no-naked-shorts swap) - None when skipped
     raw     the engine's own best structure
     conv    True when the structure was swapped
Rules (Brad 2026-09-22/23):
  PICK      Kelly growth g >= G_MIN and the structure's bias agrees with the idea's direction
  DEFINED   naked SHORT options -> the short spread (short put -> bull put credit, naked short call -> bear call credit);
            naked LONG calls/puts and debit spreads are fine. The swapped structure must still have g > 0.
  SKIP      covered calls/puts (buy-write wiring), neutral vol (straddles, condors), names already held
"""
G_MIN = 3.0
# DESK PAUSE (Brad 2026-10-06, from the Protocols scorecard): these feeds place NO new desk trades. Their open positions keep their exits,
# and they keep running as Auto Zone paper books (zone_engine is untouched) so they can earn their way back. Lift a pause by removing it here.
# LIFTED 2026-10-18 (Brad: "lets lift the pause and put them into production") for Testing 15 + Best Trades; STORM 50 stays (retired 2026-10-10).
PAUSED_FEEDS = {"STORM 50"}
def paused(feed): return feed in PAUSED_FEEDS
LONGB = {"Long stock", "Long call (ATM)", "Short put", "Bull put spread (credit)", "Covered call (long stock + short call)"}
SHORTB = {"Short stock", "Long put (ATM)", "Short call (naked)", "Bear call spread (credit)", "Covered put (short stock + short put)"}
SWAP = {"Short put": "Bull put spread (credit)", "Short call (naked)": "Bear call spread (credit)"}

def bias(n):
    if n in LONGB or n.startswith("Bull call"): return "long"
    if n in SHORTB or n.startswith("Bear put"): return "short"
    return "neutral"

def structure_spec(s, exp):
    """Engine structure -> position fields (st, premium_kind, short_strike, long_strike). None when not a supported vertical/single."""
    k = sorted(l[1] for l in s["legs"] if l[0] != "stock")
    n = s["name"]
    if n.startswith("Bull put"):   return ("bull_put_spread", "credit", k[1], k[0])
    if n.startswith("Bear call"):  return ("bear_call_spread", "credit", k[0], k[1])
    if n.startswith("Bull call"):  return ("call_spread", "debit", k[1], k[0])
    if n.startswith("Bear put"):   return ("put_spread", "debit", k[0], k[1])
    if n.startswith("Long call"):  return ("long_call", "debit", None, k[0])
    if n.startswith("Long put"):   return ("long_put", "debit", None, k[0])
    return None

def deployable(board, held=()):
    held = set(held); out = []
    for x in board:
        b, it, tk = x.get("best"), x["idea"], x["tk"]
        row = {"tk": tk, "dir": it["dir"], "idea": it, "exp": x.get("exp"), "raw": b, "s": None, "conv": False, "status": "skip", "reason": ""}
        if not b or b["g"] < G_MIN:
            row["reason"] = f"growth {b['g'] if b else 0:.1f} < {G_MIN:g}"
        elif bias(b["name"]) == "neutral":
            row["reason"] = f"{b['name']} - neutral short vol (not a directional trade)"
        elif bias(b["name"]) != it["dir"]:
            row["reason"] = f"best structure ({b['name']}) points the other way - the edge is gone"
        elif b["name"].startswith("Covered"):
            row["reason"] = "covered structure - buy-write not wired"
        else:
            s = b
            if b["name"] in SWAP:
                s = next((y for y in x.get("structures", []) if y["name"].startswith(SWAP[b["name"]])), None)
                if not s or s["g"] <= 0:
                    row["reason"] = f"{b['name']} only works naked - as a {SWAP[b['name']].split(' (')[0].lower()} it has no edge"; s = None
                else:
                    row["conv"] = True
            if s is not None and s["kind"] != "stock" and structure_spec(s, x.get("exp")) is None:
                row["reason"] = f"{s['name']} is not a supported structure"; s = None
            if s is not None:
                row["s"] = s
                if tk in held: row["status"] = "held"; row["reason"] = "already in the book"
                else: row["status"] = "deploy"; row["reason"] = ("naked short swapped for the defined-risk spread" if row["conv"] else "")
        out.append(row)
    return out
