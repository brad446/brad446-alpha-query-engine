"""
allocation/run.py - books allocations under the Trade Allocation Policy and keeps the records (s9, s10).

  python -m allocation.run --order '{"sleeve":"futures","market":"ES","side":"buy","desired":20,"fills":[[20,7740.5]],"date":"2026-10-02"}'
  python -m allocation.run --shadow [--date 2026-10-02]     replay the desk's fills (web/data/order_log.json) against the account
                                                           register - SHADOW mode until go-live (no client accounts exist yet)
  python -m allocation.run --exception "reason" --accounts 2,3 --approved-by "CCO name"     (s9: advance written CCO approval)
  python -m allocation.run --error "what happened" --accounts 3 --correction "made whole by ..."  (s9 error policy)

Files (all under allocation/):
  config/policy.json, config/schedule_a.json, config/accounts.json      inputs (CCO-maintained)
  state.json          rotation pointers per futures market (small-partial + no-reduced-denomination) and the securities residual pointer
  records/YYYY-MM/<record_id>.json + .csv   one worksheet per allocation: inputs, state before/after, every account's target, rule,
                      units/shares, drift, average price (retain 5 years, first 2 readily accessible - s10)
  drift_ledger.json   per month / account / market: the unadjusted .4-.6 fractions (s4 month-end true-up)
  exceptions.json, errors.json                                          s9 logs
"""
from __future__ import annotations
import argparse, csv, json, math, sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from allocation import engine  # noqa: E402

CFG = HERE / "config"; REC = HERE / "records"; STATE = HERE / "state.json"; DRIFT = HERE / "drift_ledger.json"
EXC = HERE / "exceptions.json"; ERR = HERE / "errors.json"; SHADOW_DONE = HERE / "shadow_processed.json"
DESK = HERE.parent / "web" / "data"


def jload(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def jsave(p: Path, obj):
    p.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")


def load_inputs():
    return jload(CFG / "policy.json", {}), jload(CFG / "schedule_a.json", {"markets": {}}), jload(CFG / "accounts.json", {"accounts": []})


def book(order: dict, source: dict | None = None) -> dict:
    """allocate one executed order, persist the worksheet, the new rotation state and the drift entries. Returns the record."""
    policy, sched, reg = load_inputs()
    state = jload(STATE, {})
    rec, new_state = engine.allocate(order, reg["accounts"], sched, state)
    month = order["date"][:7]; (REC / month).mkdir(parents=True, exist_ok=True)
    n = len(list((REC / month).glob("*.json"))) + 1
    rid = f"AL-{order['date'].replace('-', '')}-{n:04d}"
    rec.update(record_id=rid, booked_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"), mode=reg.get("mode", "TEST"),
               policy_status=policy.get("status"), source=source or {},
               register=reg["accounts"],                                                   # snapshots: the review recomputes from these
               schedule_entry=sched["markets"].get(order.get("market")) if order["sleeve"] == "futures" else None)
    jsave(REC / month / f"{rid}.json", rec)
    with open(REC / month / f"{rid}.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["record_id", rid, "procedure", rec["procedure"], "avg_price", rec["avg_price"], "filled", rec["filled"], "desired", order["desired"]])
        w.writerow(["seq", "account", "proprietary", "weight", "target", "appropriate", "rule", "allocated", "drift", "price"])
        for r in rec["rows"]:
            w.writerow([r["seq"], r["id"], r["prop"], r["weight"], r.get("target", ""), r.get("appropriate", ""), r["rule"], r["alloc"], r["drift"], r["price"]])
    jsave(STATE, new_state)
    if order["sleeve"] == "futures":                                  # s4 drift ledger (signed: + = account owed units, - = ahead)
        dl = jload(DRIFT, {})
        for r in rec["rows"]:
            if abs(r["drift"]) > 1e-9:
                k = dl.setdefault(month, {}).setdefault(r["id"], {}).setdefault(order["market"], {"drift": 0.0, "records": []})
                k["drift"] = round(k["drift"] + r["drift"] * (1 if order["side"] == "buy" else -1), 6); k["records"].append(rid)
        jsave(DRIFT, dl)
    return rec


# ----------------------------------------------------------------------------------------------------------------------- shadow mode
def desk_to_orders(date: str) -> list[tuple[dict, dict]]:
    """Turn the desk's fills on `date` into block orders for the account register. The desk book is the proprietary account's
    trading level (its $1.25M NAV); every account takes the same fraction of its own trading level / NLV:
       block units = desk qty (in allocation units) x total trading level / desk NAV      (futures, rounded to whole units)
       block shares = desk qty x total NLV / desk NAV                                      (securities, rounded to whole shares)
    Option contracts on securities are allocated like shares (whole contracts). Futures SPREADS booked as one record on the desk
    (contract + contract2) are SKIPPED here: live, each leg is its own bunched order."""
    _, sched, reg = load_inputs()
    desk_nav = next((float(a["trading_level"]) for a in reg["accounts"] if a["id"] == "AQI-PROP"), 1250000.0)
    tl = sum(float(a["trading_level"]) for a in engine_accounts(reg, date, "trading_level"))
    nlv = sum(float(a["nlv"]) for a in engine_accounts(reg, date, "nlv"))
    pos = {p["id"]: p for p in jload(DESK / "option_positions.json", [])}
    out = []
    for o in jload(DESK / "order_log.json", []):
        if o.get("date") != date or o.get("status") != "filled":
            continue
        p = pos.get(o["id"], {}); qty = float(o.get("qty") or 0); px = float(o.get("px") or 0)
        if qty <= 0:
            continue
        side = trade_side(o)
        src = {"desk_ts": o["ts"], "desk_id": o["id"], "desk_action": o["action"], "desk_qty": qty, "desk_px": px, "desk_kind": o.get("kind")}
        if p.get("asset_class") in ("future", "future_option"):
            if p.get("contract2") or p.get("asset_class") == "future_option":
                src["skipped"] = "futures spread / futures option - allocate per leg when live"; out.append((None, src)); continue
            root = __import__("re").match(r"[A-Z]+", str(p.get("contract") or p.get("ticker") or "").replace("=F", "")).group(0)
            root = root[:-1] if root not in sched["markets"] and root[:-1] in sched["markets"] else root
            m = sched["markets"].get(root)
            if not m:
                src["skipped"] = f"market {root} not on Schedule A"; out.append((None, src)); continue
            units = qty * m["ratio"] * tl / desk_nav
            out.append(({"sleeve": "futures", "market": root, "side": side, "desired": max(1, round(units)),
                         "fills": [[max(1, round(units)), px]], "date": date}, src))
        else:
            shares = max(1, round(qty * nlv / desk_nav))
            stock = p.get("structure") in ("long_equity", "short_index") or not p.get("structure")
            sym = (p.get("ticker") or o["id"]) if stock else f"{p.get('ticker', '')} {p.get('structure', 'option')} {p.get('expiry', '')} "                   f"{'/'.join(str(k) for k in (p.get('long_strike') or p.get('strike'), p.get('short_strike')) if k)}".strip()
            out.append(({"sleeve": "securities", "symbol": sym, "instrument": "stock" if stock else "option", "side": side, "desired": shares,
                         "fills": [[shares, px]], "date": date}, src))
    return out


OPENING = ("buy", "add", "open", "strike")


def trade_side(o: dict) -> str:
    """buy/sell of the desk fill: OPEN a long = buy, open a short = sell; CLOSE (trim/cut/sell/cover) a long = sell, a short = buy.
    An explicit 'Sell' / 'Cover' side on the row wins. ('sell' on a Short position = sell to open.)"""
    act, side = o.get("action"), o.get("side")
    if side == "Sell":
        return "sell"
    if side == "Cover":
        return "buy"
    opening = act in OPENING or (act == "sell" and side == "Short")
    long_ = side != "Short"
    return ("buy" if long_ else "sell") if opening else ("sell" if long_ else "buy")


def engine_accounts(reg, date, basis):
    return [a for a in reg["accounts"] if a.get("status", "open") == "open" and str(a.get("opened", "")) <= date]


def shadow(date: str) -> list[dict]:
    done = set(jload(SHADOW_DONE, []))
    booked = []
    for order, src in desk_to_orders(date):
        key = f"{src['desk_ts']}|{src['desk_id']}|{src['desk_action']}|{src['desk_qty']}"
        if key in done:
            continue
        if order is None:
            booked.append({"skipped": src}); done.add(key); continue
        rec = book(order, src); done.add(key)
        booked.append({"record_id": rec["record_id"], "procedure": rec["procedure"], "order": order,
                       "alloc": {r["id"]: r["alloc"] for r in rec["rows"]}})
    jsave(SHADOW_DONE, sorted(done))
    return booked


def log_event(path: Path, entry: dict):
    L = jload(path, []); entry["logged_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S"); L.append(entry); jsave(path, L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--order"); ap.add_argument("--shadow", action="store_true"); ap.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    ap.add_argument("--exception"); ap.add_argument("--error"); ap.add_argument("--accounts", default="")
    ap.add_argument("--approved-by", default=""); ap.add_argument("--correction", default="")
    a = ap.parse_args()
    if a.order:
        rec = book(json.loads(a.order), {"manual": True})
        print(rec["record_id"], rec["procedure"], {r["id"]: r["alloc"] for r in rec["rows"]})
    elif a.shadow:
        for b in shadow(a.date):
            print(json.dumps(b)[:300])
    elif a.exception:
        if not a.approved_by:
            sys.exit("s9: a departure needs the CCO's ADVANCE written approval - pass --approved-by")
        log_event(EXC, {"reason": a.exception, "accounts": a.accounts, "approved_by": a.approved_by})
        print("exception logged")
    elif a.error:
        log_event(ERR, {"error": a.error, "accounts": a.accounts, "correction": a.correction})
        print("error logged")
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
