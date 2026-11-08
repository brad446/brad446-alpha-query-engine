"""tests_pm_margin.py - pm_margin.py + live_sync.und_prices on fixtures. No TWS, nothing from the real account: python tests_pm_margin.py
Why these exist (2026-11-07): the live book read tot.maint = 0 for two weeks while IBKR's maintenance was $81,237 - every option had spot None,
futures had no what-if file, and a position the model could not price simply vanished from a total that still printed $0."""
import json, os, runpy, shutil, sys, tempfile, types
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
FAILS = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok: FAILS.append(name)


def opt(id_, ticker, structure, strike, n, sec_type="OPT", mult=100.0, expiry="2030-01-18"):
    return {"id": id_, "ticker": ticker, "sym": f"{ticker} {strike}", "sec_type": sec_type, "structure": structure, "strike": strike, "expiry": expiry,
            "contracts": n, "mult": mult, "side": "Short" if structure.startswith("short") else "Long",
            "premium_kind": "credit" if structure.startswith("short") else "debit", "closed": False}


def stock(id_, ticker, n):
    return {"id": id_, "ticker": ticker, "sym": ticker, "sec_type": "STK", "structure": "long_equity", "shares": n, "contracts": None, "entry_prem": 90.0,
            "side": "Long", "closed": False}


def fut(id_, ticker):
    return {"id": id_, "ticker": ticker, "sym": ticker, "sec_type": "FUT", "asset_class": "future", "structure": "long_equity", "contracts": 1, "shares": None,
            "mult": 25000.0, "entry_prem": 6.0, "side": "Long", "closed": False}


ACCOUNT = {"checked": "2026-11-07 15:17:28", "nlv": 1_000_000.0, "maint_margin": 81_237.44, "init_margin": 84_323.18,
           "segments": {"S": {"MaintMarginReq": 76_749.27, "InitMarginReq": 79_417.42}, "C": {"MaintMarginReq": 4_488.17, "InitMarginReq": 4_905.76}}}


def run(positions, marks, account=ACCOUNT, live=True):
    """pm_margin.py as the pass runs it, against a temp desk: returns the JSON it wrote (+ where it wrote it)"""
    tmp = Path(tempfile.mkdtemp(prefix="pm_test_"))
    try:
        desk = tmp / "desk"; desk.mkdir()
        (desk / "option_positions.json").write_text(json.dumps(positions), encoding="utf-8")
        (desk / "option_marks.json").write_text(json.dumps(marks), encoding="utf-8")
        if account is not None: (tmp / "account.json").write_text(json.dumps(account), encoding="utf-8")
        fake = types.ModuleType("vehicle")
        fake.LIVE = tmp; fake.desk_dir = lambda: desk; fake.nav = lambda d=0: 1_000_000.0; fake.demo_frozen = lambda: live
        real, sys.modules["vehicle"] = sys.modules.get("vehicle"), fake
        out = sys.stdout; sys.stdout = open(os.devnull, "w", encoding="utf-8")
        try: runpy.run_path(str(BASE / "pm_margin.py"), run_name="__test__")
        finally:
            sys.stdout.close(); sys.stdout = out
            if real is not None: sys.modules["vehicle"] = real
            else: del sys.modules["vehicle"]
        return json.loads((desk / "pm_margin.json").read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


MK = lambda spot, mark: {"spot": spot, "mark": mark}


def t_no_spots_never_report_zero():
    r = run([opt("a", "AAA", "long_call", 100.0, 1), opt("b", "BBB", "short_call", 100.0, 1)], {"a": MK(None, 5.0), "b": MK(None, 5.0)})
    T = r["tot"]
    check("every option unpriced -> status incomplete", r.get("status") == "incomplete", r.get("status"))
    check("every option unpriced -> no total, not $0", T["maint"] is None and T["init"] is None and T["maint_pct"] is None, T["maint"])
    check("every option unpriced -> excess liquidity not claimed", T["excess_liq"] is None and T["cushion_pct"] is None)
    check("not_stressed names each row with a reason", sorted(x["id"] for x in r["not_stressed"]) == ["a", "b"] and all(x["why"] for x in r["not_stressed"]))


def t_partial_reports_no_total():
    r = run([stock("s", "SSS", 100), opt("b", "BBB", "long_call", 100.0, 1)], {"s": {"mark": 100.0}, "b": MK(None, 5.0)})
    check("one of two unpriced -> incomplete, no total", r["status"] == "incomplete" and r["tot"]["maint"] is None)
    check("what WAS stressed is kept, labelled as a floor", r["partial"]["sec_maint"] == 3000, r.get("partial"))


def t_stress_values():
    r = run([stock("s", "SSS", 100)], {"s": {"mark": 100.0}}, account={"nlv": 1_000_000.0, "segments": {}})
    check("100 sh at $100: TIMS -15% = $1,500; the lone name's 30% concentration test binds at $3,000", r["tot"]["sec_tims"] == 1500 and r["tot"]["conc"] == 3000 and r["tot"]["maint"] == 3000, r["tot"])
    check("status complete with nothing skipped", r["status"] == "complete" and r["not_stressed"] == [])
    r = run([opt("c", "AAA", "short_call", 100.0, 1)], {"c": MK(100.0, 5.0)}, account={"nlv": 1_000_000.0, "segments": {}})
    check("short call with a spot is stressed (loss > premium)", r["status"] == "complete" and r["tot"]["sec_maint"] > 500, r["tot"])
    check("classes carries the option's underlying", [c["und"] for c in r["classes"]] == ["AAA"])
    check("per-underlying rows exist without a what-if file", any("c" in x["ids"] and x["pm_maint"] for x in r["rows"]), r["rows"])


def t_futures_use_ibkr_segment():
    pos = [stock("s", "SSS", 100), fut("f", "HGZ6"), opt("o", "SI", "short_put", 51.5, 1, sec_type="FOP", mult=5000.0)]
    r = run(pos, {"s": {"mark": 100.0}, "f": MK(6.0, 6.0), "o": MK(None, 0.4)})
    T = r["tot"]
    check("FOP is not stressed as a security", "SI" not in [c["und"] for c in r["classes"]], r["classes"])
    check("futures leg = IBKR commodities segment, not $0", T["fut_maint"] == 4488 and r["status"] == "complete", T)
    check("total = securities + segment", T["maint"] == T["sec_maint"] + T["fut_maint"], T)
    check("initial = 110% securities + segment initial", abs(T["init"] - (3300 + 4906)) <= 1, T["init"])


def t_futures_without_segment():
    r = run([fut("f", "HGZ6")], {"f": MK(6.0, 6.0)}, account={"nlv": 1_000_000.0, "segments": {}})
    check("no segment + no what-if -> futures reported unpriced", r["status"] == "incomplete" and r["not_stressed"][0]["id"] == "f", r.get("not_stressed"))
    check("no segment -> fut_maint is None, not 0", r["tot"]["fut_maint"] is None and r["tot"]["maint"] is None, r["tot"])


def t_empty_book_is_a_real_zero():
    r = run([], {})
    check("no positions -> a genuine $0, complete", r["status"] == "complete" and r["tot"]["maint"] == 0, r["tot"])


def t_compare_block():
    r = run([stock("s", "SSS", 100)], {"s": {"mark": 100.0}})
    check("IBKR's own figures carried with the sync time", r["ibkr"]["maint"] == 81237.44 and r["ibkr"]["maint_sec"] == 76749.27 and r["ibkr"]["asof"] == "2026-11-07 15:17:28", r.get("ibkr"))
    check("securities gap compares like with like", r["vs_ibkr"]["sec_gap"] == round(3000 - 76749.27, 2), r.get("vs_ibkr"))
    r = run([opt("b", "BBB", "long_call", 100.0, 1)], {"b": MK(None, 5.0)})
    check("incomplete -> no gap claimed", r["vs_ibkr"]["sec_gap"] is None and r["vs_ibkr"]["total_gap"] is None, r.get("vs_ibkr"))


def t_demo_vehicle_never_reads_the_account():
    r = run([stock("s", "SSS", 100)], {"s": {"mark": 100.0}}, live=False)
    check("demo vehicle (writes web/data, public): no IBKR account figures in the output", r.get("ibkr") is None and "81237" not in json.dumps(r), r.get("ibkr"))


# ---- live_sync.und_prices ----
class Bar:
    def __init__(self, d, c): self.date, self.close = d, c


class Details:
    def __init__(self, u, sec, sym, ex): self.underConId, self.underSecType, self.underSymbol = u, sec, sym; self.contract = types.SimpleNamespace(exchange=ex)


class FakeIB:
    """fails exactly as the real thing did: a contract without a conId cannot be used for market data (ib_async hashes it)"""
    RequestTimeout = 60

    def __init__(self, bars=None, details=None, stall=False): self.bars, self.details, self.stall = bars or {}, details or {}, stall; self.n_details = self.n_bars = 0

    def reqMktData(self, c, *a, **k):
        if not c.conId: raise ValueError("can't be hashed because no 'conId' value exists")
        raise AssertionError("und_prices should use daily bars, not a streaming line")

    def reqContractDetails(self, c):
        self.n_details += 1
        if self.stall: raise TimeoutError()
        return [self.details[c.conId]] if c.conId in self.details else []

    def reqHistoricalData(self, c, **k):
        self.n_bars += 1
        if self.stall: raise TimeoutError()
        return self.bars.get(c.conId, [])


def t_und_prices():
    import live_sync as L
    sys.modules["data_events"] = types.SimpleNamespace(record=lambda *a, **k: None)   # never write fixture symbols into the real logs/data_events.jsonl
    pos = [{"symbol": "AMZN", "sec_type": "OPT", "con_id": 11}, {"symbol": "AMZN", "sec_type": "OPT", "con_id": 12}, {"symbol": "SI", "sec_type": "FOP", "con_id": 13},
           {"symbol": "HG", "sec_type": "FUT", "con_id": 14}, {"symbol": "NVDA", "sec_type": "STK", "con_id": 15}, {"symbol": "NVDA", "sec_type": "OPT", "con_id": 16}]
    det = {11: Details(100, "STK", "AMZN", "SMART"), 12: Details(100, "STK", "AMZN", "SMART"), 13: Details(200, "FUT", "SIZ6", "COMEX")}
    ib = FakeIB(bars={100: [Bar("2026-11-05", 260.21), Bar("2026-11-06", 259.3)], 200: [Bar("2026-11-06", 51.945)]}, details=det)
    CT = {}
    L.und_prices(ib, pos, CT, "2026-11-07 15:00:00", store=lambda s: None)
    check("stock option gets its underlying's latest IBKR bar", pos[0]["und_price"] == 259.3 and pos[1]["und_price"] == 259.3, pos[0])
    check("source and date recorded", "2026-11-06" in pos[0]["und_src"] and "IBKR" in pos[0]["und_src"], pos[0].get("und_src"))
    check("futures option gets its underlying FUTURE, not a stock", pos[2]["und_price"] == 51.945, pos[2])
    check("rows that need no underlying are left alone", "und_price" not in pos[3] and "und_price" not in pos[4])
    check("option on a held stock is left to live_desk's held mark", "und_price" not in pos[5])
    check("underlying conId cached per option", CT["11"]["under_con_id"] == 100 and CT["13"]["under_sec_type"] == "FUT", CT)
    check("one bar request per underlying", ib.n_bars == 2, ib.n_bars)
    ib2 = FakeIB(bars={100: [Bar("2026-11-06", 259.3)]}); pos2 = [{"symbol": "AMZN", "sec_type": "OPT", "con_id": 11}]
    L.und_prices(ib2, pos2, CT, "2026-11-07 15:10:00", store=lambda s: None)
    check("cached conId: no contract lookup on later passes", ib2.n_details == 0 and pos2[0]["und_price"] == 259.3, ib2.n_details)
    ib3 = FakeIB(stall=True); pos3 = [{"symbol": s, "sec_type": "OPT", "con_id": i} for i, s in enumerate(["A", "B", "C", "D", "E"], 50)]
    L.und_prices(ib3, pos3, {}, "2026-11-07 15:20:00", store=lambda s: (101.5, "2026-11-05") if s == "A" else None)
    check("IBKR down: stops asking after 2 stalls (the pass keeps moving)", ib3.n_details == 2, ib3.n_details)
    check("IBKR down: falls back to the IBKR bar store, labelled + dated", pos3[0]["und_price"] == 101.5 and "store" in pos3[0]["und_src"] and "2026-11-05" in pos3[0]["und_src"], pos3[0])
    check("nothing anywhere: price None and the reason is on the row", pos3[1]["und_price"] is None and pos3[1]["und_src"], pos3[1])
    ib4 = FakeIB(bars={}, details={13: Details(200, "FUT", "SIZ6", "COMEX")}); pos4 = [{"symbol": "SI", "sec_type": "FOP", "con_id": 13}]; asked = []
    L.und_prices(ib4, pos4, {}, "2026-11-07 15:30:00", store=lambda s: asked.append(s) or (99.0, "2026-11-05"))
    check("a futures option never takes a continuous-store price", pos4[0]["und_price"] is None and not asked, pos4[0])


def t_regime():
    import buying_power as B
    check("today's book: rule-based 0.4% away, PM 4.2% away -> Reg T (the PM model landing close is not a match)", B.regime_of(0.4, 4.2).startswith("REG T"), B.regime_of(0.4, 4.2))
    check("PM model not priced -> the rule-based match still decides", B.regime_of(0.4, None).startswith("REG T"))
    check("PM clearly closer -> Portfolio Margin", B.regime_of(30.0, 2.0).startswith("PORTFOLIO"))
    check("no clear winner is not called", B.regime_of(2.0, 2.5).startswith("UNCLEAR"), B.regime_of(2.0, 2.5))
    check("neither close / no data -> unclear", B.regime_of(66.7, 100.0).startswith("UNCLEAR") and B.regime_of(None, None).startswith("UNCLEAR"))


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("t_") and callable(f):
            print(f"-- {k}")
            try: f()
            except Exception as e:
                check(k + " raised", False, f"{type(e).__name__}: {e}")
    print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
    sys.exit(1 if FAILS else 0)
