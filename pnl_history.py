"""
pnl_history.py — per-trade DAILY P&L ledger (day 1 = entry day's close … until the trade completes)
================================================================================================
Brad (2026-09-16): "a chart mechanism for each active trade that is P&L daily and runs the duration
of days since the trade was active — once placed, its closing P&L on that day is day 1, and so on
until the trade is completed."

Two sources, one ledger (web/data/pnl_history.json):
  1. LIVE MARKS (going forward, every trade incl. options): each mark-chain pass upserts today's point
     for every position on the book — {pnl (realized-to-date + open at the mark), open, rlz, qty, mark}.
     Re-written on every pass, so the LAST pass of the day (16:00) stands as that day's close.
     Fully-closed trades get one final point on their exit date: pnl = realized, qty 0.
  2. BACKFILL (equities / short stock only): days between open_dt and yesterday that have no point are
     reconstructed EXACTLY from settled daily closes + the blotter's trim/cut history for that id:
       qty(d) = orig_qty − Σ closing-fill qty through d · rlz(d) = Σ realized of those fills
       open(d) = (close_d − entry) × qty(d) × mult × (+1 long / −1 short) · pnl = rlz + open
     Option structures have no price history on yfinance — they are NOT backfilled; their series
     starts at the first recorded mark (hist_from), honestly tagged on the page.

Runs in the mark chain after live_protocol.py (needs trading_book.json), before aqi_trading.py.
"""
import json, sys
from pathlib import Path
from collections import defaultdict
import pandas as pd

import vehicle as _veh                                    # LIVE desk or frozen DEMO (vehicle.py)
D = _veh.desk_dir()
NOW = pd.Timestamp.now(tz="America/New_York")
TODAY = NOW.strftime("%Y-%m-%d"); HHMM = NOW.strftime("%H:%M")
CLOSING = ("sell", "trim", "cut", "cover")
EQUITY = ("long_equity", "short_index")


def load(name, dflt):
    p = D / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else dflt


book = load("trading_book.json", {}); live = book.get("live", [])
spec = {p["id"]: p for p in load("option_positions.json", [])}
ol = load("order_log.json", [])
H = load("pnl_history.json", {}).get("trades", {})

# closing fills per id (for exit dates + the qty/realized walk-forward)
fills = defaultdict(list)
for o in ol:
    if o.get("action") in CLOSING and o.get("id"):
        fills[o["id"]].append(o)
for k in fills:
    fills[k].sort(key=lambda o: o.get("ts", ""))
exit_ts = {k: v[-1]["ts"] for k, v in fills.items()}

# non-USD contracts (HSI / MHI in HKD): points stored before 2026-10-27 were in the contract currency - converted to USD once
for pid, rec in H.items():
    fx = float(spec.get(pid, {}).get("fx_usd") or 1)
    if fx != 1 and not rec.get("usd"):
        for v in rec.get("days", {}).values():
            for f in ("pnl", "open", "rlz"):
                if v.get(f) is not None: v[f] = round(v[f] * fx)
        rec["usd"] = True

# ── 0) round trips (2026-11-18): live_desk now gives each round trip of a symbol its own id (latest = L_<sym>, earlier = L_<sym>__YYYYMMDD).
# A record that was kept under the merged id is split once: days before the latest trade's open date leave L_<sym>. Option / futures MARK
# points move to the earlier trade whose dates cover them (realized of the trades closed before it taken out, so the level is that trade's
# own); a day two trades share is dropped rather than guessed. Equity days are not moved - section 2 rebuilds them exactly from closes.
# Reconstructed 'close' points from the merged record are dropped: they priced earlier days with the later trade's entry and size.
_exit = {}
for o in ol:
    if o.get("id"): _exit[o["id"]] = max(_exit.get(o["id"], ""), o.get("ts", "")[:10])
for pid, sp in spec.items():
    rec = H.get(pid); nd = sp.get("open_dt") or ""
    if "__" in pid or not rec or not nd or (rec.get("open_dt") or "") >= nd:
        continue
    olds = sorted((s for s in spec.values() if s["id"].startswith(pid + "__")), key=lambda s: s.get("open_dt") or "")
    rng = [(s["id"], s.get("open_dt") or "", _exit.get(s["id"], s.get("open_dt") or ""), float(s.get("realized") or 0)) for s in olds]
    moved = 0
    for d, v in sorted(rec["days"].items()):
        if d >= nd: continue
        if rec.get("structure") in EQUITY or v.get("src") == "close": continue
        cov = [r for r in rng if r[1] <= d <= r[2]]
        if len(cov) != 1: continue
        oid, o0 = cov[0][0], cov[0][1]
        before = round(sum(r[3] for r in rng if r[2] < o0))
        osp = spec[oid]
        orec = H.setdefault(oid, {"sym": osp.get("sym", ""), "side": osp.get("side", ""), "kind": rec.get("kind", ""), "open_dt": o0,
                                  "structure": osp.get("structure", ""), "days": {}})
        nv = dict(v)
        for f in ("pnl", "rlz"):
            if nv.get(f) is not None: nv[f] = round(nv[f] - before)
        orec["days"].setdefault(d, nv); moved += 1
    rec["days"] = {d: v for d, v in rec["days"].items() if d >= nd}
    rec["open_dt"] = nd
    for f in ("final", "exit_dt"): rec.pop(f, None)
    print(f"pnl_history: {pid} split - latest trade opens {nd}; {len(olds)} earlier trade(s), {moved} mark point(s) moved")

# ── 1) live marks → today's point (and the final point for closed trades) ─────────────────────
n_live = n_final = 0
for p in live:
    pid = p.get("id")
    if not pid:
        continue
    sp = spec.get(pid, {})
    rec = H.setdefault(pid, {"sym": p.get("sym", ""), "side": p.get("side", "Long"), "kind": p.get("kind", ""),
                             "open_dt": sp.get("open_dt") or ((p.get("fills") or [{}])[0].get("dt", "") or TODAY)[:10],
                             "structure": sp.get("structure", ""), "days": {}})
    rec["sym"] = p.get("sym", rec["sym"]); rec["side"] = p.get("side", rec.get("side")); rec["structure"] = sp.get("structure", rec.get("structure", ""))
    rlz = round(p.get("realized") or 0)
    if p.get("closed"):
        xd = (exit_ts.get(pid) or TODAY)[:10]
        # a final is re-stamped when the ledger restates the realized (2026-10-27: grain / cotton fills were in cents - CTZ6 final +220,475 -> +2,180)
        if not rec.get("final") or (rec["days"].get(xd) or {}).get("rlz") != rlz:
            # drop any provisional mark points after the exit day, stamp the final point on the exit day
            rec["days"] = {d: v for d, v in rec["days"].items() if d <= xd}
            rec["days"][xd] = {"pnl": rlz, "open": 0, "rlz": rlz, "qty": 0, "mark": None, "ts": (exit_ts.get(pid) or "")[11:16], "src": "final"}
            rec["final"] = True; rec["exit_dt"] = xd; n_final += 1
        continue
    qty = int(sp.get("shares") or sp.get("contracts") or 0)
    try:
        mk = float(str(p.get("mark", "")).replace("$", "").replace(",", "").split(" ")[0])
    except Exception:
        mk = None
    rec["days"][TODAY] = {"pnl": round(p.get("pnl") or 0), "open": round(p.get("open_pnl") or 0), "rlz": rlz,
                          "qty": qty, "mark": mk, "ts": HHMM, "src": "mark"}
    rec.pop("final", None); n_live += 1

# ── 2) backfill equity legs from settled closes (missing days only) ──────────────────────────────
need = {}   # id -> (ticker, start, end)
for pid, rec in H.items():
    sp = spec.get(pid, {})
    tk = sp.get("ticker") or ""
    if rec.get("structure") not in EQUITY or sp.get("asset_class") == "future" or not tk or "-" in tk or "=F" in tk:
        continue                                          # futures / synthetic spread tickers have no yfinance daily history
    start = rec.get("open_dt") or ""
    end = rec.get("exit_dt") if rec.get("final") else (NOW - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    if not start or start > end:
        continue
    need[pid] = (sp["ticker"], start, end)

n_back = 0
if need:
    import yfinance as yf
    import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
    tks = sorted({t for t, _, _ in need.values()})
    d0 = min(s for _, s, _ in need.values())
    px = yf.download(tks, start=d0, end=(NOW + pd.Timedelta(days=1)).strftime("%Y-%m-%d"), interval="1d",
                     progress=False, auto_adjust=False, group_by="ticker", threads=True)
    def closes(tk):
        try:
            s = px[tk]["Close"] if isinstance(px.columns, pd.MultiIndex) else px["Close"]
            s = s.dropna(); return {str(i.date()): float(v) for i, v in s.items()}
        except Exception:
            return {}
    CL = {t: closes(t) for t in tks}
    for pid, (tk, start, end) in need.items():
        rec = H[pid]; sp = spec[pid]
        cl = CL.get(tk, {})
        if not cl:
            continue
        e = float(sp.get("entry_prem") or 0); mult = float(sp.get("mult") or 1)
        sign = 1 if (sp.get("side") or rec.get("side")) == "Long" else -1
        oq = int(sp.get("orig_qty") or sp.get("shares") or 0)
        cal = [d for d in sorted(cl) if start <= d <= end]
        for dstr in cal:
            if dstr in rec["days"] and rec["days"][dstr].get("src") in ("mark", "final"):
                continue                                  # a real mark / the final print beats a reconstruction
            if dstr < TODAY or rec.get("final"):
                done = [o for o in fills.get(pid, []) if o.get("ts", "")[:10] <= dstr]
                qout = sum(int(o.get("qty") or 0) for o in done); rlz = round(sum(float(o.get("realized") or 0) for o in done))
                q = max(0, oq - qout)
                if rec.get("final") and dstr == rec.get("exit_dt"):
                    continue                              # final point already stamped
                opn = round((cl[dstr] - e) * q * mult * sign)
                rec["days"][dstr] = {"pnl": rlz + opn, "open": opn, "rlz": rlz, "qty": q, "mark": round(cl[dstr], 2), "ts": "close", "src": "close"}
                n_back += 1

# ── 3) per-trade summaries (day index, deltas, best/worst day, give-back) ────────────────────────
out = {}
for pid, rec in H.items():
    days = sorted(rec["days"])
    if not days:
        continue
    y = [rec["days"][d]["pnl"] for d in days]
    delta = [y[0]] + [y[i] - y[i - 1] for i in range(1, len(y))]
    peak = -1e18; gb = 0
    for v in y:
        peak = max(peak, v); gb = max(gb, peak - v)
    srcs = [rec["days"][d].get("src") for d in days]
    rec["hist_from"] = next((d for d, s in zip(days, srcs) if s in ("mark", "final")), days[0]) if rec.get("structure") not in EQUITY else days[0]
    rec["summary"] = {"n": len(days), "last": y[-1], "best": max(delta), "worst": min(delta), "giveback": gb,
                      "best_d": days[delta.index(max(delta))], "worst_d": days[delta.index(min(delta))],
                      "reconstructed": sum(1 for s in srcs if s == "close")}
    out[pid] = rec

(D / "pnl_history.json").write_text(json.dumps({"asof": NOW.strftime("%Y-%m-%d %H:%M"), "trades": out}, separators=(",", ":")), encoding="utf-8")
print(f"pnl_history.json: {len(out)} trades · {n_live} marked today · {n_final} finals stamped · {n_back} days reconstructed from closes")
