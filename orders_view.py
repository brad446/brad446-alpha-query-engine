"""orders_view.py -> the terminal's two ORDER tabs (Brad 2026-10-28: "remove Radar completely ... instead of deployment have Completed Orders for
the Day and Pending Orders for the Day as 2 separate tabs"). Built inside aqi_trading.py. Reads live/ only - what the BROKER says:
  web_trading/orders_done.html     Completed Orders - today's fills rolled up ONE ROW PER ORDER (IBKR permId; combo legs and partial fills
                                   under one order), USD notional / commission / realized from the live blotter (live/desk/order_log.json, which
                                   already scales cents-quoted futures and converts HKD), plus the day's totals.
  web_trading/orders_pending.html  Pending Orders - every WORKING order (live_sync.sync_orders -> live/orders.json, IBKR reqAllOpenOrders, incl.
                                   the orders typed into TWS), distance from IBKR's mark, which ones protect a held position, every held position
                                   with NO working exit order (+ its research stop / target when tagged), orders that stopped working today, and
                                   the Query Machine briefs (staged ideas - not orders).
Nothing here can place, change or cancel an order: the connection is read-only and these pages are static snapshots of the last sync.
"""
import html, json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
BASE = Path(__file__).resolve().parent; LIVE = BASE / "live"

def _j(n, d):
    try: return json.loads((LIVE / n).read_text(encoding="utf-8"))
    except Exception: return d
def _e(s): return html.escape(str(s if s is not None else ""))
def _m(v, d=0, plus=False):
    if v is None: return "&mdash;"
    return ("+" if plus and v > 0 else "-" if v < 0 else "") + "$" + f"{abs(v):,.{d}f}"
def _c(v): return "" if v is None else ("up" if v >= 0 else "dn")
def _px(v):
    if v is None: return "&mdash;"
    return f"{v:,.4f}".rstrip("0").rstrip(".") if abs(v) < 10 else f"{v:,.2f}"

def _desc(r):
    st = r.get("sec_type")
    if st in ("OPT", "FOP"):
        e = str(r.get("expiry") or ""); e = f"{e[4:6]}/{e[6:8]}" if len(e) == 8 else e
        return f'{_e(r.get("symbol"))} {e} {_px(r.get("strike"))}{_e(r.get("right") or "")}'
    if st == "BAG": return f'{_e(r.get("symbol"))} combo ({len(r.get("legs") or [])} legs)'
    return _e(r.get("local_symbol") or r.get("symbol"))

def _stamp(A, O=None):
    conn = A.get("connected")
    chip = (f'<span class="chip"><i style="background:#3fb950"></i>IBKR synced <b>{_e(A.get("checked") or "")}</b></span>' if conn else
            f'<span class="chip"><i style="background:#f85149"></i>Not synced <b>{_e(A.get("note") or "TWS not reachable")}</b></span>')
    if O is not None and not O.get("ok", True):
        chip += f' <span class="chip"><i style="background:#f0b429"></i>Open orders not read <b>{_e(O.get("note") or "")}</b></span>'
    return f'<div class="chips" style="margin:6px 0 12px">{chip}</div>'

def _tile(lab, val, sub="", cls=""):
    return (f'<div><div style="font-size:11px;color:var(--mut);text-transform:uppercase;letter-spacing:.06em">{lab}</div>'
            f'<div class="{cls}" style="font-size:22px;font-weight:800">{val}</div><div style="font-size:11.5px;color:var(--mut)">{sub}</div></div>')

# ───────────────────────────── Completed Orders ─────────────────────────────
def done_body():
    A = _j("account.json", {}); F = _j("fills.json", {"fills": []}); L = _j("desk/order_log.json", [])
    today = datetime.now().strftime("%Y-%m-%d")
    perm = {g["exec_id"]: g for g in F.get("fills", [])}
    rows = [o for o in L if str(o.get("ts") or "").startswith(today) and o.get("status", "filled") == "filled"]
    orders = defaultdict(list)
    for o in rows:
        g = perm.get(o.get("exec_id")) or {}
        orders[g.get("perm_id") or o.get("exec_id")].append((o, g))
    out = []
    for k, legs in orders.items():
        legs.sort(key=lambda x: x[0].get("ts") or "")
        o0, g0 = legs[0]
        by_leg = defaultdict(list)
        for o, g in legs: by_leg[(g.get("local_symbol") or o.get("sym"), g.get("side"))].append((o, g))
        parts = []
        for (ls, side), xs in by_leg.items():
            q = sum(o.get("qty") or 0 for o, _ in xs); px = sum((o.get("qty") or 0) * (o.get("px") or 0) for o, _ in xs) / q if q else None
            parts.append({"desc": _desc(xs[0][1]) if xs[0][1] else _e(ls), "side": "BUY" if side == "BOT" else "SELL" if side == "SLD" else _e(xs[0][0].get("action")),
                          "qty": q, "px": px, "n": len(xs)})
        out.append({"t0": o0.get("ts", "")[11:16], "t1": legs[-1][0].get("ts", "")[11:16], "parts": parts, "action": o0.get("action"), "id": o0.get("id"),
                    "usd": sum(o.get("usd") or 0 for o, _ in legs), "comm": sum(o.get("commission") or 0 for o, _ in legs),
                    "rlz": sum(o.get("realized") or 0 for o, _ in legs), "venue": ", ".join(sorted({(g.get("exchange") or "") for _, g in legs if g})) or "",
                    "fills": len(legs), "opening": all((o.get("action") in ("buy", "add", "open", "short", "sell_short")) for o, _ in legs)})
    out.sort(key=lambda r: r["t1"], reverse=True)
    n = len(out); notional = sum(r["usd"] for r in out); comm = sum(r["comm"] for r in out); rlz = sum(r["rlz"] for r in out)
    nclose = sum(1 for r in out if abs(r["rlz"]) > 0.005)
    tr = []
    for r in out:
        leg = "<br>".join(f'<b>{p["side"]}</b> {p["qty"]:,.0f} {p["desc"]} @ {_px(p["px"])}' + (f' <span style="color:var(--mut)">({p["n"]} fills)</span>' if p["n"] > 1 else "") for p in r["parts"])
        tr.append(f'<tr><td style="text-align:left;white-space:nowrap">{_e(r["t1"])}' + (f'<br><span style="color:var(--mut);font-size:11px">from {_e(r["t0"])}</span>' if r["t0"] != r["t1"] else "") +
                  f'</td><td style="text-align:left">{leg}</td><td>{_e(r["action"] or "")}</td><td>{_m(r["usd"])}</td><td>{_m(r["comm"], 2)}</td>'
                  f'<td class="{_c(r["rlz"]) if abs(r["rlz"]) > 0.005 else ""}">{_m(r["rlz"], 0, True) if abs(r["rlz"]) > 0.005 else "&mdash;"}</td><td>{_e(r["venue"])}</td></tr>')
    tbl = (f'<div style="overflow-x:auto"><table><thead><tr><th style="text-align:left">Last fill (ET)</th><th style="text-align:left">Order</th><th>Action</th>'
           f'<th>Notional</th><th>Commission</th><th>Realized</th><th>Venue</th></tr></thead><tbody>{"".join(tr)}</tbody></table></div>' if tr else
           '<div class="empty">No orders filled today yet.</div>')
    hero = (f'<div class="hero" style="display:flex;flex-wrap:wrap;gap:26px;padding:14px 16px;background:var(--panel);border:1px solid var(--line);border-radius:12px;margin-bottom:14px">'
            + _tile("Orders filled", f"{n}", f"{sum(r['fills'] for r in out)} executions") + _tile("Notional traded", _m(notional), "USD, both sides")
            + _tile("Commissions", _m(comm, 2)) + _tile("Realized today", _m(rlz, 0, True), f"{nclose} closing orders", _c(rlz)) + "</div>")
    return (f'<div class="sec"><h2>Completed Orders &middot; {datetime.now():%a %b %d}</h2><div class="d">Every order that filled today on the IBKR account, '
            f'<b>one row per order</b> (partial fills and combo legs roll up under it), newest first. Notional, commission and realized are in USD from the live '
            f'blotter. Read from the broker every pass (read-only); TWS is the source of truth between syncs.</div></div>{_stamp(A)}{hero}{tbl}')

# ───────────────────────────── Pending Orders ─────────────────────────────
def pending_body(qm_block=""):
    A = _j("account.json", {}); O = _j("orders.json", {"orders": {}}); P = _j("positions.json", {"positions": []}); T = _j("tags.json", {})
    pos = P.get("positions", []); mark = {p.get("con_id"): p for p in pos}
    orders = list((O.get("orders") or {}).values())
    work = sorted([r for r in orders if r.get("state") == "working"], key=lambda r: (r.get("symbol") or "", r.get("first_seen") or ""))
    ended = sorted([r for r in orders if r.get("state") in ("gone", "filled")], key=lambda r: r.get("gone_at") or "", reverse=True)
    today = datetime.now().strftime("%Y-%m-%d")

    def role(r):
        p = mark.get(r.get("con_id")); q = (p or {}).get("qty") or (p or {}).get("position") or 0
        if not p or not q: return "opens", None
        reduces = (q > 0 and r.get("action") == "SELL") or (q < 0 and r.get("action") == "BUY")
        if not reduces: return "adds", p
        return ("stop" if str(r.get("type") or "").upper().startswith(("STP", "TRAIL")) else "target"), p
    tr, guarded = [], defaultdict(set)
    for r in work:
        rl, p = role(r)
        if rl in ("stop", "target"): guarded[r.get("con_id")].add(rl)
        mk = (p or {}).get("mark") or (p or {}).get("market_price")
        trig = r.get("lmt") if str(r.get("type") or "").upper() in ("LMT", "LOC", "LOO") else (r.get("aux") or r.get("lmt"))
        dist = (f'{(trig / mk - 1) * 100:+.1f}%' if trig and mk else "&mdash;")
        pxs = " / ".join(x for x in ([f'lmt {_px(r["lmt"])}' if r.get("lmt") else ""] + [f'stop {_px(r["aux"])}' if r.get("aux") else ""] +
                                     [f'trail {r["trail_pct"]:g}%' if r.get("trail_pct") else ""]) if x) or "&mdash;"
        when = (r.get("first_seen") or "")[:16]; old = when[:10] != today
        chip = {"stop": '<b style="color:#3fb950">protective stop</b>', "target": '<b style="color:#39c5cf">exit target</b>',
                "adds": '<span style="color:#f0b429">adds to position</span>', "opens": '<span style="color:var(--mut)">new position</span>'}[rl]
        tr.append(f'<tr><td style="text-align:left">{_desc(r)}</td><td><b>{_e(r.get("action"))}</b> {r.get("remaining") or r.get("qty") or 0:,.0f}'
                  + (f'<br><span style="color:var(--mut);font-size:11px">{r["filled"]:,.0f} filled</span>' if r.get("filled") else "")
                  + f'</td><td>{_e(r.get("type"))}</td><td>{pxs}</td><td>{_px(mk)}</td><td>{dist}</td><td>{_e(r.get("tif"))}'
                  + (f' {_e(r.get("gtd"))}' if r.get("gtd") else "") + (" +ext" if r.get("outside_rth") else "")
                  + f'</td><td>{chip}</td><td style="white-space:nowrap">{_e(when[11:])}' + (f'<br><span style="color:#f0b429;font-size:11px">since {_e(when[:10])}</span>' if old else "")
                  + f'</td><td>{_e(r.get("status"))}</td></tr>')
    tbl = (f'<div style="overflow-x:auto"><table><thead><tr><th style="text-align:left">Contract</th><th>Side / open qty</th><th>Type</th><th>Prices</th><th>Mark</th>'
           f'<th>To trigger</th><th>TIF</th><th>Role</th><th>First seen</th><th>Status</th></tr></thead><tbody>{"".join(tr)}</tbody></table></div>' if tr else
           '<div class="empty">No working orders on the account at the last sync.</div>')
    # held positions with no working exit order - the demo's lesson: every missed exit was an unguarded position
    ung = []
    for p in pos:
        g = guarded.get(p.get("con_id"), set())
        if "stop" in g: continue
        t = T.get(p.get("symbol")) or T.get(str(p.get("con_id"))) or {}
        lv = t.get("exit_levels") or {}
        lvt = " / ".join(x for x in ([f'stop {_px(lv["stop"])}' if lv.get("stop") is not None else ""] +
                                     [f'target {", ".join(_px(v) for v in lv.get("targets") or [])}' if lv.get("targets") else ""]) if x)
        ung.append(f'<tr><td style="text-align:left">{_desc(p)}</td><td>{(p.get("qty") or p.get("position") or 0):,.0f}</td><td>{_px(p.get("mark") or p.get("market_price"))}</td>'
                   f'<td class="{_c(p.get("unrealized_pnl"))}">{_m(p.get("unrealized_pnl"), 0, True)}</td><td>{"exit target only" if g else "<b style=\"color:#f85149\">nothing working</b>"}</td>'
                   f'<td style="text-align:left">{lvt or "<span style=\"color:var(--mut)\">no research levels tagged</span>"}</td><td style="text-align:left">{_e(t["feed"]) if t.get("feed") else "<span style=\"color:var(--mut)\">untagged</span>"}</td></tr>')
    ung_html = (f'<div class="sec" style="margin-top:18px"><h2 style="color:#f85149">No working stop &middot; {len(ung)} of {len(pos)} positions</h2><div class="d">'
                f'Held positions with no protective stop working at IBKR (an exit target alone does not protect the downside). The research stop / target is shown '
                f'where the trade is tagged. Flag only &mdash; nothing is placed from here.</div></div><div style="overflow-x:auto"><table><thead><tr>'
                f'<th style="text-align:left">Position</th><th>Qty</th><th>Mark</th><th>Unrealized</th><th>Working exits</th><th style="text-align:left">Research levels</th>'
                f'<th style="text-align:left">Feed</th></tr></thead><tbody>{"".join(ung)}</tbody></table></div>') if ung else ""
    er = [f'<tr><td style="text-align:left">{_desc(r)}</td><td><b>{_e(r.get("action"))}</b> {r.get("qty") or 0:,.0f}</td><td>{_e(r.get("type"))}</td>'
          f'<td>{_px(r.get("lmt") or r.get("aux"))}</td><td>{"filled" if r["state"] == "filled" else "<span style=\"color:#f0b429\">no longer working</span>"}</td>'
          f'<td>{_e((r.get("gone_at") or "")[11:16])}</td></tr>' for r in ended]
    er_html = (f'<div class="sec" style="margin-top:18px"><h2>Stopped working today &middot; {len(er)}</h2><div class="d">Orders that were working at an earlier sync and '
               f'are gone now. <b>filled</b> = its fills are on the ledger (see Completed Orders); <b>no longer working</b> = cancelled, expired or rejected '
               f'(IBKR does not tell this read-only connection which). The time is the sync that first saw it gone.</div></div><div style="overflow-x:auto"><table><thead><tr>'
               f'<th style="text-align:left">Contract</th><th>Side / qty</th><th>Type</th><th>Price</th><th>Outcome</th><th>Seen gone</th></tr></thead><tbody>{"".join(er)}</tbody></table></div>') if er else ""
    qm = (f'<div class="sec" style="margin-top:22px;border-top:1px dashed var(--line);padding-top:12px"><h2 style="color:var(--mut)">Briefs, not orders</h2>'
          f'<div class="d">Query Machine briefs sent to the desk from the research site. Staged ideas only &mdash; nothing here is an order until it is placed in TWS.</div></div>'
          + qm_block) if qm_block else ""
    return (f'<div class="sec"><h2>Pending Orders &middot; {len(work)} working</h2><div class="d">Every order working at IBKR at the last sync &mdash; including '
            f'good-till-cancelled orders placed on earlier days and orders typed straight into TWS. <b>To trigger</b> = the order price vs IBKR\'s mark for held '
            f'contracts. This page is a snapshot (synced every 15&ndash;30 minutes in market hours); <b>TWS is the source of truth</b>. Read-only: nothing here can '
            f'place, change or cancel an order.</div></div>{_stamp(A, O)}{tbl}{ung_html}{er_html}{qm}')
