"""book_numbers.py - THE one answer to "how are we doing?" (Brad 2026-11-07: reconcile the headline numbers, make update times loud).

Before: Desk Today -$6,642 vs Live Today -$2,114; P&L headline +$8,297 vs the chart under it +$2,673 vs Realized -$1,502 vs Banked -$6,998, and only a small
grey 'as of' to say how old any of it was. Every tab now shows the same strip, computed here and nowhere else:

    Since go-live = IBKR net liquidation - starting capital (the Activity Statement's Starting Value; first sync's NLV if no statement is on file)
                  = Open (marks vs the price paid; IBKR's unrealized is on its wash-sale tax basis) + Realized (the fill ledger, net of commissions) + Interest & other (the statement) + UNRECONCILED

UNRECONCILED is whatever the ledger cannot explain - it is shown, never absorbed (a large one means fills are missing: live_desk's fills_gap rows).
Today = NLV now - NLV at the prior session's close (last sync at or before 16:15 ET on the previous weekday), labelled with the sync it is measured from.
IBKR's own daily figure resets overnight, so it differs; the Live tab shows it under its own name for comparing with TWS.
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

D = Path(__file__).parent
LIVE = D / "live"
UNREC_FLAG = 250.0                                                      # dollars: below this the ledger and the account agree closely enough to stay quiet


def _jl(p, default):
    try: return json.load(open(p, encoding="utf-8"))
    except Exception: return default


def _prior_close(now):
    d = now.date() - timedelta(days=1)
    while d.weekday() >= 5: d -= timedelta(days=1)
    return datetime(d.year, d.month, d.day, 16, 15)


def compute():
    import ibkr_statement
    A = _jl(LIVE / "account.json", {}); pts = [p for p in _jl(LIVE / "nav.json", {}).get("points", []) if p.get("nlv")]
    rows = _jl(LIVE / "desk" / "option_positions.json", [])
    rows = rows if isinstance(rows, list) else rows.get("positions", [])
    nlv = A.get("nlv") or (pts[-1]["nlv"] if pts else None)
    st = ibkr_statement.anchor()
    capital = st["capital"] if st else (pts[0]["nlv"] if pts else nlv)
    carry = st["carry"] if st else 0.0
    # measured from when the numbers are FROM, not from the clock: a Saturday view of Friday's last sync still reads Friday's move
    now = datetime.strptime(pts[-1]["ts"][:19], "%Y-%m-%d %H:%M:%S") if pts else datetime.now(); cut = _prior_close(now).strftime("%Y-%m-%d %H:%M:%S")
    ref = next((p for p in reversed(pts) if p["ts"] <= cut), None)
    today = (nlv - ref["nlv"]) if nlv is not None and ref else None
    # OPEN = mark vs the price actually paid (live_desk fills_unrealized), the same cost method as Realized, so the two add up. 2026-11-30: IBKR's
    # unrealized is measured from its TAX basis, which carries wash-sale-deferred losses (GDX: the Nov 10 -4,274 sat in the Nov 25 rebuy's cost) - the
    # strip counted those losses twice (Realized + Open). A row whose fills don't net to IBKR (fills_gap) falls back to IBKR's own figure.
    M = _jl(LIVE / "desk" / "option_marks.json", {})
    open_rows = [r for r in rows if not r.get("closed")]
    unreal_ibkr = (A.get("pnl") or {}).get("unrealized")
    if unreal_ibkr is None: unreal_ibkr = sum((M.get(r["id"], {}).get("ibkr_unrealized") or 0) for r in open_rows)
    if open_rows and any(M.get(r["id"], {}).get("fills_unrealized") is not None for r in open_rows):
        unreal = sum((M.get(r["id"], {}).get("fills_unrealized") if M.get(r["id"], {}).get("fills_unrealized") is not None
                      else (M.get(r["id"], {}).get("ibkr_unrealized") or 0)) for r in open_rows)
    else:
        unreal = unreal_ibkr
    realized = sum(r.get("realized") or 0 for r in rows)
    since = (nlv - capital) if nlv is not None and capital is not None else None
    unrec = (since - unreal - realized - carry) if since is not None else None
    gaps = [r.get("ticker") or r.get("sym") for r in rows if r.get("fills_gap")]
    later = _jl(LIVE / "desk" / "after_sync_fills.json", {}).get("fills", [])   # on IBKR's trade report but past the last sync: go in by themselves when TWS next syncs
    synced = now if pts else None                                       # the last sync that actually read a net liquidation
    return {"nlv": nlv, "capital": capital, "since": since, "today": today, "today_ref": ref["ts"][:16] if ref else None, "open": unreal, "open_ibkr": unreal_ibkr, "realized": realized,
            "closed_realized": sum(r.get("realized") or 0 for r in rows if r.get("closed")), "carry": carry, "carry_thru": st["thru"] if st else None,
            "unreconciled": unrec, "gaps": gaps, "later": later, "synced": synced.strftime("%Y-%m-%d %H:%M:%S") if synced else None,
            "synced_ts": int(synced.timestamp()) if synced else None, "connected": A.get("connected"), "ibkr_daily": (A.get("pnl") or {}).get("daily")}


def _m(v, plus=True):
    if v is None: return "&mdash;"
    return f"{'+' if plus and v >= 0 else '-' if v < 0 else ''}${abs(v):,.0f}"


def _c(v): return "" if v is None or abs(v) < 0.5 else ("bnup" if v > 0 else "bndn")


CSS = """<style>
.bn{display:flex;flex-wrap:wrap;gap:0;margin:0;padding:8px 22px;background:var(--panel);border-bottom:1px solid var(--line);font-variant-numeric:tabular-nums}
.bn .c{padding:2px 22px 2px 0;margin-right:22px;border-right:1px solid var(--line);min-width:0}
.bn .c:last-child{border-right:0;margin-right:0;margin-left:auto;padding-right:0;text-align:right}
.bn .l{display:block;font-size:11px;font-weight:600;color:var(--muted);white-space:nowrap}
.bn .v{display:block;font-size:17px;font-weight:700;color:var(--text);white-space:nowrap;line-height:1.25}
.bn .c.big .v{font-size:21px}
.bn .s{display:block;font-size:11px;color:var(--faint);white-space:nowrap}
.bn .bnup{color:var(--pos)} .bn .bndn{color:var(--neg)} .bn .warn .v{color:var(--warn)}
.bnf{display:inline-block;font-size:12px;font-weight:700;padding:3px 10px;border-radius:999px;border:1px solid var(--line2);color:var(--muted)}
.bnf.ok{color:var(--muted)} .bnf.amber{color:#0b0f15;background:var(--warn);border-color:var(--warn)} .bnf.red{color:#fff;background:var(--neg);border-color:var(--neg)}
.bnn{padding:6px 22px;font-size:12px;color:var(--warn);background:var(--panel2);border-bottom:1px solid var(--line)}
@media (max-width:900px){.bn{padding:8px 12px;gap:6px 0}.bn .c{margin-right:12px;padding-right:12px}.bn .c:last-child{margin-left:0;text-align:left;flex-basis:100%}.bnn{padding:6px 12px}}
</style>"""

# Judged in the VIEWER's browser, so a page that stopped updating says so by itself: in session (weekdays 07:30-16:10 ET) amber after 15 min, red after 30;
# outside it, red if the last update came before the last session's 16:00 close (market holidays are not known here).
JS = """<script>(function(){var e=document.getElementById('bnf');if(!e)return;var ts=+e.dataset.ts*1000;
function et(ms){return new Date(new Date(ms).toLocaleString('en-US',{timeZone:'America/New_York'}))}
function lab(d){return d.toLocaleString('en-US',{weekday:'short',hour:'numeric',minute:'2-digit'})}
function draw(){var now=Date.now(),n=et(now),t=et(ts),age=Math.round((n-t)/60000),wd=n.getDay()>=1&&n.getDay()<=5,m=n.getHours()*60+n.getMinutes(),c='ok',x;
if(!ts){c='red';x='Never synced'}
else if(wd&&m>=450&&m<=970){if(age>30){c='red';x='NOT UPDATING - last '+lab(t)+' ('+age+' min ago)'}else if(age>15){c='amber';x='Late - updated '+age+' min ago'}else x='Updated '+(age<1?'just now':age+' min ago')}
else{var d=new Date(n);d.setHours(16,0,0,0);if(!wd||m<970)do{d.setDate(d.getDate()-1)}while(d.getDay()==0||d.getDay()==6);
if(t<d){c='red';x='MISSED THE CLOSE - last '+lab(t)}else x='Market closed - updated '+lab(t)}
e.className='bnf '+c;e.textContent=x}draw();setInterval(draw,30000)})();</script>"""


def strip_html(n=None):
    n = n or compute()
    u = n["unreconciled"]; flag = u is not None and abs(u) >= UNREC_FLAG
    tr = n["today_ref"]
    try: trl = datetime.strptime(tr, "%Y-%m-%d %H:%M").strftime("%a %-I:%M %p") if tr else ""
    except ValueError: trl = datetime.strptime(tr, "%Y-%m-%d %H:%M").strftime("%a %#I:%M %p")
    cell = lambda l, v, s="", cls="", vc="": f'<div class="c {cls}"><span class="l">{l}</span><span class="v {vc}">{v}</span><span class="s">{s}</span></div>'
    h = '<div class="bn">' + cell("Net liquidation", _m(n["nlv"], False), "IBKR", "big")
    h += cell("Since go-live", _m(n["since"]), f"from {_m(n['capital'], False)}", "big", _c(n["since"]))
    h += cell("Today", _m(n["today"]), f"since {trl}" if trl else "no prior close", "", _c(n["today"]))
    h += cell("Open", _m(n["open"]), "vs price paid" + (f" (IBKR {_m(n['open_ibkr'])})" if n.get("open_ibkr") is not None and abs(n["open_ibkr"] - n["open"]) >= 50 else ""), "", _c(n["open"]))   # IBKR's figure is on its wash-sale tax basis
    h += cell("Realized", _m(n["realized"]), "ledger, net of commissions", "", _c(n["realized"]))
    h += cell("Interest &amp; other", _m(n["carry"]), f"statement to {n['carry_thru']}" if n["carry_thru"] else "no statement", "", _c(n["carry"]))
    h += cell("Unreconciled", _m(u), f"{len(n['gaps'])} trades missing fills" if n["gaps"] else "ledger vs account", "warn" if flag else "")
    h += f'<div class="c"><span class="l">{"IBKR connected" if n["connected"] else "IBKR not connected"}</span><span id="bnf" class="bnf ok" data-ts="{n["synced_ts"] or 0}">{n["synced"] or "never"}</span></div></div>'
    if flag:
        names = ", ".join(sorted(set(str(g) for g in n["gaps"]))[:8])
        h += (f'<div class="bnn">{_m(abs(u), False)} of the account\'s change is not explained by the ledger'
              + (f': fills are missing on {names}. Add a new IBKR Activity Statement to live/import to close it.' if n["gaps"] else '. Check fees and FX on the IBKR statement.') + '</div>')
    if n.get("later"):
        names = ", ".join(sorted({x["desc"] for x in n["later"]}))
        h += (f'<div class="bnn">{len(n["later"])} fills on the IBKR trade report came after the last sync ({names}). Positions and P&amp;L above are as of that sync; '
              'these go in by themselves the next time TWS connects.</div>')
    return h


if __name__ == "__main__":
    n = compute()
    for k, v in n.items(): print(f"{k:16s} {v}")
    print(f"check: open {n['open']:,.2f} + realized {n['realized']:,.2f} + carry {n['carry']:,.2f} + unreconciled {n['unreconciled']:,.2f} = {n['open'] + n['realized'] + n['carry'] + n['unreconciled']:,.2f} vs since {n['since']:,.2f}")
