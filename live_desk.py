"""live_desk.py -> live/desk/ - the LIVE desk ledger + book, built from the IBKR account's own records (Brad 2026-10-22: "begin building out the
DESK and tracking all of our live trading via Risk, and every piece we have built in AQI Trading ... this should become our LIVE build").

Inputs (live_sync.py, read-only): live/fills.json (every execution + commission), live/positions.json (positions with IBKR's marks),
live/account.json + live/nav.json (net liquidation), live/tags.json (Brad's research tags and trade grouping).
Outputs, in the SAME schema the terminal and risk builders already read (so every AQI view runs on live data):
  live/desk/option_positions.json  one row per contract (a buy-write = stock row + short-call row, a calendar = two futures legs, a pair = two rows)
  live/desk/option_marks.json      IBKR's mark per row (options: per-share premium; futures: price)
  live/desk/order_log.json         every fill as a blotter row (side, qty, price, commission, IBKR realized P&L)
  live/desk/trading_book.json      NAV = live NLV, positions with P&L, stats, the NLV curve
  live/desk/live_curve.json        P&L since go-live (NLV - first synced NLV; deposits / withdrawals not yet separated)
Rows never come from a model: prices are IBKR fills, marks are IBKR's, P&L is computed from them (and cross-checked with IBKR's unrealized).
tags.json (hand-kept, by symbol or IBKR conId):
  {"USO": {"feed": "...", "group": "uso_bw", "note": "..."}, "IWF": {"group": "iwf_iwd", "pair": "IWF/IWD"}, "CLZ6": {"group": "cl_z6z7"}}
"""
import json, re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
BASE = Path(__file__).resolve().parent; LIVE = BASE / "live"; DESK = LIVE / "desk"; DESK.mkdir(parents=True, exist_ok=True)

def jl(p, d):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception: return d
def jw(n, o): (DESK / n).write_text(json.dumps(o, indent=1, default=str), encoding="utf-8")
def slug(s): return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")
MON = "FGHJKMNQUVXZ"
# IBKR priceMagnifier fallback (live/contracts.json from live_sync is the source): these roots EXECUTE in cents while IBKR's portfolio avg cost /
# mark are in dollars x multiplier. FOP classes on the same roots (OZC OZW OZS OKE ...) likewise.
_MAG100 = {"ZC", "ZW", "ZS", "KE", "ZL", "ZO", "ZR", "MWE", "XC", "XW", "XK", "CT", "KC", "SB", "OJ", "OZC", "OZW", "OZS", "OKE", "OZL"}
_FX_FALLBACK = {"HKD": 1 / 7.78}                                 # HKD peg band - only when IBKR's ExchangeRate is not on file

_CCY = {"USD": "$", "JPY": "¥", "HKD": "HK$", "EUR": "€", "GBP": "£", "CAD": "C$", "AUD": "A$"}
def _px(v, cur):
    """a PRICE in the contract's own currency (N225M points are yen, HSI points HKD) - P&L figures stay USD (2026-11-05)"""
    if v is None: return ""
    return f'{_CCY.get(cur or "USD", (cur or "") + " ")}{v:,.2f}'

def leg_key(x):
    """one ledger row per contract: stocks by symbol, options / futures by local symbol"""
    return x.get("local_symbol") or x.get("symbol")

def describe(x):
    st = x.get("sec_type")
    if st in ("OPT", "FOP"):
        e = x.get("expiry") or ""; ed = datetime.strptime(e[:8], "%Y%m%d").strftime("%b%d") if len(e) >= 8 else e
        return f'{x["symbol"]} {ed} {x.get("strike") or ""}{(x.get("right") or "").lower()}'
    if st == "FUT":
        ls = x.get("local_symbol") or ""
        if ls.isdigit() and len(x.get("expiry") or "") >= 6:            # OSE codes contracts by number (161120019 = N225M Dec 2026)
            return f'{x["symbol"]} {datetime.strptime(x["expiry"][:6], "%Y%m"):%b%y}'
        return ls or x["symbol"]
    return x["symbol"]

def build():
    F = jl(LIVE / "fills.json", {"fills": []})["fills"]; P = jl(LIVE / "positions.json", {"positions": []}); A = jl(LIVE / "account.json", {})
    # 2026-11-05: IBKR Activity Statements (live/import/*.csv) are the record up to their last trade; the API fills only after it (ibkr_statement.py)
    import ibkr_statement; F, STMT_CUT = ibkr_statement.merged(F, P.get("positions", []))   # 2026-11-30: + API fills the trade report left out (recover)
    # 2026-11-07: positions, marks and NLV are all as of the last sync, so the ledger stops there too. A trade report can run past it (Fri Nov 6: TWS down from 09:05, TAN + XLP
    # closed later): applied against the stale positions those would read as missing fills. They go in by themselves on the next sync; until then they are listed, not lost.
    _upto = P.get("updated") or ""; _later = [f for f in F if (f.get("time_et") or "") > _upto and f.get("sec_type") != "BAG"] if _upto else []
    if _later: F = [f for f in F if (f.get("time_et") or "") <= _upto]
    (LIVE / "desk").mkdir(exist_ok=True)
    json.dump({"upto": _upto, "fills": [{"time": f["time_et"][:16], "desc": describe(f), "side": f["side"], "qty": f["qty"], "price": f["price"], "currency": f["currency"]} for f in _later]},
              open(LIVE / "desk" / "after_sync_fills.json", "w", encoding="utf-8"), indent=1)
    N = jl(LIVE / "nav.json", {"points": []})["points"]; T = jl(LIVE / "tags.json", {})
    pos = {leg_key(p): p for p in P.get("positions", [])}
    CT = jl(LIVE / "contracts.json", {}); FX = dict(_FX_FALLBACK, **(A.get("fx") or {}))
    def mag_of(x):
        c = CT.get(str(x.get("con_id"))) or {}
        if c.get("price_magnifier"): return float(c["price_magnifier"])
        return 100.0 if x.get("sec_type") in ("FUT", "FOP") and x.get("symbol") in _MAG100 else 1.0
    FX_MISS = set()
    def fx_of(x):
        cur = x.get("currency") or "USD"
        if cur in ("USD", "BASE"): return 1.0
        if FX.get(cur): return float(FX[cur])
        FX_MISS.add(cur); return 1.0                                     # flagged below and on the row - never silently treated as dollars
    by = defaultdict(list)
    for f in F:
        if f.get("sec_type") == "BAG": continue                      # the combo's own fill: its legs are reported separately
        by[leg_key(f)].append(f)
    keys = sorted(set(by) | set(pos), key=lambda k: min([g.get("time_et") or "9" for g in by.get(k, [])] or ["9"]))
    # combo legs filled together (same perm id) form one group - e.g. a CL calendar entered as a BAG order
    perm = defaultdict(set)
    for k in keys:
        for g in by.get(k, []): perm[g.get("perm_id")].add(k)
    auto_group = {}
    for pid, ks in perm.items():
        if pid and len(ks) > 1:
            for k in ks: auto_group.setdefault(k, "combo_" + "_".join(sorted(slug(x) for x in ks)))
    rows, marks, blotter = [], {}, []
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    # 2026-11-18 ONE ROW PER ROUND TRIP (Brad: XLV short "Today is way off"). A symbol that went flat (or flipped through zero in one fill) and was
    # traded again was one merged row: the Oct 29-30 XLV long (+4,640 banked) and the Nov 18 short shared L_xlv, open_dt Oct 29, so pnl_history
    # rebuilt Nov 2-17 closes with the new short's entry and size and Today read +6,229 against +3,059. Now the fills split at every flat point:
    # the LATEST trade keeps L_<sym> (tags, exits, the Cockpit lookup), each earlier one is its own closed row L_<sym>__<YYYYMMDD>[b, c ...].
    # A flipping fill is split by quantity (commission pro rata); both halves keep the fill's exec_id. Total realized is unchanged.
    def lifecycles(fl):
        segs, cur, n = [], [], 0.0
        for g in fl:
            q = (g.get("qty") or 0) * (1 if g.get("side") == "BOT" else -1); m = round(n + q, 6)
            if n and m and (n > 0) != (m > 0):                              # flip: close abs(n) into this trade, open the rest as the next
                a = abs(n) / abs(q); c = g.get("commission") or 0
                cur.append(dict(g, qty=abs(n), commission=c * a, _split="close")); segs.append(cur)
                cur = [dict(g, qty=abs(m), commission=c * (1 - a), _split="open")]
            else:
                cur.append(g)
                if m == 0: segs.append(cur); cur = []
            n = m
        if cur: segs.append(cur)
        return segs or [[]]
    units = []
    for k in keys:
        segs = lifecycles(sorted(by.get(k, []), key=lambda g: g.get("time_et") or ""))
        seen = defaultdict(int)
        for s in segs[:-1]:
            d0 = (s[0].get("time_et") or "")[:10].replace("-", ""); seen[d0] += 1
            units.append((k, f"L_{slug(k)}__{d0}{'' if seen[d0] == 1 else chr(96 + seen[d0])}", s, {}))
        units.append((k, "L_" + slug(k), segs[-1], pos.get(k) or {}))
    for k, rid, fl, p in units:
        ref = p or (fl[0] if fl else {})
        st = ref.get("sec_type"); mult = float(ref.get("multiplier") or 1) if st in ("OPT", "FOP", "FUT") else 1.0
        # fill prices -> the portfolio's unit (cents -> dollars for grains / softs); P&L -> USD (HSI / MHI are HKD). 2026-10-27: without
        # these the P&L book booked CTZ6 +220,475 and KEZ6 -71,269 (100x) and HSIV6 -10,082 HKD as dollars.
        mag = mag_of(ref); fxr = fx_of(ref); fpx = lambda g: (g.get("price") or 0) / mag
        tag = T.get(str(ref.get("con_id"))) or T.get(k) or T.get(ref.get("symbol")) or {}
        qty = p.get("qty") or 0.0
        sgn = 1 if qty > 0 else -1 if qty < 0 else (1 if (fl and fl[0].get("side") == "BOT") else -1)
        # entry = IBKR average cost of the open position (per unit); a closed row keeps its opening fills' average
        if p and p.get("avg_cost") is not None: entry = p["avg_cost"] / (mult if st in ("OPT", "FOP", "FUT") else 1)
        else:
            op = [g for g in fl if (g.get("side") == "BOT") == (sgn > 0)]
            q = sum(g.get("qty") or 0 for g in op); entry = sum((g.get("qty") or 0) * fpx(g) for g in op) / q if q else None
        # realized from the FILLS (average cost, net of commissions - IBKR's own method). Not IBKR's commission-report realizedPNL: under
        # the advisor login the master's execution reports 0 and the realized lands on the allocation, which IBKR can report late or never
        # (2026-10-23 CL calendar close: 0 on file vs IBKR's +1,349.96)
        comm = sum(g.get("commission") or 0 for g in fl); realized = 0.0; npos = 0.0; avg = 0.0; oq = oc = cq = cc = 0.0
        per = {}                                                        # exec_id -> (gross realized, qty closed, own commission, opening?) for the blotter
        for g in fl:
            q = (g.get("qty") or 0) * (1 if g.get("side") == "BOT" else -1); px = fpx(g); c = g.get("commission") or 0
            if npos == 0 or (npos > 0) == (q > 0):
                avg = (avg * abs(npos) + px * abs(q)) / (abs(npos) + abs(q)); npos += q; oq += abs(q); oc += c
                per[g.get("exec_id")] = (0.0, 0.0, c, True)
            else:
                closed = min(abs(q), abs(npos)); gross = (px - avg) * closed * mult * (1 if npos > 0 else -1); realized += gross; cq += closed; cc += c
                per[g.get("exec_id")] = (gross, closed, c, False)
                npos += q
                if abs(q) > closed: npos, avg = q + (closed if q < 0 else -closed), px    # flipped through zero
        realized -= cc + (oc * cq / oq if oq else 0)
        # FILLS vs IBKR (2026-11-05): when the fills on file don't net to IBKR's position, a close (or open) never reached the record - TWS down,
        # an overnight fill past IBKR's 'today' window, or an expiry cash settlement (no fill). The row's realized is then INCOMPLETE: say so.
        gap = round(npos - (qty or 0), 6) if fl else 0.0
        # per-fill realized for the blotter = the same walk, so the fills add up to the trade (closing commission + the pro-rated opening
        # commission). 2026-10-28: from 09:57 every fill came on the MASTER only, where IBKR reports realized 0 - the blotter showed none.
        fill_rlz = {e: ((gr - c - (oc * cl / oq if oq else 0)) * fxr if not op else None, op) for e, (gr, cl, c, op) in per.items()}
        realized *= fxr; comm *= fxr                                    # contract currency -> USD (commissions are charged in it too)
        orig = max([abs(qty)] + [sum(g.get("qty") or 0 for g in fl if (g.get("side") == "BOT") == (sgn > 0))])
        structure = ("long_call" if sgn > 0 else "short_call") if (st in ("OPT", "FOP") and ref.get("right") == "C") else \
                    ("long_put" if sgn > 0 else "short_put") if st in ("OPT", "FOP") else ("long_equity" if sgn > 0 else "short_index")
        group = tag.get("group") or auto_group.get(k)
        covered = bool(p) and structure == "short_call" and any(pos.get(x, {}).get("symbol") == ref.get("symbol") and pos[x].get("sec_type") == "STK" and (pos[x].get("qty") or 0) > 0 for x in pos)
        row = {"id": rid, "vehicle": "live", "ticker": ref.get("symbol") if st != "FUT" else describe(ref),
               "con_id": ref.get("con_id"), "sec_type": st, "sym": f'{describe(ref)} {"long" if sgn > 0 else "short"} {abs(qty or orig):g}'
               + (" (covered)" if covered else "") + (f' - {tag["feed"]}' if tag.get("feed") else "") + (f' ⚠ close not on file ({abs(gap):g})' if gap else ""),
               "side": "Long" if sgn > 0 else "Short", "structure": structure, "premium_kind": "debit" if sgn > 0 else "credit",
               "mult": mult, "price_magnifier": mag, "currency": ref.get("currency") or "USD", "fx_usd": fxr, "fx_missing": (ref.get("currency") or "USD") in FX_MISS, "entry_prem": round(avg, 6) if (npos and not gap) else (round(entry, 6) if entry is not None else None),   # 2026-11-30: price PAID when the fills net to IBKR
               "entry_ibkr": round(entry, 6) if entry is not None else None, "open_dt": (fl[0].get("time_et") or "")[:10] if fl else None,   # entry_ibkr = IBKR avg cost (tax basis)
               "fills_gap": gap, "realized_incomplete": bool(gap),
               # 2026-11-30 (Brad: 'realized losses seem too high'): the price ACTUALLY paid for what is held, from the fill walk (average cost, the same
               # method as realized). IBKR's avg cost is its TAX basis: a wash sale moves the disallowed loss into it (GDX Nov 10 -4,274 -> Nov 25 rebuy,
               # IBKR cost 79.19 vs 73.7 paid), so IBKR's unrealized counted a loss the ledger had already realized. None when the fills don't net to IBKR.
               "entry_fills": round(avg, 6) if (npos and not gap) else None,
               "status": "filled", "closed": not qty, "realized": round(realized, 2), "commission": round(comm, 2), "orig_qty": orig,
               "feed": tag.get("feed"), "group": group, "pair_ladder": tag.get("pair"), "horizon_d": tag.get("horizon_d"),
               "exit_levels": tag.get("exit_levels"), "note": tag.get("note") or f"LIVE (IBKR {A.get('account', '')}). Untagged - add the research source to live/tags.json.",
               "ladder_exempt": True}
        if st in ("OPT", "FOP", "FUT"):
            row["contracts"] = abs(qty); row["shares"] = None
            if st == "FUT": row["asset_class"] = "future"; row["contract"] = ref.get("local_symbol")
            else: row["strike"] = ref.get("strike"); row["expiry"] = (str(ref.get("expiry") or "")[:4] + "-" + str(ref.get("expiry") or "")[4:6] + "-" + str(ref.get("expiry") or "")[6:8]) if ref.get("expiry") else None
            if covered: row["covered_by"] = "L_" + slug(ref.get("symbol"))
        else:
            row["shares"] = abs(qty); row["contracts"] = None
        rows.append(row)
        if p:
            mk = p.get("mark")
            # an option's spot = its UNDERLYING's price (pm_margin / risk reprice off it): the held stock's IBKR mark, else live_sync's
            # underlying quote. 2026-10-24: spot was the option's own mark (USO 'spot' 7.45), so the PM stress ignored every option.
            spot = mk; spot_src = None
            if st in ("OPT", "FOP"):
                und = next((x for x in pos.values() if x.get("symbol") == ref.get("symbol") and x.get("sec_type") == "STK" and x.get("mark")), None)
                spot = (und or {}).get("mark") or p.get("und_price")
                spot_src = "IBKR position mark" if und else p.get("und_src")
            marks[rid] = {"entry": row["entry_prem"], "entry_dt": row["open_dt"], "mark": mk, "asof": P.get("updated", now)[:16] + " IBKR", "spot": spot, "spot_src": spot_src,
                          "structure": structure, "premium_kind": row["premium_kind"], "detail": f'{"long" if sgn > 0 else "short"} {abs(qty):g} @ {mk}',
                          "contracts": abs(qty), "mult": mult, "ibkr_unrealized": round(p["unrealized_pnl"] * fxr, 2) if p.get("unrealized_pnl") is not None else None,
                          "ibkr_market_value": round(p["market_value"] * fxr, 2) if p.get("market_value") is not None else None,
                          "fills_unrealized": round((mk - avg) * npos * mult * fxr, 2) if (npos and not gap and mk is not None) else None}
        for g in fl:
            frz, opening = fill_rlz.get(g.get("exec_id"), (None, (g.get("side") == "BOT") == (sgn > 0)))   # opening vs closing from the running position
            act = ("buy" if g["side"] == "BOT" else "short") if opening else ("sell" if g["side"] == "SLD" else "cover")
            blotter.append({"ts": (g.get("time_et") or "")[:16], "date": (g.get("time_et") or "")[:10], "id": rid, "sym": row["sym"], "action": act,
                            "side": row["side"], "qty": g.get("qty"), "unit": "ct" if st in ("OPT", "FOP", "FUT") else "sh", "px": round(fpx(g), 6),
                            "kind": {"OPT": "options", "FOP": "options", "FUT": "future"}.get(st, "equity"),
                            "detail": f'{"IBKR statement" if g.get("source") else "IBKR fill"} {g.get("exchange") or ""}{(" · " + g["code"]) if g.get("code") and g["code"] not in ("O", "C") else ""} · commission ${(g.get("commission") or 0) * fxr:,.2f}' + (f' ({g.get("commission") or 0:,.2f} {ref.get("currency")})' if fxr != 1 else ''), "usd": round((g.get("qty") or 0) * fpx(g) * mult * fxr, 2),
                            "realized": round(frz, 2) if frz is not None else None,
                            "ibkr_realized": round(g["realized_pnl"] * fxr, 2) if g.get("realized_pnl") else None, "commission":round((g.get("commission") or 0) * fxr, 4), "status": "filled", "exec_id": g.get("exec_id")})
    blotter.sort(key=lambda o: o["ts"])
    jw("option_positions.json", rows); jw("option_marks.json", marks); jw("order_log.json", blotter)

    # ---- the book (trading_book.json schema) ----
    nlv = A.get("nlv") or 0.0; live_items = []
    for r in rows:
        m = marks.get(r["id"], {}); q = (r.get("shares") or r.get("contracts") or 0); sg = 1 if r["side"] == "Long" else -1
        ep = r.get("entry_fills") if r.get("entry_fills") is not None else r["entry_prem"]          # 2026-11-30: price paid (fills), not IBKR's wash-sale tax basis
        opn = round((m["mark"] - ep) * q * r["mult"] * sg * (r.get("fx_usd") or 1), 2) if (m.get("mark") is not None and ep is not None and q) else 0.0
        pnl = round(opn + (r["realized"] or 0), 2)
        mv = abs(m.get("ibkr_market_value") or 0)
        live_items.append({"id": r["id"], "sym": r["sym"], "side": r["side"], "kind": "options" if r["sec_type"] in ("OPT", "FOP") else "index",
                           "size": "closed" if r["closed"] else (f"{mv / nlv * 100:.1f}%" if nlv and mv else ""),
                           "entry": _px(ep, r.get("currency")), "mark": _px(m.get("mark"), r.get("currency")),
                           "open_pct": 0 if r["closed"] else 100, "pnl": pnl, "open_pnl": opn, "realized": r["realized"],
                           "fills": [{"pct": 100, "kind": "open", "px": ep, "dt": r["open_dt"]}], "since": r["open_dt"] or "", "manual": False,
                           "closed": r["closed"], "tp_fired": [], "cl_fired": [], "pending": False, "note": r["note"], "group": r["group"], "feed": r["feed"]})
    opn = [x for x in live_items if not x["closed"]]
    mvs = {r["id"]: (marks.get(r["id"], {}).get("ibkr_market_value") or 0) for r in rows}
    lng = sum(v for v in mvs.values() if v > 0); sht = -sum(v for v in mvs.values() if v < 0)
    pts = [p for p in N if p.get("nlv")]; _anch = ibkr_statement.anchor()      # starting capital from the statement (first sync's NLV was $749,910 vs $750,000)
    base = _anch["capital"] if _anch else (pts[0]["nlv"] if pts else nlv)
    curve = {"x": [p["ts"][:16] for p in pts], "y": [round(p["nlv"] - base, 2) for p in pts]}
    tot = round(nlv - base, 2) if pts else 0.0; ys = curve["y"] or [0]
    peak, mdd = -1e18, 0.0
    for y in ys: peak = max(peak, y); mdd = min(mdd, y - peak)
    closed = [x for x in live_items if x["closed"]]
    stats = {"total": tot, "book_pnl": tot, "mdd": round(mdd, 2), "best": max([x["pnl"] for x in live_items] or [0]), "worst": min([x["pnl"] for x in live_items] or [0]),
             "committed_pct": round((lng + sht) / nlv * 100, 1) if nlv else 0, "gross_pct": round((lng + sht) / nlv * 100, 1) if nlv else 0,
             "net_pct": round((lng - sht) / nlv * 100, 1) if nlv else 0, "long_pct": round(lng / nlv * 100, 1) if nlv else 0, "short_pct": round(sht / nlv * 100, 1) if nlv else 0,
             "n_long": sum(1 for x in opn if x["side"] == "Long"), "n_short": sum(1 for x in opn if x["side"] == "Short"),
             "by_kind": {"options": sum(1 for x in opn if x["kind"] == "options"), "index": sum(1 for x in opn if x["kind"] == "index")},
             "n_live": len(opn), "n_lib": 0, "n_win": sum(1 for x in closed if x["pnl"] > 0), "n_loss": sum(1 for x in closed if x["pnl"] <= 0),
             "win_rate": round(sum(1 for x in closed if x["pnl"] > 0) / len(closed) * 100, 1) if closed else 0,
             "ibkr_daily_pnl": (A.get("pnl") or {}).get("daily"), "ibkr_unrealized": (A.get("pnl") or {}).get("unrealized")}
    book = {"asof": datetime.now().strftime("%B %d, %Y · %I:%M %p ET").replace(" 0", " "), "nav": nlv, "vehicle": "live", "account": A.get("account"),
            "curve": curve, "stats": stats, "live": live_items, "library": []}
    jw("trading_book.json", book)
    jw("live_curve.json", [{"t": p["ts"][:16], "pnl": round(p["nlv"] - base, 2)} for p in pts])
    chk = sum(x["open_pnl"] for x in opn); ib_u = (A.get("pnl") or {}).get("unrealized")
    print(f"live_desk: {len(rows)} ledger rows ({len(opn)} open, {len(closed)} closed), {len(blotter)} fills | NAV {nlv:,.0f} | open P&L {chk:,.0f}"
          + (f" vs IBKR unrealized {ib_u:,.0f}" if ib_u is not None else ""))
    print(f"live_desk: record = IBKR statement up to {STMT_CUT}, API fills after" if STMT_CUT else "live_desk: record = API fills only (no statement in live/import)")
    if FX_MISS: print(f"live_desk: WARNING no USD rate for {sorted(FX_MISS)} - those rows stay in their contract currency (fx_missing on the row)")

if __name__ == "__main__":
    build()
