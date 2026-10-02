"""
allocation/engine.py - the AlphaQuery Trade Allocation Policy as code (Brad 2026-10-02: "bring in this policy for our trade allocation
model that will need to be done for all transactions once we go live").

Every procedure is a PURE function of (accounts, quantities, fills, rotation state BEFORE the order) and returns the allocation plus a
worksheet, so the CCO's monthly review (allocation/review.py) can recompute any record from its stored inputs and prove it matches.
Section numbers refer to the policy document.

  Futures / commodity interests (RCM -> [FCM]), in ALLOCATION UNITS (Schedule A: micro/mini where listed):
    full fill      pro rata by TRADING LEVEL; rounding: <=.4 down, >=.6 up, .4-.6 left unadjusted (whole part + DRIFT ledger, trued up at
                   month end); an account with an addition/withdrawal settling today uses standard rounding (.5 up)            (s4)
    no reduced     accounts whose share rounds to 0 take single contracts by ROTATION on sequence number (pointer per market)  (s4)
    small partial  fill < participating accounts: by sequence number from the first account that did NOT take part in the previous
                   small partial fill (pointer per market); each takes its full appropriate amount until exhausted          (s5)
    partial        fill >= participating accounts: pro rata, standard rounding, at least 1 each, reduce the pro-rata quantity until
                   it fits, residual like-sized-equal else one at a time lowest->highest sequence to accounts not yet full    (s5)
  Securities (IBKR block, pre-set profile): pro rata by NET LIQUIDATION VALUE, whole shares, residual shares lowest->highest sequence
                   ROTATING over time (pointer); partial fills on the same basis                                              (s6)
  Proprietary / principal accounts: same pro-rata terms and the same average price; in ANY partial fill clients are allocated first,
                   proprietary accounts only from what is left                                                                (s7)
  Every account receives the block's average price (s4, s6). Records -> allocation/records/ (5-year retention, s10).
"""
from __future__ import annotations
import math
from copy import deepcopy

EPS = 1e-9


# ----------------------------------------------------------------------------------------------------------------------- accounts
def effective_accounts(accounts: list[dict], date: str, basis: str) -> list[dict]:
    """Open accounts on `date` (funded + authorized = opened <= date), weight = basis ('trading_level' | 'nlv') + flows settled <= date.
    `special` = an addition/withdrawal settles on `date` (s4/s8: standard rounding for that account that day)."""
    out = []
    for a in accounts:
        if a.get("status", "open") != "open" or str(a.get("opened", "")) > date:
            continue
        w = float(a[basis]) + sum(float(f["amount"]) for f in a.get("flows", []) if str(f["settle"]) <= date and f.get("basis", basis) == basis)
        if w <= 0:
            continue
        out.append({"seq": int(a["seq"]), "id": a["id"], "w": w, "prop": bool(a.get("proprietary")),
                    "special": any(str(f["settle"]) == date for f in a.get("flows", []))})
    seqs = [x["seq"] for x in out]
    assert len(seqs) == len(set(seqs)), "duplicate sequence numbers"
    return sorted(out, key=lambda x: x["seq"])


def _targets(q: float, accts: list[dict]) -> dict[int, float]:
    W = sum(a["w"] for a in accts)
    return {a["seq"]: (q * a["w"] / W if W > 0 else 0.0) for a in accts}


def _rotation(seqs: list[int], start: int | None) -> list[int]:
    """sequence numbers in ascending order beginning at the first seq >= start (wrapping)."""
    s = sorted(seqs)
    if start is None:
        return s
    i = next((k for k, x in enumerate(s) if x >= start), 0)
    return s[i:] + s[:i]


def _next_after(seqs: list[int], last: int) -> int:
    s = sorted(seqs)
    nxt = [x for x in s if x > last]
    return nxt[0] if nxt else s[0]


# ----------------------------------------------------------------------------------------------------------------------- rounding
def policy_round(t: float, special: bool):
    """s4 rounding for a FULL futures allocation -> (units, rule, drift). drift = unadjusted fraction (mid band only)."""
    fl = math.floor(t + EPS); f = t - fl
    if special:
        return fl + (1 if f >= 0.5 - EPS else 0), "standard .5 (flow settles today)", 0.0
    if f <= 0.4 + EPS:
        return fl, "<=.4 down", 0.0
    if f >= 0.6 - EPS:
        return fl + 1, ">=.6 up", 0.0
    return fl, ".4-.6 unadjusted (drift)", f


def std_round(t: float) -> int:
    return math.floor(t + 0.5 + EPS)


def _residual(R: int, alloc: dict, full: dict, accts: list[dict], order: list[int], steps: list) -> int:
    """s5 residual rule: like-sized accounts the same number where possible, else one at a time, in `order`, to accounts not yet
    holding their full allocation (falls back to everyone in `order` if all are full). Returns the leftover (0)."""
    w = {a["seq"]: a["w"] for a in accts}
    while R > 0:
        cands = [s for s in order if alloc[s] < full[s] - EPS] or list(order)
        s0 = cands[0]; group = [s for s in cands if abs(w[s] - w[s0]) < EPS]
        if 1 < len(group) <= R:
            for s in group:
                alloc[s] += 1
            R -= len(group); steps.append({"residual": "like-sized group", "seqs": group})
        else:
            alloc[s0] += 1; R -= 1; steps.append({"residual": "one", "seq": s0})
    return R


# ----------------------------------------------------------------------------------------------------------------------- futures
def futures_full(Q: int, accts: list[dict], reduced: bool, rot_ptr: int | None):
    """s4 full fill of Q allocation units. Returns (alloc, rows, steps, new_rot_ptr)."""
    tg = _targets(Q, accts); steps = []
    rows = {a["seq"]: dict(zip(("alloc", "rule", "drift"), policy_round(tg[a["seq"]], a["special"]))) for a in accts}
    alloc = {s: r["alloc"] for s, r in rows.items()}
    if sum(alloc.values()) > Q:                                            # rounding over-allocates -> reduce the pro-rata quantity
        q = float(Q)
        while sum(alloc.values()) > Q and q > 0:
            q = round(q - 0.05, 6); t2 = _targets(q, accts)
            rows = {a["seq"]: dict(zip(("alloc", "rule", "drift"), policy_round(t2[a["seq"]], a["special"]))) for a in accts}
            alloc = {s: r["alloc"] for s, r in rows.items()}
        steps.append({"reduced_quantity": q})
    R = Q - sum(alloc.values()); new_ptr = rot_ptr
    if R > 0:
        if not reduced:                                                    # no smaller contract: zero-share accounts rotate first
            zeros = [s for s in _rotation([a["seq"] for a in accts], rot_ptr) if alloc[s] == 0]
            for s in zeros:
                if R <= 0:
                    break
                alloc[s] += 1; R -= 1; steps.append({"rotation": "no reduced denomination", "seq": s}); new_ptr = _next_after([a["seq"] for a in accts], s)
        if R > 0:
            full = {s: math.ceil(tg[s] - EPS) for s in alloc}
            _residual(R, alloc, full, accts, sorted(alloc), steps)
    out_rows = []
    for a in accts:
        s = a["seq"]; r = rows[s]
        drift = (tg[s] - alloc[s]) if r["rule"].startswith(".4-.6") else 0.0
        out_rows.append({"seq": s, "id": a["id"], "prop": a["prop"], "weight": a["w"], "target": round(tg[s], 6), "rule": r["rule"],
                         "alloc": alloc[s], "drift": round(drift, 6)})
    assert sum(alloc.values()) == Q, "futures full fill does not conserve quantity"
    return alloc, out_rows, steps, new_ptr


def futures_partial(F: int, D: int, accts: list[dict], reduced: bool, ptrs: dict):
    """s5 partial fill: F units obtained of D desired. Clients first, proprietary from what is left (s7). ptrs = {'small': seq, 'rot': seq}."""
    full_alloc, _, _, _ = futures_full(D, accts, reduced, ptrs.get("rot"))          # each account's appropriate (full) amount
    clients = [a for a in accts if not a["prop"]]; props = [a for a in accts if a["prop"]]
    alloc = {a["seq"]: 0 for a in accts}; steps = []; new = dict(ptrs)
    left = F
    for grp, label in ((clients, "clients"), (props, "proprietary")):
        if not grp or left <= 0:
            continue
        want = sum(full_alloc[a["seq"]] for a in grp)
        q = min(left, want)
        if q <= 0:
            continue
        if q == want:                                                       # the group's whole appropriate amount fits
            for a in grp:
                alloc[a["seq"]] = full_alloc[a["seq"]]
            steps.append({"group": label, "procedure": "full appropriate amounts", "units": q})
        elif q < len(grp):                                                  # SMALL partial: sequence rotation
            order = _rotation([a["seq"] for a in grp], new.get("small"))
            rem = q; last = None
            for s in order:
                if rem <= 0:
                    break
                take = min(full_alloc[s], rem)
                if take <= 0:
                    continue
                alloc[s] = take; rem -= take; last = s
            if last is not None:
                new["small"] = _next_after([a["seq"] for a in accts], last)
            steps.append({"group": label, "procedure": "small partial (rotation)", "units": q, "order": order, "next_start": new.get("small")})
        else:                                                               # PARTIAL: pro rata, standard rounding, min 1, reduce, residual
            tg = _targets(q, grp); qq = float(q)
            a1 = {s: max(1, std_round(t)) for s, t in tg.items()}
            while sum(a1.values()) > q and qq > 0:
                qq = round(qq - 0.05, 6); t2 = _targets(qq, grp); a1 = {s: max(1, std_round(t)) for s, t in t2.items()}
            sub = []
            _residual(q - sum(a1.values()), a1, {a["seq"]: full_alloc[a["seq"]] for a in grp}, grp, sorted(a1), sub)
            for s, v in a1.items():
                alloc[s] = v
            steps.append({"group": label, "procedure": "partial (pro rata, std round, min 1)", "units": q, "reduced_quantity": qq if qq != q else None, "residual": sub})
        left -= sum(alloc[a["seq"]] for a in grp)
    rows = [{"seq": a["seq"], "id": a["id"], "prop": a["prop"], "weight": a["w"], "appropriate": full_alloc[a["seq"]], "alloc": alloc[a["seq"]],
             "rule": "partial", "drift": 0.0} for a in accts]
    assert sum(alloc.values()) == F, "futures partial fill does not conserve quantity"
    return alloc, rows, steps, new


# ----------------------------------------------------------------------------------------------------------------------- securities
def securities(F: int, D: int, accts: list[dict], ptr: int | None):
    """s6 (+ s7): whole shares pro rata by NLV; residual shares lowest->highest sequence from the rotation pointer. Partial (F < D):
    clients first on the same pro-rata basis, proprietary from what is left. Returns (alloc, rows, steps, new_ptr)."""
    steps = []; new_ptr = ptr
    def prorata(q, grp, p):
        tg = _targets(q, grp); al = {s: math.floor(t + EPS) for s, t in tg.items()}
        R = q - sum(al.values()); order = _rotation([a["seq"] for a in grp], p); last = None
        while R > 0:
            for s in order:
                if R <= 0:
                    break
                al[s] += 1; R -= 1; last = s
        return al, tg, last
    full, tg_full, _ = prorata(D, accts, ptr)
    if F == D:
        alloc, tg, last = prorata(F, accts, ptr)
        if last is not None:
            new_ptr = _next_after([a["seq"] for a in accts], last)
        steps.append({"procedure": "full block, pro rata by NLV", "residual_from": ptr, "next_start": new_ptr})
    else:
        alloc = {a["seq"]: 0 for a in accts}; left = F; tg = {}
        for grp, label in (([a for a in accts if not a["prop"]], "clients"), ([a for a in accts if a["prop"]], "proprietary")):
            if not grp or left <= 0:
                continue
            q = min(left, sum(full[a["seq"]] for a in grp))
            al, t, last = prorata(q, grp, new_ptr)
            alloc.update(al); tg.update(t); left -= q
            if last is not None:
                new_ptr = _next_after([a["seq"] for a in accts], last)
            steps.append({"group": label, "procedure": "partial block, pro rata by NLV", "shares": q})
    rows = [{"seq": a["seq"], "id": a["id"], "prop": a["prop"], "weight": a["w"], "target": round(tg.get(a["seq"], 0.0), 6),
             "appropriate": full[a["seq"]], "alloc": alloc[a["seq"]], "rule": "whole shares + rotating residual", "drift": 0.0} for a in accts]
    assert sum(alloc.values()) == F, "securities allocation does not conserve quantity"
    return alloc, rows, steps, new_ptr


# ----------------------------------------------------------------------------------------------------------------------- one order
def avg_price(fills: list[list[float]]) -> float | None:
    q = sum(f[0] for f in fills)
    return round(sum(f[0] * f[1] for f in fills) / q, 6) if q else None


def allocate(order: dict, accounts: list[dict], schedule_a: dict, state: dict) -> tuple[dict, dict]:
    """order = {sleeve: 'futures'|'securities', market (root, futures) | symbol (securities), side, desired (units/shares),
    fills: [[qty, px], ...], date: 'YYYY-MM-DD'}. Returns (record, new_state). Pure: state is not mutated."""
    st = deepcopy(state); date = order["date"]; fills = order["fills"]
    F = int(round(sum(f[0] for f in fills))); D = int(order["desired"])
    assert 0 < F <= D, "filled quantity must be 1..desired"
    rec = {"order": deepcopy(order), "filled": F, "avg_price": avg_price(fills), "state_before": deepcopy(state)}
    if order["sleeve"] == "futures":
        m = schedule_a["markets"][order["market"]]
        accts = effective_accounts(accounts, date, "trading_level")
        key = order["market"]; ptrs = st.setdefault("futures", {}).setdefault(key, {"small": None, "rot": None})
        if F == D:
            alloc, rows, steps, ptrs["rot"] = futures_full(F, accts, m["reduced"], ptrs.get("rot")); proc = "futures full fill (s4)"
        else:
            alloc, rows, steps, newp = futures_partial(F, D, accts, m["reduced"], ptrs); ptrs.update(newp)
            proc = "futures small partial (s5)" if F < len(accts) else "futures partial (s5)"
        rec.update(unit=m["unit"], reduced=m["reduced"], avg_price_available=m.get("avg_price", True))
    else:
        accts = effective_accounts(accounts, date, "nlv")
        p = st.setdefault("securities", {}).get("ptr")
        alloc, rows, steps, newp = securities(F, D, accts, p); st["securities"]["ptr"] = newp
        proc = "securities block (s6)" if F == D else "securities partial block (s6/s7)"
    for r in rows:
        r["price"] = rec["avg_price"]
    rec.update(procedure=proc, accounts=accts, rows=rows, steps=steps, state_after=deepcopy(st))
    return rec, st
