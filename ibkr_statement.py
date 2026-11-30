"""ibkr_statement.py - IBKR Activity Statements as the LIVE ledger of record for the period they cover (Brad 2026-11-05: "recover the missing
closing fills").

Why: IBKR's API serves executions for TODAY only (reqExecutions / reqCompletedOrders), so any fill live_sync did not see that day is gone from the
API for good - TWS down (2026-11-03 evening: the FGBL closes), overnight fills (PLF7 Oct 29 21:48), an opening fill never captured (MHIV6
Oct 26 23:51), and trades with NO fill at all - option expiries (SKHY / USO Oct 30, code Ep) and assignments (MRVL Nov 3, code A). The
Activity Statement (Client Portal > Performance & Reports > Statements > Activity, CSV, account U****7361) lists every one of them, at IBKR's
own prices.

How it is used (live_desk.build): for each statement file in live/import/*.csv, its Trades rows are the record up to the statement's LAST trade
time (CUT); live_sync's API fills are used only AFTER the cut. Statement rows are per ORDER (partial executions summed at the order's average
price) - not merged with the API's per-execution fills, so nothing is counted twice. Each statement row becomes a fill-shaped record:
exec_id 'stmt:<conid>:<time>:<qty>', source 'IBKR statement', commission = -Comm/Fee (contract currency), perm_id borrowed from the API fill at
the same conid + second when one exists (keeps combo legs grouped).

Daily Trade Reports (Brad 2026-11-07: "the activity statement should be live or in the email"): IBKR emails brad@ a PDF every evening. The Activity
Statements in that mail are the MASTER's (F***73092) and read $0.00 throughout - no trades, NAV or interest - but the Daily Trade Report itemizes every
order allocated to U****7361 with IBKR's time, price and commission. Checked against the Oct 22-Nov 4 CSV: 94 of 94 overlapping orders identical. They
carry no conid and no realized P/L, and NOT expiries, exercises or assignments (no Ep / Ex / A rows) and no interest, so a CSV or Flex statement is still
needed for those. --import turns each PDF into live/import/tradereport_YYYYMMDD.csv so the half-hourly build needs no PDF library. Precedence: statement
CSV, then report rows it does not contain, then API fills after the last report trade.

    python ibkr_statement.py            summary: files, cut, rows, and the trades the API record was missing
    python ibkr_statement.py --import A.pdf [B.pdf ...]     normalize Daily Trade Report PDFs into live/import
"""
import csv, json, re, sys
from pathlib import Path

D = Path(__file__).parent
IMPORT = D / "live" / "import"
SEC = {"Stocks": "STK", "Equity and Index Options": "OPT", "Futures": "FUT", "Options On Futures": "FOP"}


def _num(s):
    try: return float(str(s).replace(",", ""))
    except Exception: return None


def anchor():
    """{capital, carry, thru} from the Activity Statement that starts earliest (and, among those, ends latest): capital = Starting Value + net deposits,
    carry = everything in Change in NAV that is neither trading (Mark-to-Market) nor Commissions - interest, accruals, dividends, fees, FX translation.
    Later statements should start at go-live too, so a new file simply replaces the old one here."""
    from datetime import datetime
    best = None
    for path in (sorted(IMPORT.glob("*.csv")) if IMPORT.exists() else []):
        rows = list(csv.reader(open(path, encoding="utf-8-sig")))
        per = next((r[3] for r in rows if r[:3] == ["Statement", "Data", "Period"]), None)
        nav = {r[2]: _num(r[3]) for r in rows if len(r) > 3 and r[0] == "Change in NAV" and r[1] == "Data"}
        if not per or " - " not in per or "Starting Value" not in nav: continue
        a, b = [datetime.strptime(x.strip(), "%B %d, %Y") for x in per.split(" - ")]
        if best is None or (a, -b.toordinal()) < (best[0], -best[1].toordinal()): best = (a, b, nav)
    if not best: return None
    a, b, nav = best
    dep = sum(v or 0 for k, v in nav.items() if "Deposit" in k or "Withdrawal" in k)
    carry = (nav.get("Ending Value") or 0) - (nav.get("Starting Value") or 0) - dep - (nav.get("Mark-to-Market") or 0) - (nav.get("Commissions") or 0)
    return {"capital": (nav.get("Starting Value") or 0) + dep, "carry": round(carry, 2), "thru": f"{b:%b} {b.day}"}


def _occ(und, expiry, right, strike):
    """OCC local symbol the API uses for US equity options: 'USO   261028C00164000'"""
    return f"{und:<6}{expiry[2:8]}{right}{int(round(strike * 1000)):08d}"


_RPT_ROW = re.compile(r"^F\*\*\*\d+ (.+?) (\d{4}-\d\d-\d\d), (\d\d:\d\d:\d\d) \d{4}-\d\d-\d\d \S+ (BUY|SELL) (-?[\d,.]+) (?:([\d,.]+) )?(-?[\d,.]+) (-?[\d,.]+) (-?[\d,.]+)(?: (\S+))?(?: (\S+))?$")
_RPT_NUM = re.compile(r"^[\d,]*\.?\d+$")
_RPT_COLS = ["category", "currency", "symbol", "time", "qty", "price", "proceeds", "comm", "code"]
_ORDER_TYPES = ("LMT", "MKT", "STP", "MOC", "LOC", "MIT", "TRAIL")


def parse_report(pdf):
    """Daily Trade Report PDF -> rows, from the master's (F) lines: the U line under each mirrors it with the sign reversed. Pages are rotated, so a printed
    row shares its x coordinate. A price too long for its column wraps to the lines above and below the row (4,115.08333333 / 3)."""
    import fitz
    L = []
    for page in fitz.open(pdf):
        g = {}
        for w in page.get_text("words"): g.setdefault(round(w[0] / 3), []).append(w)
        L += [" ".join(w[4] for w in sorted(g[x], key=lambda w: -w[1])) for x in sorted(g)]
    rows, cat, cur = [], None, None
    for i, line in enumerate(L):
        if line in SEC: cat = line; continue
        if re.fullmatch(r"[A-Z]{3}", line): cur = line; continue
        m = _RPT_ROW.match(line)
        if not m:
            if line.startswith("F***") and (" BUY " in line or " SELL " in line):
                raise ValueError(f"unparsed trade row in {pdf}: {line[:120]}")
            continue
        sym, d, t, side, q, px, proceeds, comm, fee, a, b = m.groups()
        code = b or (a if a and a not in _ORDER_TYPES else "") or ""
        if px is None:
            if not (_RPT_NUM.match(L[i - 1]) and _RPT_NUM.match(L[i + 1])): raise ValueError(f"no price on {line[:120]}")
            px = L[i - 1] + L[i + 1]
        if not cat or not cur: raise ValueError(f"no section heading above {line[:120]}")
        rows.append({"category": cat, "currency": cur, "symbol": sym, "time": f"{d} {t}", "qty": _num(q), "price": _num(px), "proceeds": _num(proceeds),
                     "comm": round((_num(comm) or 0) + (_num(fee) or 0), 6), "code": code})
    return rows


def import_reports(pdfs):
    for pdf in pdfs:
        pdf = Path(pdf); m = re.search(r"(\d{8})", pdf.name)
        if not m: raise ValueError(f"no YYYYMMDD in {pdf.name}")
        rows = parse_report(pdf)
        IMPORT.mkdir(parents=True, exist_ok=True); out = IMPORT / f"tradereport_{m.group(1)}.csv"
        with open(out, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, _RPT_COLS); w.writeheader(); w.writerows(rows)
        print(f"{pdf.name}: {len(rows)} orders -> {out.name}")


_MON = {m: f"{i + 1:02d}" for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}


def _parse_opt(sym):
    """'MU 18DEC26 750 C' -> (und, '20261218', 750.0, 'C'); None when the expiry is not a full date (ZC DEC26 4.46 P)"""
    m = re.fullmatch(r"(\S+) (\d\d)([A-Z]{3})(\d\d) ([\d.]+) ([CP])", sym)
    if not m or m.group(3) not in _MON: return None
    return m.group(1), f"20{m.group(4)}{_MON[m.group(3)]}{m.group(2)}", float(m.group(5)), m.group(6)


def _newest_cover(files):
    """Activity Statement files minus any whose period is covered by another file's period (same account history, the longer file wins; equal periods:
    the later file name). A statement IBKR re-issues for a longer range therefore REPLACES the shorter one instead of overlapping it."""
    from datetime import datetime
    per = {}
    for p in files:
        try:
            for r in csv.reader(open(p, encoding="utf-8-sig")):
                if r[:3] == ["Statement", "Data", "Period"] and " - " in r[3]:
                    a, b = [datetime.strptime(x.strip(), "%B %d, %Y") for x in r[3].split(" - ")]; per[p] = (a, b); break
        except Exception: pass
    keep = []
    for p in files:
        if p not in per: keep.append(p); continue
        a, b = per[p]
        if any(q != p and q in per and per[q][0] <= a and per[q][1] >= b and (per[q] != per[p] or q.name > p.name) for q in files): continue
        keep.append(p)
    return keep


def load(api_fills=None):
    """-> (cut 'YYYY-MM-DD HH:MM:SS' or None, [fill-shaped rows]) from every statement CSV in live/import (later files win on overlap)"""
    files = [p for p in (sorted(IMPORT.glob("*.csv")) if IMPORT.exists() else []) if not p.name.startswith("tradereport_")]
    files = _newest_cover(files)                                         # 2026-11-30: a statement whose period sits inside another one is skipped (the Nov 4 file
                                                                         # under the Nov 27 one double-counted 18 trades: the two print prices to different precision)
    reports = sorted(IMPORT.glob("tradereport_*.csv")) if IMPORT.exists() else []
    if not files and not reports: return None, []
    by_cid = {}
    for f in api_fills or []:
        if f.get("con_id"): by_cid.setdefault(f["con_id"], f)
    perm_at = {(f.get("con_id"), (f.get("time_et") or "")[:19]): f.get("perm_id") for f in api_fills or [] if f.get("sec_type") != "BAG"}
    # the statement prices in the PORTFOLIO unit (KEZ6 6.5775 $/bu), the API in the EXCHANGE unit (657.75 c/bu) and live_desk divides by IBKR's
    # priceMagnifier - so statement prices are put back into exchange units (2026-11-05: grains / cotton / cattle / the ZC option came out 100x small)
    try: CT = json.load(open(D / "live" / "contracts.json", encoding="utf-8"))
    except Exception: CT = {}
    mag = lambda cid: float((CT.get(str(cid)) or {}).get("price_magnifier") or 1)
    out, seen, cut = [], set(), None
    known, raw = {}, set()                                               # statement symbol -> its contract's identity; (symbol, second, signed qty) already on file
    for path in files:
        rows = list(csv.reader(open(path, encoding="utf-8-sig")))
        if not any(r[:3] == ["Statement", "Data", "Title"] and "Activity" in (r[3] if len(r) > 3 else "") for r in rows):
            continue                                                     # not an Activity Statement
        fi, h = {}, None                                                 # each asset class has its OWN header row just above its data rows
        for r in rows:
            if not r or r[0] != "Financial Instrument Information": continue
            if r[1] == "Header": h = r
            elif r[1] == "Data" and h:
                rec = {h[i]: r[i] for i in range(2, min(len(h), len(r)))}
                fi[(r[2], r[3])] = rec                                    # by Symbol (stocks, futures: what the Trades rows use)
                if rec.get("Description"): fi.setdefault((r[2], rec["Description"]), rec)   # options: Trades rows use the Description
        for r in rows:
            if not r or r[0] != "Trades" or r[1] != "Data" or r[2] != "Order": continue
            cat, cur, sym, dt, qty, px, comm, rpl, code = r[3], r[4], r[5], r[6], _num(r[7]), _num(r[8]), _num(r[11]), _num(r[13]), r[15]
            st = SEC.get(cat)
            if not st or qty is None or px is None: continue
            t = dt.replace(", ", " ")[:19]
            meta = fi.get((cat, sym), {})
            cid = int(_num(meta.get("Conid")) or 0) or None
            api = by_cid.get(cid) or {}
            und = meta.get("Underlying") or sym.split()[0]
            exp = api.get("expiry")
            if not exp and meta.get("Expiry"):
                e_ = meta["Expiry"].strip()                                  # 11/6/2026 (Nov 4 statement) or 2026-11-25 (Nov 27 statement, 2026-11-30)
                if "/" in e_: m, d_, y = e_.split("/")
                else: y, m, d_ = e_.split("-")
                exp = f"{y}{int(m):02d}{int(d_):02d}"
            right = api.get("right") or ((meta.get("Type") or "")[:1] if st in ("OPT", "FOP") else None)
            strike = api.get("strike") if api.get("strike") is not None else (_num(meta.get("Strike")) if st in ("OPT", "FOP") else None)
            loc = api.get("local_symbol") or (_occ(und, exp, right, strike) if st == "OPT" and exp and right and strike else sym)
            key = (cid or sym, t, qty, px)
            if key in seen: continue
            seen.add(key)
            cut = max(cut or t, t)
            raw.add((sym, t, round(qty, 6)))
            known[sym] = {"con_id": cid, "symbol": api.get("symbol") or und, "local_symbol": loc, "exchange": api.get("exchange") or meta.get("Listing Exch"), "expiry": exp, "strike": strike,
                          "right": right, "multiplier": api.get("multiplier") or (meta.get("Multiplier") or "1").replace(",", "")}
            out.append({"exec_id": f"stmt:{cid or sym}:{t}:{qty:g}", "perm_id": perm_at.get((cid, t)), "order_ref": None, "time_utc": None,
                        "time_et": t, "con_id": cid, "symbol": api.get("symbol") or und, "local_symbol": loc, "sec_type": st,
                        "exchange": api.get("exchange") or meta.get("Listing Exch"), "currency": cur, "expiry": exp, "strike": strike,
                        "right": right, "multiplier": api.get("multiplier") or (meta.get("Multiplier") or "1").replace(",", ""),
                        "side": "BOT" if qty > 0 else "SLD", "qty": abs(qty), "price": px * mag(cid), "avg_price": px * mag(cid), "cum_qty": abs(qty),
                        "commission": -(comm or 0.0), "realized_pnl": rpl, "liquidation": None, "code": code,
                        "source": f"IBKR statement {path.name}"})
    if reports:
        api_loc = {f.get("local_symbol"): f for f in api_fills or [] if f.get("local_symbol") and f.get("sec_type") != "BAG"}
        api_opt = {(f.get("symbol"), f.get("expiry"), float(f.get("strike") or 0), f.get("right")): f for f in api_fills or [] if f.get("sec_type") in ("OPT", "FOP")}
        # an overnight fill the API never saw is still named by the position it opened (SI 09NOV26 51.5 P = M2SX6 P5150)
        try: _held = json.load(open(D / "live" / "positions.json", encoding="utf-8")).get("positions", [])
        except Exception: _held = []
        for h in _held:
            if h.get("sec_type") in ("OPT", "FOP"): api_opt.setdefault((h.get("symbol"), h.get("expiry"), float(h.get("strike") or 0), h.get("right")), h)
            elif h.get("local_symbol"): api_loc.setdefault(h["local_symbol"], h)
        stmt_cut = cut                                                  # 2026-11-30: a statement is COMPLETE for its period - report rows only after its last trade.
        for path in reports:                                            # (IWD Nov 12: the statement books one 680 order, the report 266 + 414 - the (symbol, second, qty)
            for r in csv.DictReader(open(path, encoding="utf-8")):    # check let both in; SMH Nov 23 and FAST Nov 17 the same; USD.MXN conversions are not positions)
                if stmt_cut and r["time"][:19] <= stmt_cut: continue
                cat, sym, t, qty, px, cur = r["category"], r["symbol"], r["time"], float(r["qty"]), float(r["price"]), r["currency"]
                if (sym, t, round(qty, 6)) in raw: continue             # also in a statement or an earlier report
                raw.add((sym, t, round(qty, 6)))
                st, po = SEC[cat], _parse_opt(sym)
                ident = known.get(sym)
                if not ident:
                    a = api_opt.get(po) if po else api_loc.get(sym)
                    if a: ident = {k: a.get(k) for k in ("con_id", "symbol", "local_symbol", "exchange", "expiry", "strike", "right", "multiplier")}
                    elif po: ident = {"con_id": None, "symbol": po[0], "local_symbol": _occ(po[0], po[1], po[3], po[2]) if st == "OPT" else sym, "exchange": None, "expiry": po[1], "strike": po[2], "right": po[3], "multiplier": None}
                    else: ident = {"con_id": None, "symbol": sym, "local_symbol": sym, "exchange": None, "expiry": None, "strike": None, "right": None, "multiplier": None}
                    if not ident.get("multiplier"): ident["multiplier"] = f'{round(abs(float(r["proceeds"]) / (qty * px))):g}'    # the contract's own size, from IBKR's proceeds
                    known[sym] = ident
                cid = ident["con_id"]
                cut = max(cut or t, t)
                out.append({"exec_id": f"rpt:{cid or sym}:{t}:{qty:g}", "perm_id": perm_at.get((cid, t)), "order_ref": None, "time_utc": None, "time_et": t, "con_id": cid,
                            "symbol": ident["symbol"], "local_symbol": ident["local_symbol"], "sec_type": st, "exchange": ident["exchange"], "currency": cur, "expiry": ident["expiry"],
                            "strike": ident["strike"], "right": ident["right"], "multiplier": ident["multiplier"], "side": "BOT" if qty > 0 else "SLD", "qty": abs(qty),
                            "price": px * mag(cid), "avg_price": px * mag(cid), "cum_qty": abs(qty), "commission": -float(r["comm"]), "realized_pnl": None, "liquidation": None,
                            "code": r["code"], "source": f"IBKR trade report {path.name}"})
    return cut, out


def dedupe_alloc(fs):
    """the advisor login reports ONE execution twice: on the master (F...) and on the allocation to the trading account (U...), under DIFFERENT
    perm ids and often minutes apart (TAN 2026-11-04: master 21:45 13+100+8, allocation 22:00 121 - both were stored, the buy counted twice).
    A master order whose total qty, side, contract and average price match an allocation order within 90 minutes after it is dropped; a master
    order with no allocation yet (IBKR can report it late or never) is kept."""
    def groups(acct0):
        g = {}
        for f in fs:
            if (f.get("acct") or "")[:1] != acct0 or f.get("sec_type") == "BAG": continue
            k = (f.get("perm_id"), f.get("con_id"), f.get("side"))
            x = g.setdefault(k, {"q": 0.0, "pq": 0.0, "t": f.get("time_et") or "", "ids": []})
            x["q"] += f.get("qty") or 0; x["pq"] += (f.get("qty") or 0) * (f.get("price") or 0); x["t"] = min(x["t"], f.get("time_et") or ""); x["ids"].append(f.get("exec_id"))
        return g
    from datetime import datetime as _dt
    ts = lambda s: _dt.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
    M, U, drop, used = groups("F"), groups("U"), set(), set()
    for (pm, cid, side), m in M.items():
        for ku, u in U.items():
            if ku in used or ku[1] != cid or ku[2] != side or abs(u["q"] - m["q"]) > 1e-9: continue
            if abs(u["pq"] / u["q"] - m["pq"] / m["q"]) > 1e-4: continue
            dt = (ts(u["t"]) - ts(m["t"])).total_seconds()
            if -60 <= dt <= 5400: drop.update(m["ids"]); used.add(ku); break
    return [f for f in fs if f.get("exec_id") not in drop]


def recover(api_fills, rec, positions, cut):
    """API fills the record LEFT OUT (Brad 2026-11-30: 'realized losses seem too high'). The record trusts the statement / trade report up to the cut and
    drops the API before it, but a report can miss an order: GS sold 20 @ 822.05 pre-market Nov 27 04:01 (on the API, not on the Nov 27 report), the
    ZFZ6 1-lot close Nov 27 12:47, and IBKR's own expiry records for the NQ Nov 10 puts (API executions at 0.00). Their P&L sat in 'unreconciled'.
    Taken back ONLY where the ledger is out of balance with IBKR's position for that contract (net fills != position), only trading-account (U...)
    executions after the master/allocation de-dupe, only ones with no record row of the same contract and side within 2 minutes, and only up to the
    size of the imbalance in the direction that closes it - so an API duplicate (FAST Nov 17: 4 extra on the API, ledger already balanced) never gets in."""
    from collections import defaultdict
    from datetime import datetime as _dt
    ts = lambda s: _dt.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
    lk = lambda x: x.get("local_symbol") or x.get("symbol")                 # live_desk.leg_key
    sq = lambda x: (x.get("qty") or 0) * (1 if x.get("side") == "BOT" else -1)
    net = defaultdict(float)
    for f in rec:
        if f.get("sec_type") != "BAG": net[lk(f)] += sq(f)
    pos = defaultdict(float)
    for p in positions or []: pos[lk(p)] += p.get("qty") or 0
    when = defaultdict(list)
    for f in rec:
        if f.get("time_et"): when[(lk(f), f.get("side"))].append(ts(f["time_et"]))
    cand = dedupe_alloc([f for f in api_fills if (f.get("acct") or "")[:1] == "U" and f.get("sec_type") not in ("BAG", "CASH")
                         and f.get("time_et") and f["time_et"] <= cut])
    out = []
    for k in sorted({lk(f) for f in cand}):
        gap = round(net.get(k, 0.0) - pos.get(k, 0.0), 6)                  # live_desk's fills_gap: + = the record holds more than IBKR
        if not gap: continue
        need = -gap; got = 0.0
        for f in sorted((f for f in cand if lk(f) == k), key=lambda g: g["time_et"]):
            q = sq(f)
            if q * need <= 0 or abs(got + q) > abs(need) + 1e-9: continue
            t = ts(f["time_et"])
            if any(abs((t - x).total_seconds()) <= 120 for x in when.get((k, f.get("side")), [])): continue
            out.append(dict(f, source="IBKR API (left out of the trade report)")); got += q
            if abs(got - need) < 1e-9: break
    return out


def merged(api_fills, positions=None):
    """the fills live_desk uses: statement rows up to the cut + the API's fills after it (API only when no statement is on file) + recover(): API fills
    the report left out, where the ledger is out of balance with IBKR (positions = live/positions.json 'positions'; None = skip)"""
    cut, st = load(api_fills)
    if not cut: return api_fills, None
    rec = st + dedupe_alloc([f for f in api_fills if (f.get("time_et") or "") > cut])
    if positions is not None:
        rec += recover(api_fills, rec, positions, cut)
    return rec, cut


if __name__ == "__main__":
    if sys.argv[1:2] == ["--import"]:
        import_reports(sys.argv[2:]); sys.exit(0)
    api = json.load(open(D / "live" / "fills.json", encoding="utf-8"))["fills"]
    cut, st = load(api)
    print(f"statement rows: {len(st)} | record up to {cut} | API fills after the cut: {sum(1 for f in api if (f.get('time_et') or '') > (cut or ''))}")
    api_keys = {(f.get("con_id"), (f.get("time_et") or "")[:19]) for f in api}
    miss = [f for f in st if (f["con_id"], f["time_et"]) not in api_keys]
    print(f"statement orders with NO API fill at that conid + second: {len(miss)}")
    for f in miss: print(f"   {f['time_et']} {f['local_symbol']:24s} {f['side']} {f['qty']:g} @ {f['price']} {f['currency']}  code {f['code']}")
