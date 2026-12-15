"""Offline checks for tef_sheet.py (the one daily TEF trade sheet, Brad 2026-12-15: 'go back to the original ... 20/30/30/20 rules').

    python tests_tef_sheet.py

Builds a sheet from fixture files in a temp folder: no network, no TWS, no writes outside the temp folder.
"""
import csv
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import tef_sheet  # noqa: E402

TODAY = "2026-12-15"
NAV = 1_000_000


def w(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj), encoding="utf-8")


def primary(sym, d, struct, px, blend, tier="trade"):
    return {"sym": sym, "dir": d, "struct": struct, "px": px, "blend": blend, "win": 62, "base": 50, "h": 10, "t_exit": "2026-12-30",
            "tier": tier, "srcs": ["Daily Testing"], "signal": "fixture", "asof": "2026-12-14"}


def strat(sym, d, tef="PASS", shares=100, px=50.0):
    return {"symbol": sym, "direction": d, "tef": tef, "trade": f"Buy {shares} {sym}", "structure": "Stock", "kind": "stock", "shares": shares,
            "entry_px": px, "size_pct_nav": 0.5, "win_pct": 60, "normal_pct": 50, "edge_pts": 10, "episodes": 30, "p": 0.04,
            "hold_sessions": 10, "exit_date": "2026-12-30", "lens": "day", "signal": "1% tail", "tail": "1%", "both_stops_usd": -450,
            "horizons_agreeing": 2, "ladder_avg_pct": 0.8}


def ladder_rows(sym, px):
    lv = {"T1": 1.04, "T2": 1.08, "T3": 1.12, "T4": 1.16, "L1": .97, "L2": .94}
    return [{"symbol": sym, "rung": k, "price": round(px * m, 2)} for k, m in lv.items()]


def fixture(root):
    w(root / "live/account.json", {"nlv": NAV})
    w(root / "candidates/primary_ideas.json", {"asof": "2026-12-14", "ideas": [
        primary("AAA", "long", "Long stock", 100.0, 0.04),
        primary("BBB", "long", "Long stock", 40.0, 0.02, tier="watch"),     # watch tier: never on the sheet
        primary("CCC", "short", "Short stock", 80.0, 0.02),                 # no ladder geometry for a short stock here: listed off the sheet
        primary("DDD", "long", "Long stock", 30.0, 0.02),                   # Unusual Moves says short: conflicting read trades neither
        primary("GGG", "long", "Long stock", 10.0, 0.40),                   # 40% NAV of stock: both stops lose 2.16% of NAV -> over the TEF single-trade cap
    ]})
    w(root / "backtest/strategy_dash/trades.json", {"rows": [strat("AAA", "long"), strat("DDD", "short"), strat("EEE", "long"), strat("FFF", "long", tef="FAIL")]})
    w(root / "backtest/strategy_dash/ladder.json", {"rows": ladder_rows("AAA", 50.0) + ladder_rows("DDD", 50.0) + ladder_rows("EEE", 50.0) + ladder_rows("FFF", 50.0)})
    w(root / "backtest/strategy_dash/summary.json", {"rows": [{"asof": "2026-12-14", "built": "07:20"}]})


def check(cond, what, saw):
    if not cond:
        print(f"FAILED {what}\nSAW {saw}")
        sys.exit(1)


def main():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        fixture(root)
        sheet = tef_sheet.build(root, TODAY)
        syms = sorted(t["sym"] for t in sheet["trades"])
        check(syms == ["AAA", "EEE", "GGG"], "the sheet holds AAA (both sources), EEE and GGG", syms)
        off = {o["sym"]: o["why"] for o in sheet["off_sheet"]}
        check("DDD" in off and "both ways" in off["DDD"], "DDD is off the sheet as a conflicting read", off)
        check("CCC" in off, "CCC is off the sheet (no ladder levels)", off)
        check("BBB" not in off and "FFF" not in off, "watch-tier and TEF-fail ideas are not carried at all", off)

        aaa = next(t for t in sheet["trades"] if t["sym"] == "AAA")
        check("Flash" in aaa["source"] and "Unusual Moves" in aaa["source"], "AAA names both sources", aaa["source"])
        q = [aaa[k] for k in ("q1", "q2", "q3", "q4")]
        check(sum(q) == aaa["qty"] and q[0] == round(aaa["qty"] * .2), "takes sell 20/30/30/20 of the position", (q, aaa["qty"]))
        check(aaa["l1_qty"] == q[0] and aaa["l1_qty"] + aaa["l2_qty"] == aaa["qty"], "L1 sells 20%, L2 sells the rest", (aaa["l1_qty"], aaa["l2_qty"]))
        check(aaa["t1"] == 104.0 and aaa["t4"] == 116.0 and aaa["l1"] == 97.0 and aaa["l2"] == 94.0, "stock rungs at +4/8/12/16, -3/-6", aaa)
        check(aaa["exit_date"] == "2026-12-30", "every trade carries its time exit", aaa["exit_date"])

        ggg = next(t for t in sheet["trades"] if t["sym"] == "GGG")
        check(ggg["over_cap"] is True and aaa["over_cap"] is False, "a trade losing more than 2% of NAV at both stops is flagged", (ggg["loss_pct_nav"], aaa["loss_pct_nav"]))

        s = sheet["status"]
        check(s["trades_n"] == 3 and s["nav_ok"] is True, "status counts the trades and sees the account value", s)

        tef_sheet.write(root, sheet)
        rows = list(csv.reader((root / "tef" / f"{TODAY}.csv").open(encoding="utf-8")))
        check(rows[0] == tef_sheet.CSV_COLS, "CSV header is the fixed sheet layout", rows[0])
        check(len(rows) == 4, "CSV has one row per trade", len(rows))
        check((root / "tef" / "sheet.json").is_file() and (root / "tef" / f"{TODAY}.md").is_file(), "sheet.json and the dated text sheet are written", list((root / "tef").iterdir()))

        em = json.loads((root / "tef" / "email.json").read_text(encoding="utf-8"))
        check(em["subject"].startswith(f"TEF trade sheet {TODAY}: 3 trades, 1 over the 2% cap") and Path(em["html_file"]).is_file() and Path(em["csv_file"]).is_file(),
              "email.json names the subject, the HTML body and the CSV", em)
        body = Path(em["html_file"]).read_text(encoding="utf-8")
        check("AAA long" in body and "OVER 2% CAP" in body and "Not on the sheet" in body, "the email body lists trades, the cap flag and what was left off", body[:300])
        check(sheet["status"]["stale"] == [], "inputs dated the prior session are not stale", sheet["status"]["stale"])
        late = tef_sheet.build(root, "2026-12-17")
        check(len(late["status"]["stale"]) == 2 and "CHECK" in (tef_sheet.write(root, late) and json.loads((root / "tef/email.json").read_text())["subject"]),
              "two-day-old inputs are flagged stale in the status and the subject", late["status"])

        (root / "live/account.json").write_text(json.dumps({"nlv": 0}), encoding="utf-8")
        empty = tef_sheet.build(root, TODAY)
        check(empty["status"]["nav_ok"] is False and all(t["source"] != "Flash primary ideas" for t in empty["trades"]),
              "with no account value, Flash ideas are not sized onto the sheet", empty["status"])

        # the 3:31 CLOSE sheet (Brad 2026-12-15): Flash ideas re-priced on the intraday price; Unusual Moves only from today's --live run
        (root / "live/account.json").write_text(json.dumps({"nlv": NAV}), encoding="utf-8")
        w(root / "backtest/strategy_dash_live/trades.json", {"rows": [strat("HHH", "long"), strat("JJ=F", "short"), strat("KK=F/LLL", "long")]})
        w(root / "backtest/strategy_dash_live/ladder.json", {"rows": ladder_rows("HHH", 50.0) + ladder_rows("JJ=F", 50.0) + ladder_rows("KK=F/LLL", 50.0)})
        w(root / "backtest/live/unusual_moves.json", {"fut_src": {"JJ=F": "IBKR", "KK=F": "none"}})   # futures are IBKR only: KK=F had no IBKR bar
        w(root / "backtest/strategy_dash_live/summary.json", {"rows": [{"asof": f"{TODAY} prices at 15:20 ET", "built": "15:24"}]})
        cs = tef_sheet.build(root, TODAY, close=True, prices={"AAA": {"last": 110.0, "at": "15:20"}, "DDD": {"last": 31.0, "at": "15:20"}, "CCC": {"last": 80.0, "at": "15:20"}})
        aaa = next(t for t in cs["trades"] if t["sym"] == "AAA")
        check(aaa["ref_px"] == 110.0 and aaa["t1"] == 114.4 and aaa["l2"] == 103.4, "close sheet ladders are rebuilt off the intraday price", aaa)
        check("EEE" not in [t["sym"] for t in cs["trades"]] and "HHH" in [t["sym"] for t in cs["trades"]], "close sheet reads the --live Unusual Moves run, not the morning one", [t["sym"] for t in cs["trades"]])
        check(any(o["sym"] == "GGG" and "intraday price" in o["why"] for o in cs["off_sheet"]), "a Flash idea with no intraday price is left off the close sheet", cs["off_sheet"])
        check("JJ=F" in [t["sym"] for t in cs["trades"]] and any(o["sym"] == "KK=F/LLL" and "IBKR" in o["why"] for o in cs["off_sheet"]),
              "close sheet keeps a future priced by IBKR and leaves off one IBKR did not price", ([t["sym"] for t in cs["trades"]], cs["off_sheet"]))
        check(cs["status"]["mode"] == "close" and cs["status"]["stale"] == [], "close sheet status", cs["status"])
        tef_sheet.write(root, cs)
        em = json.loads((root / "tef/email.json").read_text(encoding="utf-8"))
        check(em["mode"] == "close" and em["subject"].startswith(f"TEF CLOSE sheet {TODAY}") and em["csv_file"].endswith(f"{TODAY}_close.csv"), "close email hand-off", em)
        w(root / "backtest/strategy_dash_live/summary.json", {"rows": [{"asof": "2026-12-14 prices at 15:20 ET"}]})
        old = tef_sheet.build(root, TODAY, close=True, prices={"AAA": {"last": 110.0, "at": "15:20"}})
        check("HHH" not in [t["sym"] for t in old["trades"]] and old["status"]["stale"], "yesterday's intraday run is stale on today's close sheet", old["status"])
    print("tests_tef_sheet: all checks passed")


if __name__ == "__main__":
    main()
