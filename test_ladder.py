# Unit tests for the exit-ladder decision logic (ladder.plan_fires) + profit-lock ratchet.
import sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from ladder import rungs, plan_fires, profit_lock, breakeven_stop

fails = 0
def check(name, got, want):
    global fails
    got = [(t, i, round(fp, 2), m) for t, i, fp, m in got] if isinstance(got, list) and got and isinstance(got[0], tuple) else got
    ok = got == want
    if not ok: fails += 1
    print(f"{name:30s} {'OK ' if ok else 'FAIL'}\n   got  {got}\n   want {want}\n" if not ok else f"{name:30s} OK")

# --- ANET replay: long stock, entry 189.60 -> rungs +4/+8/+12/+16 = 197.18/204.77/212.35/219.94 ---
g = rungs({"structure": "long_equity"}, 189.60)
# gap open 212.91, high 214.89, pulled back to 204.77 (the user's exact ANET sequence)
check("ANET gap + pullback",
      plan_fires(g, fpeak=214.89, apeak=191.01, now=204.77, sopen=212.91, tp_fired=[], cl_fired=[]),
      [("take", 0, 212.91, "open"),     # L1 gapped above its rung -> filled the open print
       ("take", 1, 204.77, "clear"),    # L2 static -> its own rung
       ("take", 2, 212.91, "trail")])   # L3 frontier -> the LEVEL-1 EXIT PRICE (the gap open). L4 runner.

# still pinned at the high (no pullback yet) -> L2/L3 clear at their own static rungs
check("ANET at the high",
      plan_fires(g, fpeak=214.89, apeak=210.0, now=214.89, sopen=212.91, tp_fired=[], cl_fired=[]),
      [("take", 0, 212.91, "open"), ("take", 1, 204.77, "clear"), ("take", 2, 212.35, "clear")])

# NON-gap: touched R1 only (+4%) then faded -> just the 20% at its rung
check("normal touch R1 then fade",
      plan_fires(g, fpeak=197.5, apeak=189.60, now=190.0, sopen=190.0, tp_fired=[], cl_fired=[]),
      [("take", 0, 197.18, "clear")])

# NON-gap trail: push 50% from R1 toward R2 then fall back to R1 -> L2 trails to the level-1 rung (197.18)
check("normal push R1->R2, fall back",
      plan_fires(g, fpeak=201.0, apeak=195.0, now=197.18, sopen=190.0, tp_fired=[], cl_fired=[]),
      [("take", 0, 197.18, "clear"), ("take", 1, 197.18, "trail")])

# cut-loss: long breaks -3% and -6% intraday (low print), even on a bounce
gc = rungs({"structure": "long_equity"}, 100.0)   # cl = 97/94/91/88
check("long cut-loss L1/L2 on the low",
      plan_fires(gc, fpeak=100.5, apeak=93.5, now=95.0, sopen=99.0, tp_fired=[], cl_fired=[]),
      [("cut", 0, 97.0, "stop"), ("cut", 1, 94.0, "stop")])

# short index (fav=lo): entry 100, falls to 97.5 -> take profit R1/R2 as it drops
gs = rungs({"structure": "short_index"}, 100.0)   # tp = 99/98/97/96
check("short take-profit as it falls",
      plan_fires(gs, fpeak=97.5, apeak=100.2, now=97.5, sopen=99.5, tp_fired=[], cl_fired=[]),
      [("take", 0, 99.0, "clear"), ("take", 1, 98.0, "clear")])

# already fired [0,1,2] (ANET runner) -> nothing new unless R4 (219.94) pushes
check("ANET runner, no new fire",
      plan_fires(g, fpeak=214.89, apeak=204.0, now=198.0, sopen=210.0, tp_fired=[0, 1, 2], cl_fired=[]),
      [])

# --- profit-lock ratchet: arm >+$2500, stop at -$1000 ---
check("lock: peaked 2736, now -1200 -> STOP", profit_lock(2736, -1200), True)
check("lock: peaked 2736, now +200  -> hold", profit_lock(2736, 200), False)
check("lock: peaked 1800, now -1500 -> hold (never armed)", profit_lock(1800, -1500), False)
check("lock: peaked 3000, now exactly -1000 -> STOP", profit_lock(3000, -1000), True)

# --- breakeven stop: after R1, a drift back to entry flattens the balance at entry ---
gL = rungs({"structure": "long_equity"}, 360.99)   # PANW: long, fav=hi
# PANW real case: R1 banked, gapped open 349.87 below entry, rallied to 361.47, now 359.41 back at entry
check("BE PANW: back to entry -> fill entry", breakeven_stop(gL, 360.99, 359.41, 361.47, 349.0, 349.87, [0]), (True, 360.99))
check("BE not armed (no R1)",               breakeven_stop(gL, 360.99, 359.41, 361.47, 349.0, 349.87, []), (False, None))
check("BE still above entry -> hold",       breakeven_stop(gL, 360.99, 366.0, 367.0, 361.0, 362.0, [0]), (False, None))
check("BE gapped fully below, never traded to entry -> fill open",
      breakeven_stop(gL, 360.99, 340.0, 352.0, 338.0, 351.0, [0]), (True, 351.0))
gS = rungs({"structure": "short_index"}, 100.0)     # short: fav=lo, back to entry = value/price rose to entry
check("BE short: rose back to entry -> fill entry", breakeven_stop(gS, 100.0, 100.5, 101.0, 99.0, 99.5, [0]), (True, 100.0))
check("BE short: still below entry -> hold",        breakeven_stop(gS, 100.0, 97.0, 98.0, 96.0, 97.5, [0]), (False, None))
# graduated: after the 3rd take-profit, the runner's stop tightens from entry to R2 (2nd take-profit)
gL100 = rungs({"structure": "long_equity"}, 100.0)   # tp = 104/108/112/116
check("R2-stop long: 3 fired, back to R2 -> fill R2", breakeven_stop(gL100, 100.0, 107.0, 113.0, 104.0, 112.0, [0,1,2]), (True, 108.0))
check("R2-stop long: 3 fired, still above R2 -> hold", breakeven_stop(gL100, 100.0, 109.0, 113.0, 108.5, 112.0, [0,1,2]), (False, None))
check("R2-stop short: 3 fired, rose back to R2 -> fill R2", breakeven_stop(gS, 100.0, 98.5, 99.0, 96.0, 97.0, [0,1,2]), (True, 98.0))  # tp[1]=98 (KRE case)
check("R2-stop short: 3 fired, still below R2 -> hold", breakeven_stop(gS, 100.0, 97.5, 98.0, 96.0, 97.0, [0,1,2]), (False, None))

# --- cut-loss ladder is DISABLED once a take-profit level is banked (breakeven stop replaces it) ---
gcl = rungs({"structure": "long_equity"}, 100.0)    # cl = 97/94/91/88
check("cut-loss fires when NO profit banked",
      plan_fires(gcl, fpeak=100.5, apeak=93.0, now=95.0, sopen=99.0, tp_fired=[], cl_fired=[]),
      [("cut", 0, 97.0, "stop"), ("cut", 1, 94.0, "stop")])
check("cut-loss SUPPRESSED after R1 banked (breakeven stop owns the downside)",
      plan_fires(gcl, fpeak=100.5, apeak=93.0, now=95.0, sopen=99.0, tp_fired=[0], cl_fired=[]),
      [])

print("\n" + ("ALL TESTS PASSED" if fails == 0 else f"{fails} TEST(S) FAILED"))
sys.exit(1 if fails else 0)
