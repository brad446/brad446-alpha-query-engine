"""Tests: one per rule of the Trade Allocation Policy.   python -m unittest discover -s allocation/tests -v"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from allocation import engine as E                                                      # noqa: E402
from allocation.review import check_record                                              # noqa: E402

D = "2026-10-02"
ACCTS = [
    {"seq": 1, "id": "PROP", "proprietary": True, "opened": "2026-01-01", "trading_level": 1250000, "nlv": 1250000, "flows": []},
    {"seq": 2, "id": "C2", "opened": "2026-01-01", "trading_level": 250000, "nlv": 250000, "flows": []},
    {"seq": 3, "id": "C3", "opened": "2026-01-01", "trading_level": 500000, "nlv": 500000, "flows": []},
    {"seq": 4, "id": "C4", "opened": "2026-01-01", "trading_level": 1000000, "nlv": 1000000, "flows": []},
    {"seq": 5, "id": "C5", "opened": "2026-01-01", "trading_level": 250000, "nlv": 250000, "flows": []},
    {"seq": 6, "id": "P6", "proprietary": True, "opened": "2026-01-01", "trading_level": 300000, "nlv": 300000, "flows": []},
]
SCHED = {"markets": {"ES": {"unit": "MES", "ratio": 10, "reduced": True}, "ZB": {"unit": "ZB", "ratio": 1, "reduced": False}}}


def fut(q, f=None, market="ES"):
    return {"sleeve": "futures", "market": market, "side": "buy", "desired": q, "fills": [[f if f is not None else q, 100.0]], "date": D}


def sec(q, f=None):
    return {"sleeve": "securities", "symbol": "XYZ", "side": "buy", "desired": q, "fills": [[f if f is not None else q, 50.0]], "date": D}


def alloc(rec):
    return {r["id"]: r["alloc"] for r in rec["rows"]}


class Rounding(unittest.TestCase):
    def test_bands(self):                                                      # s4
        self.assertEqual(E.policy_round(2.3, False)[:2], (2, "<=.4 down"))
        self.assertEqual(E.policy_round(2.4, False)[0], 2)
        self.assertEqual(E.policy_round(2.6, False)[0], 3)
        u, rule, drift = E.policy_round(2.5, False)
        self.assertEqual((u, round(drift, 6)), (2, 0.5)); self.assertIn("unadjusted", rule)

    def test_add_withdraw_standard(self):                                      # s4/s8: .5 rounds up for an account with a flow today
        self.assertEqual(E.policy_round(2.5, True)[0], 3)
        self.assertEqual(E.policy_round(2.499, True)[0], 2)


class FuturesFull(unittest.TestCase):
    def test_conserves_and_within_one(self):
        for q in (1, 7, 20, 71, 143):
            rec, _ = E.allocate(fut(q), ACCTS, SCHED, {})
            self.assertEqual(sum(alloc(rec).values()), q)
            for r in rec["rows"]:
                self.assertLess(abs(r["alloc"] - r["target"]), 1 + 1e-9)

    def test_same_average_price(self):                                         # s4
        o = fut(20); o["fills"] = [[12, 100.0], [8, 101.0]]
        rec, _ = E.allocate(o, ACCTS, SCHED, {})
        self.assertEqual({r["price"] for r in rec["rows"]}, {100.4})

    def test_mid_band_goes_to_drift(self):
        rec, _ = E.allocate(fut(71), ACCTS, SCHED, {})                         # C2/C5: 71*0.25/3.55 = 5.0 ; P6: 6.0 ; PROP 25.0
        rec2, _ = E.allocate(fut(9), ACCTS, SCHED, {})                         # C3: 9*0.5/3.55 = 1.27 ; C4 2.535 (mid band)
        r4 = next(r for r in rec2["rows"] if r["id"] == "C4")
        self.assertIn("unadjusted", r4["rule"]); self.assertNotEqual(r4["drift"], 0.0)

    def test_like_sized_equal(self):                                           # s5 residual: like-sized accounts the same where possible
        for q in range(1, 60):
            a = alloc(E.allocate(fut(q), ACCTS, SCHED, {})[0])
            self.assertLessEqual(abs(a["C2"] - a["C5"]), 1)

    def test_no_reduced_rotation(self):                                        # s4: zero-share accounts rotate, nobody excluded over time
        state, got = {}, {a["id"]: 0 for a in ACCTS}
        for _ in range(12):
            rec, state = E.allocate(fut(2, market="ZB"), ACCTS, SCHED, state)
            for k, v in alloc(rec).items():
                got[k] += v
        self.assertTrue(all(v > 0 for v in got.values()), got)


class FuturesPartial(unittest.TestCase):
    def test_small_partial_rotates(self):                                      # s5 small partial: lowest seq first, next starts after
        rec1, st = E.allocate(fut(40, 2), ACCTS, SCHED, {})
        self.assertIn("small partial", rec1["procedure"])
        got1 = [k for k, v in alloc(rec1).items() if v]
        rec2, st = E.allocate(fut(40, 2), ACCTS, SCHED, st)
        got2 = [k for k, v in alloc(rec2).items() if v]
        self.assertEqual(sum(alloc(rec1).values()), 2); self.assertEqual(sum(alloc(rec2).values()), 2)
        self.assertNotEqual(got1, got2)
        self.assertTrue(all(not k.startswith("P") for k in got1 + got2), "s7: clients first")

    def test_partial_min_one_and_clients_first(self):                          # s5 partial + s7
        rec, _ = E.allocate(fut(40, 12), ACCTS, SCHED, {})
        a = alloc(rec)
        self.assertEqual(sum(a.values()), 12)
        clients = {k: v for k, v in a.items() if k.startswith("C")}
        self.assertTrue(all(v >= 1 for v in clients.values()), a)
        self.assertEqual(check_record({**rec, "register": ACCTS, "schedule_entry": SCHED["markets"]["ES"]}), [])

    def test_prop_only_after_clients_full(self):
        full = alloc(E.allocate(fut(40), ACCTS, SCHED, {})[0])
        client_need = sum(v for k, v in full.items() if k.startswith("C"))
        rec, _ = E.allocate(fut(40, client_need + 3), ACCTS, SCHED, {})
        a = alloc(rec)
        for k in ("C2", "C3", "C4", "C5"):
            self.assertEqual(a[k], full[k])
        self.assertEqual(a["PROP"] + a["P6"], 3)


class Securities(unittest.TestCase):
    def test_whole_shares_rotating_residual(self):                             # s6
        st, first = {}, []
        for _ in range(4):
            rec, st = E.allocate(sec(101), ACCTS, SCHED, st)
            a = alloc(rec); self.assertEqual(sum(a.values()), 101)
            first.append(st["securities"]["ptr"])
        self.assertGreater(len(set(first)), 1, "residual pointer must rotate")

    def test_partial_clients_first(self):                                      # s6/s7
        full = alloc(E.allocate(sec(1000), ACCTS, SCHED, {})[0])
        need = sum(v for k, v in full.items() if k.startswith("C"))
        a = alloc(E.allocate(sec(1000, need - 5), ACCTS, SCHED, {})[0])
        self.assertEqual(a["PROP"] + a["P6"], 0)


class Register(unittest.TestCase):
    def test_new_account_and_flows(self):                                      # s8
        accts = ACCTS + [{"seq": 7, "id": "NEW", "opened": "2026-10-05", "trading_level": 250000, "nlv": 250000, "flows": []}]
        self.assertNotIn("NEW", alloc(E.allocate(fut(20), accts, SCHED, {})[0]))
        flow = [dict(a) for a in ACCTS]; flow[1]["flows"] = [{"settle": D, "amount": 250000}]
        ea = {x["id"]: x for x in E.effective_accounts(flow, D, "trading_level")}
        self.assertEqual(ea["C2"]["w"], 500000); self.assertTrue(ea["C2"]["special"])

    def test_deterministic_recompute(self):                                    # s2: verifiable after the fact
        rec, _ = E.allocate(fut(37), ACCTS, SCHED, {})
        self.assertEqual(check_record({**rec, "register": ACCTS, "schedule_entry": SCHED["markets"]["ES"]}), [])


if __name__ == "__main__":
    unittest.main()
