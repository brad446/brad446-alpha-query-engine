"""
fut_replay.py - replay the FUTURES MARGIN LADDER over the tape BETWEEN passes (Brad 2026-09-23).

Why: exit_guard's passes run 08:00-16:00, but futures trade nearly 24 hours. The CLZ26/H27 short hit its +50 zone at 23:37 ET
and came back through the +40 ratchet stop at 07:26 - both overnight - and the 08:18 pass saw only a 6.28 mark, hours after
the fact. Marking off the last print silently drops every level crossed in between.

What: `series(p, since)` pulls 1-min TRADES bars (useRTH=False, so Globex/overnight is included) for the position's contract -
or the near-minus-far difference for a calendar spread - and `replay(...)` walks those bars in order, firing:
   take-profit zones at the RUNG'S OWN PRICE (a resting limit fills at its limit), and
   the ratchet stop at its level, or at the crossing bar's price when the tape gapped straight through it (the worse of the two).
Events come back in tape order, so a zone banked at 23:37 correctly arms the stop that then fires at 07:26.

Used by exit_guard.py section 1b; if IBKR is down or the contract will not qualify, the caller falls back to the mark.
"""
import sys
from pathlib import Path
import pandas as pd
D = Path(__file__).parent; sys.path.insert(0, str(D))

MAX_LOOKBACK_D = 4                       # never replay more tape than this, whatever the last-check stamp says

def _legs(p):
    """(root, yyyymm) for the position's contract, plus the far leg for a calendar. None when it is not a dated future."""
    import ib_fetch
    c1 = ib_fetch.parse_contract(p.get("contract") or "")
    if not c1: return None
    c2 = ib_fetch.parse_contract(p.get("contract2") or "") if p.get("contract2") else None
    return c1, c2

def series(p, since, ib=None):
    """1-min price series for the position since `since` (tz-naive ET). Calendar = near - far. None when unavailable."""
    import ib_fetch
    lg = _legs(p)
    if not lg: return None
    (r1, m1), c2 = lg
    exch = ib_fetch._SPEC_EXCH.get(r1, "NYMEX")
    days = max(1, min(MAX_LOOKBACK_D, (pd.Timestamp.now() - pd.Timestamp(since)).days + 1))
    own = ib is None
    try:
        if own: ib, _ = ib_fetch.connect(client_id=76)
        a = ib_fetch.hist_spec(ib, r1, exch, m1, duration=f"{days} D", bar="1 min", what="TRADES")
        if a is None or not len(a): return None
        s = a[["Open", "High", "Low", "Close"]].copy()
        if c2:
            b = ib_fetch.hist_spec(ib, c2[0], ib_fetch._SPEC_EXCH.get(c2[0], exch), c2[1], duration=f"{days} D", bar="1 min", what="TRADES")
            if b is None or not len(b): return None
            fa, fb, r2 = float(p.get("fx_a") or 1), float(p.get("fx_b") or 1), float(p.get("ratio2") or 1)
            d = (fa * a["Close"] - r2 * fb * b["Close"]).dropna()       # near minus (ratio x) far, in one currency; leg highs and lows
            # leg highs/lows do not combine into a spread range, so the spread is walked on closes; "Open" is the PREVIOUS close,
            # which is where the minute started - so a level crossed during the minute fills AT the level, and only a true gap
            # (the spread already beyond it when the minute began) fills worse.
            s = pd.DataFrame({"Open": d.shift(1).fillna(d), "High": d, "Low": d, "Close": d})
    except Exception:
        return None
    finally:
        if own and ib is not None:
            try: ib.disconnect()
            except Exception: pass
    s = s[s.index > pd.Timestamp(since)]
    return s.dropna() if len(s) else None

def replay(s, *, entry, short, mult, margin, base_qty, qty, tp_done, sl_done, TP, SL, ratchet_of):
    """Walk the tape and return the ladder events it should have fired, in order.

    Each event: dict(ts, kind='take'|'stop'|'ratchet', zone, reading, px, qty, cum, why). `qty` already accounts for what is
    still held; an event that would sell nothing is dropped. Fills: take-profits AT the rung price; the ratchet stop at its
    level, or the crossing bar's price when that is worse (a gap through the stop does not fill at the stop).
    """
    sgn = -1 if short else 1                                            # a short's reading rises as the price FALLS
    px_at = lambda r: entry + sgn * r / 100 * margin / mult
    read = lambda px: (entry - px if short else px - entry) * mult / margin * 100
    tp_done, sl_done = set(tp_done), set(sl_done)
    out, left, sold = [], int(qty), int(base_qty) - int(qty)
    for ts, bar in s.iterrows():
        if left <= 0: break
        px, op = float(bar["Close"]), float(bar["Open"])
        fav = float(bar["Low"] if short else bar["High"])               # best print of the bar in our favour
        adv = float(bar["High"] if short else bar["Low"])               # worst print of the bar
        M, M_fav, M_adv = read(px), read(fav), read(adv)
        for i, (lv, cum) in enumerate(TP):                              # take-profit zones
            if i in tp_done or M_fav < lv: continue           # the bar TRADED through the limit
            tp_done.add(i)
            want = min(base_qty, int(base_qty * cum / 100 + .5)); n = min(left, want - sold)
            # a zone is BANKED when the tape reaches it, even if its tranche rounds to 0 contracts (a 1-lot at +20 = 25% of 1):
            # the ratchet must still arm (2026-09-23 BTC: +20 hit at 22:24, nothing recorded, no stop, slid from 87,350 to 83,870)
            out.append(dict(ts=str(ts), kind="take", zone=i + 1, reading=lv, px=round(px_at(lv), 4), qty=max(n, 0), cum=cum,
                            why=f"+{lv} zone (price {px_at(lv):.4f}) reached on the tape at {ts:%H:%M} - " + (f"to {cum}% of {base_qty} out" if n > 0 else f"zone banked, nothing to sell ({cum}% of {base_qty} rounds to {want}); the ratchet arms")))
            if n > 0: sold += n; left -= n
        for i, (lv, cum) in enumerate(SL):                              # hard stop rungs
            if i in sl_done or M_adv > lv: continue           # the bar traded through the stop
            sl_done.add(i)
            want = min(base_qty, int(base_qty * cum / 100 + .5)); n = min(left, want - sold)
            if n > 0:
                fp = float(op) if ((op > px_at(lv)) if short else (op < px_at(lv))) else px_at(lv)   # opened beyond it = a gap: fill the open
                out.append(dict(ts=str(ts), kind="stop", zone=i + 1, reading=lv, px=round(fp, 4), qty=n, cum=cum,
                                why=f"{lv} stop rung (price {px_at(lv):.4f}) hit at {ts:%H:%M} - to {cum}% of {base_qty} out"))
                sold += n; left -= n
        if left > 0 and tp_done and not sl_done:                        # ratchet stop on the balance
            j = max(tp_done); stop_R = ratchet_of(j)
            if M_adv <= stop_R:
                lvl = px_at(stop_R)
                gapped = (op > lvl) if short else (op < lvl)            # the bar OPENED beyond the level = a gap through it
                fp = float(op) if gapped else lvl
                out.append(dict(ts=str(ts), kind="ratchet", zone=j + 1, reading=stop_R, px=round(fp, 4), qty=left, cum=100,
                                why=(f"zone {j+1} (+{TP[j][0]}) banked, ratchet stop +{stop_R:g} (price {lvl:.4f}) hit at {ts:%H:%M}"
                                     + (f" - gapped through, filled {fp:.4f}" if gapped else ""))))
                left = 0
    return out
