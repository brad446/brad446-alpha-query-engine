"""
aqi_cockpit.py - the terminal's joined-up views (Brad 2026-09-23 review: "hit them all 1-5").

aqi_trading.py hands build(ctx) its data; this module returns HTML blocks for every tab, built from ONE model of the book:
  * pairs        ratio pairs are one position with one ladder on the ratio (tripwires._PAIRS), not two stocks
  * events       every position's next exit - auto-ladder, desk levels, futures margin ladder, buy-write unit, pair, time - with its
                 distance from the tape, so the Desk, the Exits list and the attention strip all read the same numbers
  * feeds        every position carries the research feed that produced it (feeds.py) - Radar -> Desk -> Completed -> Risk
  * one NAV      every % is on the risk model's NAV ($1.25M), the one the sizing rules use
Pure functions over plain dicts - no I/O except the Windows task query for scheduled orders.
"""
import json, re, subprocess, html as _h
from datetime import datetime, timedelta
from pathlib import Path
from feeds import feed_of, FEED_COLOR

BASE = Path(__file__).parent
POS_C, NEG_C, WARN_C, INFO_C, MUTED_C = "#3fb950", "#f85149", "#e3b341", "#7aa2c8", "#9aa7b8"
SLEEVE = {"Equity": "#58a6ff", "Option": "#bc8cff", "Future": "#56d4c0", "Pair": "#ff8fb1", "Buy-write": "#d2a8ff"}
FUT_TP = [(20, 25), (30, 35), (40, 45), (50, 55), (70, 80), (90, 100)]; FUT_SL = [(-20, 50), (-40, 100)]
PAIR_TP, PAIR_CL = [4, 8, 12, 16], [-3, -6, -9, -12]

def esc(s): return _h.escape(str(s or ""), quote=True)
def num(x):
    try: return float(str(x).replace("$", "").replace(" db", "").replace(" cr", "").replace(",", "").strip())
    except Exception: return None
def money(v, plus=False):
    if v is None: return "&mdash;"
    return ("-" if v < 0 else ("+" if plus else "")) + f"${abs(v):,.0f}"
def pc(v, d=1, plus=True): return "&mdash;" if v is None else (f"{v:+.{d}f}%" if plus else f"{v:.{d}f}%")
def f2(v):
    if v is None: return "&mdash;"
    return f"{v:,.4f}".rstrip("0").rstrip(".") if abs(v) < 20 else f"{v:,.2f}"
def tick_of(p): return (p.get("sym", "") or "").split(" ")[0] or "?"
def feed_chip(f):
    c = FEED_COLOR.get(f, "#8b98a8")
    return f'<span class="fchip" style="--fc:{c}">{esc(f)}</span>'
def sleeve_chip(s): return f'<span class="schip" style="--sc:{SLEEVE.get(s, "#8b98a8")}">{s}</span>'
def side_html(side): return '<span class="sd">&#9650; Long</span>' if (side or "Long") == "Long" else '<span class="sd sh">&#9660; Short</span>'

# ─────────────────────────── pairs ───────────────────────────
def pair_registry():
    """tripwires._PAIRS as [(name, long_id, short_id)] - parsed from source (tripwires is a script, not a module)."""
    try:
        s = (BASE / "tripwires.py").read_text(encoding="utf-8")
        blk = s[s.index("_PAIRS = ["):s.index("]", s.index("_PAIRS = [")) + 1]
        return re.findall(r'\("([^"]+)",\s*"([^"]+)",\s*"([^"]+)"\)', blk)
    except Exception:
        return []

# ─────────────────────────── model ───────────────────────────
class Book:
    def __init__(self, ctx):
        self.c = ctx; self.spec = ctx["spec"]; self.marks = ctx["marks"]; self.nav = ctx["nav"]; self.today = ctx["today"]
        self.open = [p for p in ctx["open_live"] if not p.get("pending")]
        self.byid = {p["id"]: p for p in self.open if p.get("id")}
        self.pairs = []; self.pair_ids = set()
        for name, lid, sid in pair_registry():
            if lid in self.byid and sid in self.byid and name not in {q["name"] for q in self.pairs}:
                self.pairs.append(self._pair(name, lid, sid)); self.pair_ids |= {lid, sid}
        for p in self.open:                                    # legs stamped pair_ladder but missing from the registry
            sp = self.spec.get(p["id"], {})
            if sp.get("pair_ladder") and p["id"] not in self.pair_ids:
                mate = next((q for q in self.open if q["id"] != p["id"] and self.spec.get(q["id"], {}).get("pair_ladder") == sp["pair_ladder"]), None)
                if mate:
                    lid, sid = (p["id"], mate["id"]) if p.get("side") == "Long" else (mate["id"], p["id"])
                    self.pairs.append(self._pair(sp["pair_ladder"], lid, sid)); self.pair_ids |= {lid, sid}

    # quantities / sizes
    def qty(self, sp): return int((sp.get("contracts") if sp.get("contracts") is not None else sp.get("shares")) or 0)
    def sleeve(self, sp):
        if sp.get("asset_class") == "future": return "Future"
        if sp.get("structure") in ("long_equity", "short_index"): return "Equity"
        return "Option"
    def fut_margin(self, sp):
        fl = sp.get("fm_ladder") or {}
        if fl.get("margin"): return float(fl["margin"])
        try:
            from risk_model import FUT_MARGIN, fut_root
            return float(sp.get("margin_per") or FUT_MARGIN.get(fut_root(sp)) or 0) or None
        except Exception:
            return float(sp.get("margin_per") or 0) or None
    def risk_basis(self, sp):
        """$ at risk that the position's P&L is measured against: stock notional, futures margin, option premium / max loss."""
        q = self.qty(sp); m = num(self.marks.get(sp.get("id"), {}).get("mark")) or float(sp.get("entry_prem") or 0)
        mult = float(sp.get("mult") or (1 if sp.get("structure") in ("long_equity", "short_index") else 100))
        s = sp.get("structure", "")
        if sp.get("asset_class") == "future":
            mg = self.fut_margin(sp); return (mg * q, "margin") if mg else (abs(m * mult * q), "notional")
        if s in ("long_equity", "short_index"): return (abs(m * q), "notional")
        e = float(sp.get("entry_prem") or 0)
        if sp.get("premium_kind") == "credit":
            k1, k2 = sp.get("short_strike"), sp.get("long_strike")
            if k1 is not None and k2 is not None: return (max(abs(k1 - k2) - e, 0.01) * mult * q, "max loss")
            return (None, "naked")
        return (e * mult * q, "premium")

    def _pair(self, name, lid, sid):
        lp, sp_ = self.byid[lid], self.byid[sid]; ls, ss = self.spec.get(lid, {}), self.spec.get(sid, {})
        le, se = float(ls.get("entry_prem") or 0), float(ss.get("entry_prem") or 0)
        lm, sm = num(lp.get("mark")), num(sp_.get("mark"))
        r0 = le / se if se else None; r1 = (lm / sm) if (lm and sm) else None
        mv = (r1 / r0 - 1) * 100 if (r0 and r1) else None
        tpf, clf = list(ls.get("pair_tp_fired") or []), list(ls.get("pair_cl_fired") or [])
        gross = abs((lm or le) * self.qty(ls)) + abs((sm or se) * self.qty(ss))
        return {"name": name, "lid": lid, "sid": sid, "long": lp, "short": sp_, "r0": r0, "r1": r1, "move": mv,
                "pnl": (lp.get("pnl") or 0) + (sp_.get("pnl") or 0), "tpf": tpf, "clf": clf, "gross": gross,
                "feed": feed_of(ls), "spec": ls}

    # ── the next exits for one position (price events + time) ──
    # (mark_past: a level the mark is already BEYOND is flagged, not shown as "x% away" - Brad 2026-10-05, the MU L1 cut read
    #  "9.2% away" while the mark sat 9% past it and the rung had not fired)
    def events(self, p):
        sp = self.spec.get(p.get("id"), {}); pid = p.get("id", ""); tk = tick_of(p); out = []
        mk = num(p.get("mark")); ex = self.c["exit_plan"](p)
        def ev(kind, label, level, cur, basis, mech):
            if level is None or cur in (None, 0): return
            out.append({"pid": pid, "tk": tk, "kind": kind, "label": label, "level": level, "cur": cur,
                        "dist": abs(level / cur - 1) * 100, "basis": basis, "mech": mech, "sym": p.get("sym", "")})
        if pid.endswith("_bw_cc"): return out
        if pid.endswith("_bw_stk") and ex:
            nu, nd = len(sp.get("tp_fired") or []), len(sp.get("cl_fired") or []); e = float(sp.get("entry_prem") or 0)
            if nu < 4: ev("take", f"R{nu+1} take", ex["up"][nu], mk, "stock", "Buy-write unit")
            if nu: ev("stop", "trailing stop", e if nu == 1 else ex["up"][nu - 2], mk, "stock", "Buy-write unit")
            elif nd < 4: ev("stop", f"L{nd+1} cut" + (" · L2 = all out" if nd == 1 else ""), ex["dn"][nd], mk, "stock", "Buy-write unit")
        elif sp.get("asset_class") == "future" and (sp.get("fm_ladder") or {}).get("margin"):
            fl = sp["fm_ladder"]; e = float(sp.get("entry_prem") or 0); mult = float(sp.get("mult") or 1)
            sg = -1 if p.get("side") == "Short" else 1; mg = float(fl["margin"]); at = lambda r: e + sg * r / 100 * mg / mult
            done = set(fl.get("tp") or []); nxt = next((i for i in range(len(FUT_TP)) if i not in done), None)
            if nxt is not None: ev("take", f"+{FUT_TP[nxt][0]} zone", at(FUT_TP[nxt][0]), mk, "future", "Futures margin ladder")
            sr = fl.get("stop_R")
            ev("stop", (f"ratchet +{sr:g}" if sr is not None else "-20 stop (50%)"), at(sr if sr is not None else -20), mk, "future", "Futures margin ladder")
        elif sp.get("exit_levels"):
            xl = sp["exit_levels"]; done = set(sp.get("xl_fired") or [])
            nx = [(lv, c) for i, (lv, c) in enumerate(xl.get("targets") or []) if i not in done]
            if nx: ev("take", f"target (to {nx[0][1]}%)", nx[0][0], mk, "price", "Desk levels")
            if xl.get("stop") is not None: ev("stop", "stop (all out)", xl["stop"], mk, "price", "Desk levels")
        elif ex and not sp.get("ladder_exempt"):
            nu, nd = self.c["fired"](p)
            basis = "stock" if (ex.get("index") or ex.get("equity_ladder")) else "option value"
            cur = ex.get("uspot") if ex.get("equity_ladder") else mk
            if nu < 4: ev("take", f"R{nu+1} take", ex["up"][nu], cur, basis, "Auto-ladder")
            if nu == 1 and not ex.get("equity_ladder"):              # the R1 stage (ladder.r1_actions)
                from ladder import r1_levels
                e = float(sp.get("entry_prem") or 0); fav = "hi" if ex["up"][0] > e else "lo"
                R1, R2, push, mid = r1_levels({"tp": ex["up"]}, e)
                fpk = self.marks.get(pid, {}).get("run_hi" if fav == "hi" else "run_lo")
                pushed = fpk is not None and (fpk >= push if fav == "hi" else fpk <= push)
                if pushed and not sp.get("r1_split"): ev("stop", "R1 re-test · 50% out", R1, cur, basis, "Auto-ladder · R1 rule")
                ev("stop", "mid stop · " + ("final 30%" if sp.get("r1_split") else "balance"), mid, cur, basis, "Auto-ladder · R1 rule")
            elif nu >= 2: ev("stop", f"ratchet (R{nu-1})", ex["up"][nu - 2], cur, basis, "Auto-ladder")
            elif nd < 4: ev("stop", f"L{nd+1} cut" + (" · L2 = all out" if nd == 1 else ""), ex["dn"][nd], cur, basis, "Auto-ladder")
        return mark_past(out)

    def pair_events(self, q):
        out = []
        if not (q["r0"] and q["r1"]): return out
        lvl = lambda pct: q["r0"] * (1 + pct / 100)
        n = len(q["tpf"])
        def ev(kind, label, pct):
            L = lvl(pct); out.append({"pid": q["lid"], "tk": q["name"], "kind": kind, "label": label, "level": L, "cur": q["r1"],
                                      "dist": abs(L / q["r1"] - 1) * 100, "basis": "ratio", "mech": "Pair ladder", "sym": q["name"]})
        if n < 4: ev("take", f"R{n+1} +{PAIR_TP[n]}%", PAIR_TP[n])
        if n: ev("stop", f"ratchet {'+0.2' if n == 1 else '+' + str(PAIR_TP[n-2])}%", 0.2 if n == 1 else PAIR_TP[n - 2])
        else:
            k = len(q["clf"])
            if k < 4: ev("stop", f"L{k+1} {PAIR_CL[k]}%" + (" · L2 = all out" if k == 1 else ""), PAIR_CL[k])
        return mark_past(out)

    def time_info(self, sp):
        hz = int(sp.get("horizon_d") or 0) + int(sp.get("horizon_ext") or 0); don = int(sp.get("days_on") or 0)
        if sp.get("expiry"):
            try:
                dd = (datetime.strptime(sp["expiry"], "%Y-%m-%d") - datetime.strptime(self.today, "%Y-%m-%d")).days
                if sp.get("horizon_src") == "expiry" or not hz: return {"txt": f"exp {sp['expiry'][5:]} ({dd}d)", "due": dd <= 1, "soon": dd <= 3, "left": dd}
            except Exception: pass
        if not hz: return {"txt": f"D{don}" if don else "&mdash;", "due": False, "soon": False, "left": None}
        return {"txt": f"D{don}/{hz}", "due": don >= hz, "soon": hz - 2 <= don < hz, "left": hz - don}

    def all_events(self):
        ev = []
        for p in self.open:
            if p["id"] in self.pair_ids: continue
            ev += self.events(p)
        for q in self.pairs: ev += self.pair_events(q)
        return sorted(ev, key=lambda e: e["dist"])

    def stale(self, p):
        """mark older than 75 min during US equity hours (Mon-Fri 09:40-16:05) = stale"""
        now = datetime.now()
        if now.weekday() >= 5 or not (now.replace(hour=9, minute=40) <= now <= now.replace(hour=16, minute=5)): return None
        a = str(self.marks.get(p.get("id"), {}).get("asof", ""))[:16]
        try: t = datetime.strptime(a, "%Y-%m-%d %H:%M")
        except Exception: return None
        age = (now - t).total_seconds() / 60
        return round(age) if age > 75 else None

# ─────────────────────────── Desk ───────────────────────────
def desk_html(B, ctx):
    X = (ctx.get("riskm") or {}).get("exp_", {}) or {}; C = (ctx.get("riskm") or {}).get("completed", {}) or {}
    nav = B.nav
    tiles = [
        ("Open P&L", money(ctx["open_pnl"], True), f"{ctx['open_pnl']/nav*100:+.2f}% of NAV", ctx["open_pnl"]),
        ("Today", money(ctx["day"], True), f"{ctx['day']/nav*100:+.2f}% of NAV", ctx["day"]),
        ("Realized since Aug 3", money(ctx["realized"], True), "booked, open + closed trades", ctx["realized"]),
        ("Banked", money(C.get("total"), True), f"{C.get('n', 0)} trades exited in full", C.get("total") or 0),
        ("Gross", f"{X.get('gross_pct', 0)}%", f"${X.get('gross', 0)/1000:,.0f}k &middot; margin for futures", None),
        ("Net", f"{X.get('net_pct', 0):+}%", f"long {X.get('long_pct', 0)}% &middot; short {X.get('short_pct', 0)}%", None),
        ("Largest theme", f"{(X.get('themes') or [{}])[0].get('gross_pct', 0)}%", esc((X.get("themes") or [{}])[0].get("theme", "")), None),
        ("1-day VaR 95%", f"-{X.get('var95_pct', 0)}%", f"hist -{X.get('hvar95_pct', 0)}%", None),
    ]
    kpi = "".join(f'<div class="kt"><div class="ktl">{l}</div><div class="ktv {("up" if v is not None and v >= 0 else "dn") if v is not None else ""}">{val}</div><div class="kts">{s}</div></div>'
                  for l, val, s, v in tiles)
    return f'<div class="kstrip">{kpi}</div>' + attention_html(B, ctx) + book_html(B, ctx)

def attention_html(B, ctx):
    rows = []
    for e in B.all_events():
        if e["dist"] > 1.5: break
        u = "hot" if e["dist"] < 0.5 else "warn"
        rows.append((0 if u == "hot" else 1, e["dist"], u, e["mech"], f'<b>{esc(e["tk"])}</b> &rarr; {esc(e["label"])}',
                     f'{e["dist"]:.1f}% &middot; {f2(e["level"])} <span class="dim">({e["basis"]})</span>'))
    for p in B.open:
        sp = B.spec.get(p["id"], {}); t = B.time_info(sp)
        if p["id"].endswith("_bw_cc"): continue
        if t["due"]: rows.append((0, 0, "hot", "Clock", f'<b>{esc(tick_of(p))}</b> &#9201; time exit due', t["txt"]))
        elif t["soon"]: rows.append((1, 5, "warn", "Clock", f'<b>{esc(tick_of(p))}</b> &#9201; time exit soon', t["txt"]))
        age = B.stale(p)
        if age: rows.append((1, 6, "warn", "Stale mark", f'<b>{esc(tick_of(p))}</b> mark is {age} min old', esc(str(B.marks.get(p["id"], {}).get("asof", ""))[:22])))
        if sp.get("ladder_exempt") and not (sp.get("exit_levels") or sp.get("fm_ladder") or "_bw_" in p["id"] or p["id"] in B.pair_ids or sp.get("expiry")):
            rows.append((0, 1, "hot", "Unguarded", f'<b>{esc(tick_of(p))}</b> has no price exit', "set levels on Exits"))
    today_fills = [o for o in ctx["order_log"] if str(o.get("ts", ""))[:10] == B.today and o.get("action") in ("sell", "trim", "cut", "cover")]
    if today_fills:
        rl = sum((o.get("realized") or 0) for o in today_fills)
        rows.append((2, 0, "note", "Fills today", f'{len(today_fills)} exit fill(s) today &middot; <a href="orders_done.html">Completed Orders &rarr;</a>', money(rl, True)))
    for t in ((ctx.get("riskm") or {}).get("exp_", {}) or {}).get("themes", []):
        if t["theme"] != "Other" and t["gross_pct"] >= 20:
            rows.append((1, 7, "warn", "Concentration", f'<b>{esc(t["theme"])}</b> is {t["gross_pct"]}% of NAV', esc(", ".join(t["names"][:7]))))
    rows.sort(key=lambda r: (r[0], r[1]))
    if not rows:
        body = '<div class="arow ok"><span class="adot"></span><span class="acat">Clear</span><span class="atxt">Nothing within 1.5% of an exit, no time exits due, no stale marks.</span><span></span></div>'
    else:
        body = "".join(f'<div class="arow {u}"><span class="adot"></span><span class="acat">{c}</span><span class="atxt">{t}</span><span class="aval">{v}</span></div>' for _, _, u, c, t, v in rows[:14])
    return f'<div class="ksec"><h3>Needs attention <span>{len(rows)}</span></h3><div class="arail">{body}</div></div>'

def mark_past(evs):
    """take and stop bracket the mark; a level on the far side of the mark (vs the opposite rung) has been crossed without firing."""
    tk = next((e for e in evs if e["kind"] == "take"), None); st = next((e for e in evs if e["kind"] == "stop"), None)
    if tk and st and tk["level"] != st["level"] and tk["cur"] == st["cur"]:
        up = tk["level"] > st["level"]; c = tk["cur"]
        for e in evs:
            past = (c <= e["level"] if up else c >= e["level"]) if e["kind"] == "stop" else (c >= e["level"] if up else c <= e["level"])
            if past: e["past"] = True; e["dist"] = 0.0
    return evs

def book_rows(B, ctx):
    """one row per TRADE: pairs combined, buy-write stock + call combined, singles as-is."""
    rows = []; nav = B.nav
    for q in B.pairs:
        evs = q and B.pair_events(q); nx = min(evs, key=lambda e: e["dist"]) if evs else None
        t = B.time_info(q["spec"])
        rows.append({"tk": q["name"], "desc": "ratio pair &middot; one ladder on the ratio", "side": "Long", "sleeve": "Pair", "feed": q["feed"],
                     "size": q["gross"] / nav * 100, "sizeb": "gross", "entry": f2(q["r0"]), "mark": f2(q["r1"]), "pnl": q["pnl"],
                     "move": q["move"], "moveb": "ratio", "next": nx, "time": t, "ids": [q["lid"], q["sid"]], "spark": q["lid"]})
    for p in B.open:
        pid = p["id"]
        if pid in B.pair_ids or pid.endswith("_bw_cc"): continue
        sp = B.spec.get(pid, {}); sl = B.sleeve(sp); pnl = p.get("pnl") or 0
        basis, bkind = B.risk_basis(sp)
        if pid.endswith("_bw_stk"):
            cc = B.byid.get(pid[:-4] + "_cc"); sl = "Buy-write"
            if cc: pnl += cc.get("pnl") or 0
        e, m = num(p.get("entry")), num(p.get("mark"))
        if sl in ("Equity", "Buy-write", "Future") and e and m:
            move = (m / e - 1) * 100 * (1 if p.get("side") == "Long" else -1); moveb = "price"
        else:
            move = (pnl / basis * 100) if basis else None; moveb = f"of {bkind}"
        evs = B.events(p); nx = min(evs, key=lambda x: x["dist"]) if evs else None
        desc = (p.get("sym", "") or "")
        desc = desc[len(tick_of(p)):].strip(" -·") if desc.startswith(tick_of(p)) else desc
        size = (basis / nav * 100) if basis else None
        desc = re.sub(r"\s*-\s*(Best Trades|Testing 15)$", "", desc)
        rows.append({"tk": tick_of(p), "desc": esc(desc[:40] + ("…" if len(desc) > 40 else "")), "side": p.get("side", "Long"), "sleeve": sl, "feed": feed_of(sp or p),
                     "size": size, "sizeb": bkind, "entry": esc(p.get("entry", "")), "mark": esc(p.get("mark", "")), "pnl": pnl,
                     "move": move, "moveb": moveb, "next": nx, "time": B.time_info(sp), "ids": [pid], "spark": pid})
    return rows

def book_html(B, ctx):
    rows = book_rows(B, ctx); spark = ctx["spark"]
    def nxt(n):
        if not n: return '<span class="dim">&mdash;</span>'
        c = NEG_C if n["kind"] == "stop" else POS_C; hot = " hot" if n["dist"] < 1.5 else ""
        far = (f'<b style="color:{NEG_C}">PAST &middot; not fired</b>' if n.get("past") else f'<span class="dim">{n["dist"]:.1f}% away</span>')
        return (f'<span class="nx{hot}"><b style="color:{c}">{esc(n["label"])}</b> {f2(n["level"])} {far}</span>')
    def tcell(t):
        col = NEG_C if t["due"] else (WARN_C if t["soon"] else MUTED_C)
        return f'<span style="color:{col};font-weight:700">{t["txt"]}{" &#9201;" if (t["due"] or t["soon"]) else ""}</span>'
    trs = ""
    for r in sorted(rows, key=lambda r: -(r["pnl"] or 0)):
        trs += (f'<tr data-sleeve="{r["sleeve"]}" data-feed="{esc(r["feed"])}" data-pnl="{r["pnl"] or 0}" data-size="{r["size"] or 0}" '
                f'data-dist="{r["next"]["dist"] if r["next"] else 999}" data-move="{r["move"] if r["move"] is not None else -999}" onclick="tpOpen(&#39;{r["spark"]}&#39;)">'
                f'<td class="pos"><b>{esc(r["tk"])}</b><div class="sub">{r["desc"]}</div></td>'
                f'<td class="l">{side_html(r["side"])}</td><td class="l">{sleeve_chip(r["sleeve"])}</td><td class="l">{feed_chip(r["feed"])}</td>'
                f'<td class="num">{pc(r["size"], 1, False) if r["size"] else "&mdash;"}<div class="sub">{r["sizeb"]}</div></td>'
                f'<td class="num">{r["entry"]} &rarr; {r["mark"]}</td>'
                f'<td class="num {"up" if (r["pnl"] or 0) >= 0 else "dn"}"><b>{money(r["pnl"], True)}</b></td>'
                f'<td class="num">{pc(r["move"])}<div class="sub">{r["moveb"]}</div></td>'
                f'<td class="l">{nxt(r["next"])}</td><td class="num">{tcell(r["time"])}</td><td>{spark(r["spark"])}</td></tr>')
    sleeves = sorted({r["sleeve"] for r in rows}); feeds_ = sorted({r["feed"] for r in rows})
    flt = ('<div class="bfilt"><button class="on" data-f="all">All {n}</button>'.format(n=len(rows))
           + "".join(f'<button data-f="s:{s}">{s}</button>' for s in sleeves) + '<span class="bsep"></span>'
           + "".join(f'<button data-f="f:{esc(f)}">{esc(f)}</button>' for f in feeds_) + '</div>')
    head = ('<thead><tr><th class="l">Trade</th><th class="l">Side</th><th class="l">Type</th><th class="l">Feed</th>'
            '<th data-k="size">Size &#8597;</th><th>Entry &rarr; mark</th><th data-k="pnl">P&amp;L &#8597;</th><th data-k="move">Move &#8597;</th>'
            '<th class="l" data-k="dist">Next exit &#8597;</th><th>Time</th><th>Daily P&amp;L</th></tr></thead>')
    js = r"""<script>(function(){var T=document.getElementById('bktab');if(!T)return;var tb=T.tBodies[0];
document.querySelectorAll('.bfilt button').forEach(function(b){b.onclick=function(){document.querySelectorAll('.bfilt button').forEach(function(x){x.classList.remove('on')});b.classList.add('on');var f=b.dataset.f;
 [].forEach.call(tb.rows,function(r){var ok=f==='all'||(f.slice(0,2)==='s:'&&r.dataset.sleeve===f.slice(2))||(f.slice(0,2)==='f:'&&r.dataset.feed===f.slice(2));r.style.display=ok?'':'none';});};});
T.querySelectorAll('th[data-k]').forEach(function(th){var asc=false;th.style.cursor='pointer';th.onclick=function(){var k=th.dataset.k;asc=!asc;var rs=[].slice.call(tb.rows);
 rs.sort(function(a,b){return (asc?1:-1)*(parseFloat(a.dataset[k])-parseFloat(b.dataset[k]));});rs.forEach(function(r){tb.appendChild(r);});};});})();</script>"""
    return (f'<div class="ksec"><h3>The book <span>{len(rows)} trades &middot; pairs and buy-writes shown as one trade &middot; click a row for its day-by-day P&amp;L</span></h3>'
            f'{flt}<div class="tw"><table id="bktab" class="bk">{head}<tbody>{trs}</tbody></table></div></div>{js}')

# ─────────────────────────── Exits: the vertical price board ───────────────────────────
def vboard(levels, cur, entry, basis="price", h=270, w=430):
    """One position's exits on a VERTICAL price axis (Brad 2026-09-23: "a vertical price board for each position").
    levels: [{"px", "lab", "kind": take|stop|ratchet, "state": done|next|pend}]. Higher price is always up, so a short's
    take-profits sit BELOW and its stops ABOVE. The live price is the gold pill on the rail; the band from entry to it is
    green in profit, red in loss; fired rungs are dimmed and dashed; the next rung on each side glows."""
    pts = [l["px"] for l in levels if l.get("px") is not None] + [v for v in (cur, entry) if v is not None]
    if not pts or cur is None: return ""
    lo, hi = min(pts), max(pts); pad = (hi - lo) * 0.07 or abs(cur) * 0.01 or 1; lo -= pad; hi += pad
    T, Bm = 14, 14; H = h - T - Bm; RX = 196
    y = lambda v: T + (hi - v) / (hi - lo) * H
    col = {"take": POS_C, "stop": NEG_C, "ratchet": WARN_C, "info": INFO_C}
    out = [f'<svg viewBox="0 0 {w} {h}" class="vb" role="img" aria-label="exit levels on a price axis">',
           f'<line x1="{RX}" y1="{T-6}" x2="{RX}" y2="{h-Bm+6}" stroke="#26313f" stroke-width="2"/>']
    if entry is not None:                                   # entry -> live band on the rail
        y0, y1 = sorted((y(entry), y(cur)))
        good = None
        for l in levels:
            if l["kind"] == "take" and l.get("px") is not None:
                good = (cur >= entry) == (l["px"] >= entry); break
        bc = (POS_C if good else NEG_C) if good is not None else INFO_C
        out.append(f'<rect x="{RX-4}" y="{y0:.1f}" width="8" height="{max(y1 - y0, 1.5):.1f}" rx="3" fill="{bc}" opacity=".55"/>')
    # labels: true y for the tick, nudged y for the text so close rungs never overprint
    items = sorted([dict(l, yy=y(l["px"])) for l in levels if l.get("px") is not None]
                   + ([{"px": entry, "kind": "entry", "yy": y(entry), "lab": ""}] if entry is not None else []), key=lambda l: l["yy"])
    last = -99
    for l in items:
        l["ty"] = max(l["yy"], last + 13); last = l["ty"]
    for l in items:
        if l["kind"] == "entry":
            out.append(f'<line x1="{RX-58}" y1="{l["yy"]:.1f}" x2="{RX+58}" y2="{l["yy"]:.1f}" stroke="{MUTED_C}" stroke-width="1.2" stroke-dasharray="2 3"/>'
                       f'<text x="{RX+64}" y="{l["ty"]+3.5:.1f}" class="vbp" fill="{MUTED_C}">entry {f2(entry)}</text>')
            continue
        c = col.get(l["kind"], MUTED_C); st = l.get("state", "pend")
        op = ".35" if st == "done" else "1"; dash = ' stroke-dasharray="4 3"' if st == "done" else ""
        sw = "2.6" if st == "next" else "1.4"
        out.append(f'<g opacity="{op}"><line x1="{RX-58}" y1="{l["yy"]:.1f}" x2="{RX+58}" y2="{l["yy"]:.1f}" stroke="{c}" stroke-width="{sw}"{dash}/>'
                   + (f'<line x1="{RX-58}" y1="{l["yy"]:.1f}" x2="{RX+58}" y2="{l["yy"]:.1f}" stroke="{c}" stroke-width="7" opacity=".18"/>' if st == "next" else "")
                   + (f'<line x1="{RX-62}" y1="{l["ty"]:.1f}" x2="{RX-58}" y2="{l["yy"]:.1f}" stroke="{c}" stroke-width="1"/>' if abs(l["ty"] - l["yy"]) > 1 else "")
                   + f'<text x="{RX-64}" y="{l["ty"]+3.5:.1f}" text-anchor="end" class="vbl" fill="{c}"{" font-weight=\"800\"" if st == "next" else ""}>{esc(l["lab"])}{" ✓" if st == "done" else ""}</text>'
                   + f'<text x="{RX+64}" y="{l["ty"]+3.5:.1f}" class="vbp" fill="{c}"{" font-weight=\"800\"" if st == "next" else ""}>{f2(l["px"])}</text></g>')
    yc = y(cur); lab = "now " + f2(cur); pw = 12 + 6.4 * len(lab); PX = w - pw - 2   # the live price: its own column, right of the price labels
    out.append(f'<line x1="{RX-58}" y1="{yc:.1f}" x2="{RX+58}" y2="{yc:.1f}" stroke="#d4a24e" stroke-width="1.8"/>'
               f'<rect x="{PX:.1f}" y="{yc-9:.1f}" width="{pw:.1f}" height="18" rx="9" fill="#d4a24e"/>'
               f'<text x="{PX+pw/2:.1f}" y="{yc+4:.1f}" text-anchor="middle" class="vbc">{lab}</text>'
               f'<circle cx="{RX}" cy="{yc:.1f}" r="5" fill="#d4a24e" stroke="#0d1219" stroke-width="2"/>')
    out.append(f'<text x="{w-4}" y="{h-2}" text-anchor="end" class="vbx">{esc(basis)}</text></svg>')
    return "".join(out)

def rung_state(i, fired, active=True):
    return "done" if i < fired else ("next" if (i == fired and active) else "pend")

# ─────────────────────────── Exits ───────────────────────────
def exits_next_html(B):
    ev = B.all_events()
    if not ev: return ""
    tr = "".join(f'<tr><td class="pos"><b>{esc(e["tk"])}</b></td><td class="l"><b style="color:{NEG_C if e["kind"] == "stop" else POS_C}">{esc(e["label"])}</b></td>'
                 f'<td class="num">{f2(e["level"])}</td><td class="num">{f2(e["cur"])}</td>'
                 f'<td class="num {"dn" if e["dist"] < 0.5 else ""}"><b>{e["dist"]:.1f}%</b></td><td class="l dim">{e["mech"]} &middot; {e["basis"]}</td></tr>'
                 for e in ev[:18])
    return (f'<div class="ksec"><h3>Next events <span>nearest first &middot; every mechanism &middot; distance from the last mark</span></h3>'
            f'<div class="tw"><table><thead><tr><th class="l">Position</th><th class="l">Event</th><th>Level</th><th>Now</th><th>Distance</th><th class="l">Mechanism</th></tr></thead><tbody>{tr}</tbody></table></div></div>')

def pair_cards(B, ctx):
    out = []
    for q in B.pairs:
        n, k = len(q["tpf"]), len(q["clf"])
        rung = lambda pct: f2(q["r0"] * (1 + pct / 100)) if q["r0"] else "&mdash;"
        tp = "".join(f'<div class="rung {"rdone" if i < n else ("rnext" if i == n else "")}"><span class="rf">+{v}% &middot; {c}%</span><span class="rl">{rung(v)}</span></div>'
                     for i, (v, c) in enumerate(zip(PAIR_TP, [20, 30, 30, 20])))
        cl = "".join(f'<div class="rung {"rdone" if i < k else ("rnext" if i == k and not n else "")}"><span class="rf">{v}% &middot; {"all" if i == 1 else c}</span><span class="rl">{rung(v)}</span></div>'
                     for i, (v, c) in enumerate(zip(PAIR_CL, ["20%", "30%", "30%", "20%"])) if i <= 1)
        R = lambda pct: q["r0"] * (1 + pct / 100) if q["r0"] else None
        lv = [{"px": R(v), "lab": f"R{i+1} +{v}% · {c}%", "kind": "take", "state": rung_state(i, n)} for i, (v, c) in enumerate(zip(PAIR_TP, [20, 30, 30, 20]))]
        if n: lv.append({"px": R(0.2 if n == 1 else PAIR_TP[n - 2]), "lab": "ratchet " + ("+0.2%" if n == 1 else f"+{PAIR_TP[n-2]}%"), "kind": "ratchet", "state": "next"})
        else: lv += [{"px": R(v), "lab": f"L{i+1} {v}% · " + ("all out" if i == 1 else "20%"), "kind": "stop", "state": rung_state(i, k)} for i, v in enumerate(PAIR_CL[:2])]
        evs = B.pair_events(q); t = B.time_info(q["spec"])
        parts = " &nbsp;&middot;&nbsp; ".join(f'{esc(e["label"])} <b>{f2(e["level"])}</b> ({e["dist"]:.1f}%)' for e in evs)
        col = POS_C if q["pnl"] >= 0 else NEG_C
        out.append(f'<div class="xcard"><div class="xh"><span class="pos">{esc(q["name"])} &middot; long {esc(tick_of(q["long"]))} / short {esc(tick_of(q["short"]))}</span>'
                   f'<span class="xmark">ratio {f2(q["r0"])} &rarr; {f2(q["r1"])} ({pc(q["move"])})</span><span class="xpnl" style="color:{col}">{money(q["pnl"], True)}</span></div>'
                   f'<div class="xsub"><span class="xmech" style="color:{SLEEVE["Pair"]};border-color:{SLEEVE["Pair"]}55;background:{SLEEVE["Pair"]}14">PAIR LADDER</span>'
                   f'One ladder on the ratio (tripwires): take 20-30-30-20 at +4/+8/+12/+16%; cut 20% at -3%, and L2 (-6%) takes the whole balance. '
                   f'After a take, the balance ratchets (+0.2% after R1, then the prior rung). Both legs trade together.</div>'
                   f'<div class="vbw">{vboard(lv, q["r1"], q["r0"], "ratio " + esc(q["name"]))}</div>'
                   f'<div class="xnext">{parts}</div><span class="xtime">Time exit: {t["txt"]}</span></div>')
    return out

# ─────────────────────────── Radar: one ranked table ───────────────────────────
def _dir(v):
    s = str(v or "").lower()
    if s in ("long", "buy", "bull", "up"): return "long"
    if s in ("short", "sell", "fade", "bear"): return "short"
    return s or "long"
def _key(s):
    s = str(s or "").upper().strip()
    return re.sub(r"\s+VS\s+", "/", s)

def radar_table(rs, gapstand, held_pnl):
    rs = rs or {}; ideas = {}
    def add(sym, d, feed, edge=None, win=None, base=None, med=None, dur="", href="", extra=""):
        k = (_key(sym), _dir(d))
        r = ideas.setdefault(k, {"sym": _key(sym), "dir": _dir(d), "feeds": [], "edge": None, "win": None, "base": None, "med": None, "dur": "", "href": ""})
        if feed in [f["feed"] for f in r["feeds"]]: return
        r["feeds"].append({"feed": feed, "edge": edge, "win": win, "extra": extra, "href": href})
        if edge is not None and (r["edge"] is None or edge > r["edge"]):
            r.update({"edge": edge, "win": win, "base": base, "med": med, "dur": dur or r["dur"], "href": href or r["href"]})
        elif r["win"] is None and win is not None:
            r.update({"win": win, "med": med, "dur": dur or r["dur"], "href": href or r["href"]})
    for x in rs.get("best_trades", []):
        add(x["tk"], x["dir"], "Best Trades", x.get("edge"), extra=(x.get("name") if x.get("status") == "deploy" else f'{x.get("status")}: {x.get("reason", "")}'))
    for x in rs.get("testing15", []): add(x["sym"], x["dir"], "Testing 15", x.get("edge"), x.get("win"), x.get("base"), x.get("med"), x.get("dur", ""), x.get("href", ""))
    for x in rs.get("ensemble", []): add(x["sym"], x.get("side"), "Ensemble 25", x.get("edge"), x.get("odds"), x.get("base"), x.get("med"), x.get("dur", ""), x.get("href", ""))
    for x in gapstand or []:
        d = "long" if (x.get("med") or 0) >= 0 else "short"
        add(x.get("tk") or x.get("name"), d, "Gap Study", None, x.get("win"), None, x.get("med"), "10 sessions", x.get("href", ""), ("LIVE " if x.get("live") else "") + x.get("glabel", ""))
    for k, fname in (("weekly", "Weekly Ideas"), ("weekly_spreads", "Weekly Spreads"), ("singles", "Daily Testing"), ("etfs", "Daily Testing"),
                     ("commodities", "Daily Testing"), ("ratios", "Ratio Spreads")):
        for x in rs.get(k, []):
            add(x["sym"], x.get("side") or x.get("trade"), fname, x.get("edge"), x.get("odds"), x.get("base"), x.get("med"), x.get("dur", ""), x.get("href", ""), x.get("basis", "")[:60])
    for x in rs.get("screener", []): add(x["sym"], x.get("dir"), "Spread Screener", None, None, None, None, "", "", f'Z {x.get("zc")} &middot; {x.get("verdict", "")}')
    rows = list(ideas.values())
    both = {r["sym"] for r in rows if (r["sym"], "long") in ideas and (r["sym"], "short") in ideas}
    for r in rows:
        r["n"] = len(r["feeds"]); r["conflict"] = r["sym"] in both
        r["held"] = held_pnl.get(r["sym"].split("/")[0]) if "/" not in r["sym"] else held_pnl.get(r["sym"])
        r["score"] = r["n"] * 10 + (r["edge"] if r["edge"] is not None else ((r["win"] or 50) - 50) / 2)
    rows.sort(key=lambda r: -r["score"])
    def deploy_cell(r):
        bt = next((f for f in r["feeds"] if f["feed"] == "Best Trades"), None)
        if not bt: return '<span class="dim">&mdash;</span>'
        ok = not str(bt["extra"]).startswith(("skip", "held"))
        return f'<span style="color:{POS_C if ok else MUTED_C};font-weight:{800 if ok else 500}">{esc(bt["extra"])}</span>'
    trs = ""
    for i, r in enumerate(rows, 1):
        chips = "".join(f'<span class="fchip" style="--fc:{FEED_COLOR.get(f["feed"], "#8b98a8")}" title="{esc(f["extra"])}">{esc(f["feed"])}'
                        + (f' <b>{f["edge"]:+.0f}</b>' if f["edge"] is not None else "") + '</span>' for f in r["feeds"])
        held = (f'<span class="hbadge">HELD {money(r["held"], True)}</span>' if r["held"] is not None else "")
        conf = '<span class="cbadge" title="another feed flags the opposite direction">&#9888; conflict</span>' if r["conflict"] else ""
        sym = f'<a href="{esc(r["href"])}" target="_blank">{esc(r["sym"])}</a>' if r["href"] else esc(r["sym"])
        wb = (f'{r["win"]:.0f}%' + (f' <span class="dim">vs {r["base"]:.0f}%</span>' if r["base"] is not None else "")) if isinstance(r["win"], (int, float)) else "&mdash;"
        trs += (f'<tr data-dir="{r["dir"]}" data-held="{1 if r["held"] is not None else 0}" data-n="{r["n"]}" data-feeds="{esc("|".join(f["feed"] for f in r["feeds"]))}" data-sym="{esc(r["sym"])}" '
                f'data-edge="{r["edge"] if r["edge"] is not None else -99}" data-win="{r["win"] if isinstance(r["win"], (int, float)) else -1}" data-score="{r["score"]:.2f}">'
                f'<td class="num dim">{i}</td><td class="pos"><b>{sym}</b> {held}{conf}</td><td class="l">{side_html("Long" if r["dir"] == "long" else "Short")}</td>'
                f'<td class="num"><b>{r["n"]}</b></td><td class="l fchips">{chips}</td>'
                f'<td class="num">{("<b>%+.0f</b> pts" % r["edge"]) if r["edge"] is not None else "&mdash;"}</td><td class="num">{wb}</td>'
                f'<td class="num">{pc(r["med"]) if isinstance(r["med"], (int, float)) else "&mdash;"}</td><td class="num dim">{esc(r["dur"])}</td><td class="l">{deploy_cell(r)}</td></tr>')
    allfeeds = sorted({f["feed"] for r in rows for f in r["feeds"]})
    ctl = ('<div class="rctl"><input id="rq" placeholder="Search ticker..." autocomplete="off">'
           '<select id="rdir"><option value="">Both directions</option><option value="long">Long</option><option value="short">Short</option></select>'
           '<select id="rheld"><option value="">Held or not</option><option value="0">Not held</option><option value="1">Held</option></select>'
           '<select id="rn"><option value="1">Any confluence</option><option value="2">2+ feeds</option><option value="3">3+ feeds</option></select>'
           '<select id="rf"><option value="">Every feed</option>' + "".join(f'<option>{esc(f)}</option>' for f in allfeeds) + '</select>'
           f'<span class="dim" id="rcount">{len(rows)} ideas</span></div>')
    js = r"""<script>(function(){var T=document.getElementById('rtab');if(!T)return;var tb=T.tBodies[0];
function ap(){var q=(document.getElementById('rq').value||'').toUpperCase(),d=document.getElementById('rdir').value,h=document.getElementById('rheld').value,n=+document.getElementById('rn').value,f=document.getElementById('rf').value,c=0;
 [].forEach.call(tb.rows,function(r){var ok=(!q||r.dataset.sym.indexOf(q)>=0)&&(!d||r.dataset.dir===d)&&(!h||r.dataset.held===h)&&(+r.dataset.n>=n)&&(!f||r.dataset.feeds.split('|').indexOf(f)>=0);r.style.display=ok?'':'none';if(ok)c++;});
 document.getElementById('rcount').textContent=c+' ideas';}
['rq','rdir','rheld','rn','rf'].forEach(function(id){var e=document.getElementById(id);e.oninput=ap;e.onchange=ap;});
T.querySelectorAll('th[data-k]').forEach(function(th){var asc=false;th.style.cursor='pointer';th.onclick=function(){var k=th.dataset.k;asc=!asc;var rs=[].slice.call(tb.rows);
 rs.sort(function(a,b){return (asc?1:-1)*(parseFloat(a.dataset[k])-parseFloat(b.dataset[k]));});rs.forEach(function(r){tb.appendChild(r);});};});})();</script>"""
    head = ('<thead><tr><th>#</th><th class="l">Idea</th><th class="l">Side</th><th data-k="n">Feeds &#8597;</th><th class="l">Flagged by (edge in pts)</th>'
            '<th data-k="edge">Best edge &#8597;</th><th data-k="win">Win vs base &#8597;</th><th>Median</th><th>Horizon</th><th class="l">Deployable (Best Trades rules)</th></tr></thead>')
    return (f'<div class="ksec"><h3>Every idea, one row <span>{len(rows)} ideas from {len(allfeeds)} feeds &middot; ranked by confluence (independent feeds agreeing), then edge over base</span></h3>'
            f'{ctl}<div class="tw"><table id="rtab" class="rt">{head}<tbody>{trs}</tbody></table></div></div>{js}')

# ─────────────────────────── P&L extras ───────────────────────────
def bench_svg(riskm, live_curve):
    """the book's daily P&L vs SPY bought with the same NAV on day one."""
    spy = (riskm or {}).get("spy") or {}
    if not live_curve or not spy.get("x"): return ""
    book = {}
    for pt in live_curve: book[pt["t"][:10]] = pt["pnl"]
    xs = [d for d in sorted(book) if d >= spy["x"][0]]; sm = dict(zip(spy["x"], spy["y"]))
    ys_b = [book[d] for d in xs]; last = None; ys_s = []
    for d in xs:
        last = sm.get(d, last); ys_s.append(last if last is not None else 0)
    if len(xs) < 2: return ""
    W, H, PL, PR, PT, PB = 1000, 300, 70, 14, 26, 32; PW, PH = W - PL - PR, H - PT - PB
    allv = ys_b + ys_s; mn, mx = min(0, min(allv)), max(0, max(allv)); pad = (mx - mn) * .08 or 1; mn -= pad; mx += pad
    sx = lambda i: PL + i / (len(xs) - 1) * PW; sy = lambda v: PT + (mx - v) / (mx - mn) * PH
    g = "".join(f'<line x1="{PL}" y1="{sy(mn + (mx-mn)*k/4):.1f}" x2="{W-PR}" y2="{sy(mn + (mx-mn)*k/4):.1f}" stroke="#1c2430"/>'
                f'<text x="{PL-8}" y="{sy(mn + (mx-mn)*k/4)+4:.1f}" text-anchor="end" class="axl">${mn + (mx-mn)*k/4:,.0f}</text>' for k in range(5))
    line = lambda ys: "M" + " L".join(f"{sx(i):.1f} {sy(v):.1f}" for i, v in enumerate(ys))
    lab = "".join(f'<text x="{sx(i):.1f}" y="{H-10}" text-anchor="middle" class="axl">{xs[i][5:]}</text>' for i in (0, len(xs)//2, len(xs)-1))
    zero = f'<line x1="{PL}" y1="{sy(0):.1f}" x2="{W-PR}" y2="{sy(0):.1f}" stroke="#3a4453"/>'
    alpha = ys_b[-1] - ys_s[-1]
    leg = (f'<rect x="{PL}" y="7" width="11" height="11" rx="2" fill="{POS_C}"/><text x="{PL+16}" y="17" class="axl">the book {money(ys_b[-1], True)}</text>'
           f'<rect x="{PL+190}" y="7" width="11" height="11" rx="2" fill="{INFO_C}"/><text x="{PL+206}" y="17" class="axl">SPY on the same NAV {money(ys_s[-1], True)}</text>'
           f'<text x="{PL+440}" y="17" class="axl" fill="{POS_C if alpha >= 0 else NEG_C}">book minus SPY {money(alpha, True)}</text>')
    import plchart as PLC
    return PLC.plc({"x": xs, "s": [{"y": ys_b, "c": POS_C, "w": 2.4, "name": "book"}, {"y": ys_s, "c": INFO_C, "w": 1.8, "dash": "6 4", "name": "SPY"}]},
                   (f'<svg viewBox="0 0 {W} {H}" class="eq">{g}{zero}<path d="{line(ys_s)}" fill="none" stroke="{INFO_C}" stroke-width="1.8" stroke-dasharray="6 4"/>'
                    f'<path d="{line(ys_b)}" fill="none" stroke="{POS_C}" stroke-width="2.4"/>{lab}{leg}</svg>'), "book vs SPY")

def heatmap(riskm):
    daily = (riskm or {}).get("daily") or []
    if not daily: return ""
    cells = {}; mx = max(abs(x["p"]) for x in daily) or 1
    for x in daily: cells[x["d"]] = x["p"]
    d0 = datetime.strptime(daily[0]["d"], "%Y-%m-%d"); d0 -= timedelta(days=d0.weekday()); d1 = datetime.strptime(daily[-1]["d"], "%Y-%m-%d")
    weeks = []; d = d0
    while d <= d1:
        weeks.append([d + timedelta(days=k) for k in range(5)]); d += timedelta(days=7)
    def col(v):
        a = min(1, abs(v) / mx) ** .6
        return f"rgba(63,185,80,{.15 + .8*a:.2f})" if v >= 0 else f"rgba(248,81,73,{.15 + .8*a:.2f})"
    rows = ""
    for wk in weeks:
        rows += f'<div class="hmw"><span class="hml">{wk[0]:%b %d}</span>'
        for dd in wk:
            k = dd.strftime("%Y-%m-%d"); v = cells.get(k)
            rows += (f'<span class="hmc" style="background:{col(v)}" title="{dd:%a %b %d}: {money(v, True)}">{"+" if v >= 0 else "-"}{abs(v)/1000:.0f}k</span>' if v is not None
                     else '<span class="hmc hme"></span>')
        rows += "</div>"
    hdr = '<div class="hmw hmh"><span class="hml"></span>' + "".join(f'<span class="hmc hmd">{x}</span>' for x in ("Mon", "Tue", "Wed", "Thu", "Fri")) + "</div>"
    up = sum(1 for x in daily if x["p"] > 0)
    return (f'<div class="ksec"><h3>Daily P&amp;L calendar <span>{up} of {len(daily)} sessions up &middot; hover a day for its P&amp;L</span></h3>'
            f'<div class="panel hm">{hdr}{rows}</div></div>')

def feed_table(riskm, open_by_feed):
    C = ((riskm or {}).get("completed") or {}).get("by_feed") or []
    if not C: return ""
    feeds_ = {r["feed"] for r in C} | set(open_by_feed)
    bf = {r["feed"]: r for r in C}
    rows = sorted(feeds_, key=lambda f: -((bf.get(f) or {}).get("total", 0) + open_by_feed.get(f, 0)))
    tr = ""
    for f in rows:
        r = bf.get(f) or {}; op = open_by_feed.get(f)
        tot = r.get("total", 0) + (op or 0)
        tr += (f'<tr><td class="l">{feed_chip(f)}</td><td class="num">{r.get("n", 0)}</td><td class="num">{str(r.get("win", "&mdash;")) + "%" if r else "&mdash;"}</td>'
               f'<td class="num">{r.get("slug") if r.get("slug") is not None else ("&infin;" if r else "&mdash;")}</td>'
               f'<td class="num {"up" if r.get("exp", 0) >= 0 else "dn"}">{money(r.get("exp"), True) if r else "&mdash;"}</td>'
               f'<td class="num {"up" if r.get("total", 0) >= 0 else "dn"}"><b>{money(r.get("total"), True) if r else "&mdash;"}</b></td>'
               f'<td class="num {"up" if (op or 0) >= 0 else "dn"}">{money(op, True) if op is not None else "&mdash;"}</td>'
               f'<td class="num {"up" if tot >= 0 else "dn"}"><b>{money(tot, True)}</b></td></tr>')
    return ('<div class="tw"><table><thead><tr><th class="l">Research feed</th><th>Completed</th><th>Win</th><th>Slug</th><th>Expectancy</th>'
            f'<th>Banked</th><th>Open now</th><th>Total</th></tr></thead><tbody>{tr}</tbody></table></div>')

# ─────────────────────────── Completed (merged with the July archive) ───────────────────────────
def completed_html(ctx):
    closed = ctx["closed_live"]; spec = ctx["spec"]; ol = ctx["order_log"]; lib = ctx["lib"]; ptype = ctx["ptype"]; spark = ctx["spark"]
    last = {}
    for o in ol:
        if o.get("action") in ("sell", "trim", "cut", "cover") and o.get("id") and str(o.get("ts", "")) >= str(last.get(o["id"], {}).get("ts", "")):
            last[o["id"]] = o
    rows = []
    for p in closed:
        sp = spec.get(p["id"], {}); o = last.get(p["id"], {})
        ts = o.get("ts") or ((p.get("fills") or [{}])[0].get("dt", ""))
        why = str(o.get("detail") or "").strip()
        why = re.sub(r"^(AUTO |DESK |FUTURES )", "", why)[:150]
        rows.append({"ts": ts, "sym": p.get("sym", ""), "side": p.get("side", "Long"), "type": ptype(sp.get("structure", ""), sp.get("premium_kind", "debit"), sp.get("asset_class") == "future"),
                     "feed": feed_of(sp or p), "entry": p.get("entry", ""), "days": ctx["days"](p["id"]), "r": p.get("realized") or 0, "why": why, "id": p["id"]})
    for p in lib:
        fl = p.get("fills") or [{}]
        rows.append({"ts": max((f.get("dt") or "") for f in fl), "sym": p.get("sym", ""), "side": p.get("side", "Long"),
                     "type": {"equity": "Stock", "options": "Options", "futures": "Futures", "ratio": "Ratio pair"}.get(p.get("kind"), p.get("kind", "")),
                     "feed": "July book", "entry": p.get("entry", ""), "days": None, "r": p.get("realized") or 0,
                     "why": re.sub("<[^>]+>", "", ctx["fills_html"](fl))[:150], "id": None})
    rows.sort(key=lambda r: r["ts"], reverse=True)
    months = sorted({r["ts"][:7] for r in rows if r["ts"]}, reverse=True)
    mname = lambda m: datetime.strptime(m, "%Y-%m").strftime("%b %Y")
    tr = ""
    for r in rows:
        clk = f' onclick="tpOpen(&#39;{r["id"]}&#39;)" style="cursor:pointer"' if r["id"] else ""
        tr += (f'<tr data-m="{r["ts"][:7]}" data-feed="{esc(r["feed"])}" data-r="{r["r"]}" data-sym="{esc(r["sym"].upper())}"{clk}>'
               f'<td class="l dim" style="white-space:nowrap">{esc(r["ts"][5:16]) if r["ts"] else "&mdash;"}</td>'
               f'<td class="pos">{esc(r["sym"])}</td><td class="l">{feed_chip(r["feed"])}</td><td class="l">{side_html(r["side"])}</td>'
               f'<td class="l">{esc(r["type"])}</td><td class="num">{esc(r["entry"])}</td><td class="num">{str(r["days"]) + "d" if r["days"] else "&mdash;"}</td>'
               f'<td>{spark(r["id"]) if r["id"] else ""}</td><td class="num {"up" if r["r"] >= 0 else "dn"}"><b>{money(r["r"], True)}</b></td>'
               f'<td class="l why">{esc(r["why"])}</td></tr>')
    tot = lambda f: sum(r["r"] for r in rows if f(r))
    cards = "".join(f'<button data-m="{m}" class="{"on" if i == 0 else ""}">{mname(m)} <b class="{"up" if tot(lambda r, m=m: r["ts"][:7] == m) >= 0 else "dn"}">{money(tot(lambda r, m=m: r["ts"][:7] == m), True)}</b> '
                    f'<span class="dim">{sum(1 for r in rows if r["ts"][:7] == m)}</span></button>' for i, m in enumerate(months))
    cards = f'<button data-m="">All <b class="{"up" if tot(lambda r: True) >= 0 else "dn"}">{money(tot(lambda r: True), True)}</b> <span class="dim">{len(rows)}</span></button>' + cards
    feeds_ = sorted({r["feed"] for r in rows})
    js = r"""<script>(function(){var T=document.getElementById('ctab');if(!T)return;var tb=T.tBodies[0],M=(document.querySelector('.cmon button.on')||{dataset:{m:''}}).dataset.m;
function ap(){var q=(document.getElementById('cq').value||'').toUpperCase(),f=document.getElementById('cf').value,n=0,s=0;
 [].forEach.call(tb.rows,function(r){var ok=(!M||r.dataset.m===M)&&(!f||r.dataset.feed===f)&&(!q||r.dataset.sym.indexOf(q)>=0);r.style.display=ok?'':'none';if(ok){n++;s+=+r.dataset.r;}});
 document.getElementById('csum').innerHTML=n+' trades &middot; <b style="color:'+(s>=0?'#3fb950':'#f85149')+'">'+(s>=0?'+$':'-$')+Math.abs(Math.round(s)).toLocaleString()+'</b>';}
document.querySelectorAll('.cmon button').forEach(function(b){b.onclick=function(){document.querySelectorAll('.cmon button').forEach(function(x){x.classList.remove('on')});b.classList.add('on');M=b.dataset.m;ap();};});
['cq','cf'].forEach(function(id){var e=document.getElementById(id);e.oninput=ap;e.onchange=ap;});
if(location.hash.indexOf('#m=')===0){M=location.hash.slice(3);document.querySelectorAll('.cmon button').forEach(function(x){x.classList.toggle('on',x.dataset.m===M)});}
ap();})();</script>"""
    return (f'<div class="cmon">{cards}</div><div class="rctl"><input id="cq" placeholder="Search trade..." autocomplete="off">'
            f'<select id="cf"><option value="">Every feed</option>' + "".join(f'<option>{esc(f)}</option>' for f in feeds_) + '</select><span class="dim" id="csum"></span></div>'
            f'<div class="tw"><table id="ctab"><thead><tr><th class="l">Closed</th><th class="l">Trade</th><th class="l">Feed</th><th class="l">Side</th><th class="l">Type</th>'
            f'<th>Entry</th><th>Days</th><th>Daily P&amp;L</th><th>Realized</th><th class="l">Why it closed</th></tr></thead><tbody>{tr}</tbody></table></div>{js}')

# ─────────────────────────── Deployments: scheduled work ───────────────────────────
_TASK_LBL = [
    (r"AQI_BestTrades_Refresh_(\d{4})", "Re-price Best Trades on live chains + rebuild the plan"),
    (r"AQI_BestTrades_(\d{4})", "Best Trades tranche"),
    (r"AQI_SPHB_SPLV_(\d{4})", "SPHB/SPLV pair tranche"),
    (r"AQI_Close_?(\w*)_(\d{4})", "Desk close"),
    (r"AQI_SI01_(\w+)", "Silver reclaim check (enters SLV if it confirms)"),
    (r"AQI_MCD_YUM_(\d{4})", "Buy $65k MCD + $65k YUM (MA Stretch Lab 200d-low fade, desk call)"),
    (r"AQI_NKY01_Add_(\d{8})","NKY-01 staggered add: buy 1 Nikkei Dec10 72,000/80,000 call spread (10:10 JST)"),
]
# Recurring housekeeping, not orders (Brad 2026-10-01: "just want trades in that section"): the half-hour pass, the 15-min P&L pass
# and the 15:40 trade-type re-price never place a trade, so they stay off the Deployments queue.
# Brad 2026-10-05: "this section is ONLY to be used for pending orders, not updates". Marks / P&L / night-futures / catch-up /
# plan-refresh passes never place an order. Any task with more than one trigger row is a recurring pass (schtasks prints one
# row per trigger - AQI_NightFutures alone printed 27), so it is excluded too, and every task shows at most once.
_NOT_ORDERS = ("HourlyUpdate", "PnL15", "TradeTypes", "NightFutures", "Catchup", "Refresh", "Watch", "Mark", "Update")
def scheduled_orders():
    """today's one-shot AQI_* ORDER tasks still to fire (recurring passes, refreshes and catch-ups are excluded; one row per task)."""
    try:
        out = subprocess.run(["schtasks", "/query", "/fo", "CSV", "/nh"], capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return []
    now = datetime.now(); res = []
    rows = [[x.strip('"') for x in line.split('","')] for line in out.splitlines()]
    from collections import Counter
    ntrig = Counter(r[0] for r in rows if r)
    seen = set()
    for parts in rows:
        if len(parts) < 3 or "AQI_" not in parts[0] or any(k in parts[0] for k in _NOT_ORDERS): continue
        if ntrig[parts[0]] > 1 or parts[0] in seen: continue
        seen.add(parts[0])
        name = parts[0].lstrip("\\"); nxt = parts[1]
        try: t = datetime.strptime(nxt, "%m/%d/%Y %I:%M:%S %p")
        except Exception: continue
        if t.date() != now.date() or t < now: continue
        lbl = name
        for pat, l in _TASK_LBL:
            if re.match(pat, name): lbl = l; break
        res.append({"t": t, "name": name, "lbl": lbl})
    return sorted(res, key=lambda r: r["t"])

def working_html(ctx):
    rows = scheduled_orders(); now = datetime.now()
    try: plan = json.loads((BASE / "web" / "data" / "bt_deploy_plan.json").read_text(encoding="utf-8"))
    except Exception: plan = {}
    prog = ""
    # only a plan for THIS session (built today, or the evening of the previous business day) - an old plan's legs read as live orders
    import numpy as _np
    _prev = str(_np.busday_offset(_np.datetime64(now.strftime("%Y-%m-%d")), -1, roll="backward"))
    if plan.get("legs") and str(plan.get("built", ""))[:10] >= _prev:
        spec = ctx["spec"]; lr = ""
        for l in plan["legs"]:
            sp = spec.get(l["id"], {}); have = int((sp.get("contracts") if sp.get("contracts") is not None else sp.get("shares")) or 0)
            st = "exited" if sp.get("closed") else ("adds frozen (ladder fired)" if (sp.get("tp_fired") or sp.get("cl_fired")) else ("building" if have else "not started"))
            lr += (f'<tr><td class="pos">{esc(l.get("sym", l["id"]))}</td><td class="num">{have}</td>'
                   f'<td class="num">{("$%s risk" % format(l["target_risk"], ",")) if l.get("target_risk") else ("$%s" % format(l.get("target_usd", 0), ","))}</td><td class="l dim">{st}</td></tr>')
        prog = (f'<div class="dsec">Best Trades plan &middot; built {esc(plan.get("built", ""))} &middot; tranches at {", ".join(plan.get("times", []))}</div>'
                f'<div class="tw"><table><thead><tr><th class="l">Leg</th><th>Held now</th><th>Target</th><th class="l">Status</th></tr></thead><tbody>{lr}</tbody></table></div>')
    if rows:
        tr = "".join(f'<tr><td class="num"><b>{r["t"]:%H:%M}</b></td><td class="num dim">in {int((r["t"] - now).total_seconds() // 3600)}h {int((r["t"] - now).total_seconds() % 3600 // 60)}m</td>'
                     f'<td class="pos">{esc(r["lbl"])}</td><td class="l dim">{esc(r["name"])}</td><td><span class="badge pend">&#9679; QUEUED</span></td></tr>' for r in rows)
        q = (f'<div class="dsec">&#9203; Queued today &middot; {len(rows)}</div><div class="tw"><table><thead><tr><th>Fires</th><th>Countdown</th>'
             f'<th class="l">Order</th><th class="l">Task</th><th>Status</th></tr></thead><tbody>{tr}</tbody></table></div>')
    else:
        q = '<div class="dsec">&#9203; Queued today</div><div class="empty">Nothing else scheduled today.</div>'
    return q + prog
