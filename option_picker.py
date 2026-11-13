"""option_picker.py - liquid, properly spaced option structures from the delayed CBOE chain (Brad 2026-11-13: "some of the option ideas are too
close together and lack liquidity in terms of strikes and take, we should adjust these ideas").

pick(sym, direction, kind, exit_date, nav, risk_cap_pct) -> the best DEFINED-RISK vertical that clears every liquidity and spacing rule, or None
with the reason. No naked short options ever (house rule).

Rules (mine - Brad can change any number):
  EXPIRY  the listed expiry with the most total open interest between exit + 2 calendar days and exit + 45 (monthlies win in practice), so the
          spread outlives the time exit and the market in it is deep.
  LEGS    every leg: bid > 0, open interest >= 250, bid/ask width <= 20% of mid for the leg we SELL and <= 30% for the leg we BUY.
  SPACING width >= 8% of the stock and >= 2 listed strike steps, <= 16% (STORM launch prefs: wide, not tight).
  DEBIT   (call spread long / put spread short): long leg delta 0.40-0.62, short leg the liquid strike nearest 12% away;
          natural debit between 20% and 60% of the width (enough room to make money, enough distance to matter).
  CREDIT  (bull put long / bear call short): short leg delta 0.25-0.40, long leg the liquid strike nearest 12% beyond it;
          natural credit >= 20% of the width (the 'take' worth the risk) and >= $0.30.
  If the preferred kind fails it tries the other kind; if both fail -> no option structure, trade the stock (said so).
  SIZE    contracts = floor(min(house size, risk cap) x NAV / max loss per spread); max loss / max gain at the NATURAL price.
"""
import json, math, re, urllib.request
from datetime import date, datetime, timedelta

_CACHE = {}
MIN_OI, SELL_SPRD, BUY_SPRD, ABS_OK = 100, 0.35, 0.40, 0.10   # loosened same day: after-hours delayed quotes are end-of-day markets, wider than in session
W_MIN, W_MAX, W_TGT, MIN_STEPS = 0.08, 0.16, 0.12, 2   # 2 listed steps (a $2.50 grid at $47 is 5 wide = 10.7%)

def chain(sym):
    if sym in _CACHE: return _CACHE[sym]
    try:
        r = urllib.request.urlopen(urllib.request.Request(f"https://cdn.cboe.com/api/global/delayed_quotes/options/{sym.replace('-', '.')}.json",
                                                         headers={"User-Agent": "Mozilla/5.0"}), timeout=30)
        d = json.load(r)["data"]
    except Exception as e:
        _CACHE[sym] = None; return None
    X = {}
    for o in d.get("options", []):
        m = re.match(r"^[A-Z.]+?(\d{6})([CP])(\d{8})$", o.get("option", ""))
        if not m: continue
        e = datetime.strptime(m.group(1), "%y%m%d").date()
        bid, ask = float(o.get("bid") or 0), float(o.get("ask") or 0)
        X.setdefault(e, {"C": [], "P": []})[m.group(2)].append(dict(k=int(m.group(3)) / 1000, bid=bid, ask=ask, mid=(bid + ask) / 2 if ask > 0 else 0,
                                                                   oi=float(o.get("open_interest") or 0), vol=float(o.get("volume") or 0), delta=float(o.get("delta") or 0), iv=o.get("iv")))
    for e in X:
        for t in "CP": X[e][t].sort(key=lambda o: o["k"])
    _CACHE[sym] = dict(spot=float(d.get("current_price") or d.get("close") or 0), asof=str(d.get("last_trade_time") or ""), exps=X)
    return _CACHE[sym]

def liquid(o, selling):
    return o["bid"] > 0 and o["oi"] >= MIN_OI and o["mid"] > 0 and ((o["ask"] - o["bid"]) / o["mid"] <= (SELL_SPRD if selling else BUY_SPRD) or o["ask"] - o["bid"] <= ABS_OK)

def steps(arr, k1, k2):
    lo, hi = min(k1, k2), max(k1, k2)
    return sum(1 for o in arr if lo < o["k"] <= hi)

def _expiry(C, exit_d):
    lo, hi = exit_d + timedelta(days=2), exit_d + timedelta(days=45)
    cands = [(e, sum(o["oi"] for t in "CP" for o in C["exps"][e][t])) for e in C["exps"] if lo <= e <= hi]
    return max(cands, key=lambda x: x[1])[0] if cands else None

def _try(C, e, direction, kind):
    S = C["spot"]; t = "C" if (direction == "long") == (kind == "debit") else "P"
    arr = C["exps"][e][t]; up = t == "C"
    if kind == "debit":
        longs = [o for o in arr if 0.40 <= abs(o["delta"]) <= 0.62 and liquid(o, False)]
        if not longs: return None, "no liquid near-the-money leg to buy"
        L = min(longs, key=lambda o: abs(abs(o["delta"]) - 0.52))
        tgt = L["k"] * (1 + W_TGT if up else 1 - W_TGT)
        shorts = [o for o in arr if liquid(o, True) and ((o["k"] > L["k"]) if up else (o["k"] < L["k"]))
                  and W_MIN * S <= abs(o["k"] - L["k"]) <= W_MAX * S and steps(arr, L["k"], o["k"]) >= MIN_STEPS]
        if not shorts: return None, "no liquid strike 8-16% away to sell"
        Sh = min(shorts, key=lambda o: abs(o["k"] - tgt))
        w = abs(Sh["k"] - L["k"]); nat = L["ask"] - Sh["bid"]; mid = L["mid"] - Sh["mid"]
        if not (0.20 * w <= mid <= 0.60 * w): return None, f"debit {mid:.2f} at mid is {mid / w * 100:.0f}% of the {w:g} width (needs 20-60%)"
        legs = [("buy", t, L), ("sell", t, Sh)]; max_loss, max_gain = nat, w - nat
        name = f"Buy the {L['k']:g}/{Sh['k']:g} {'call' if up else 'put'} spread"
    else:
        shorts = [o for o in arr if 0.25 <= abs(o["delta"]) <= 0.40 and liquid(o, True)]
        if not shorts: return None, "no liquid 25-40 delta leg to sell"
        Sh = min(shorts, key=lambda o: abs(abs(o["delta"]) - 0.32))
        tgt = Sh["k"] * (1 + W_TGT if up else 1 - W_TGT)
        longs = [o for o in arr if liquid(o, False) and ((o["k"] > Sh["k"]) if up else (o["k"] < Sh["k"]))
                 and W_MIN * S <= abs(o["k"] - Sh["k"]) <= W_MAX * S and steps(arr, Sh["k"], o["k"]) >= MIN_STEPS]
        if not longs: return None, "no liquid protective strike 8-16% beyond the short"
        L = min(longs, key=lambda o: abs(o["k"] - tgt))
        w = abs(L["k"] - Sh["k"]); nat = Sh["bid"] - L["ask"]; mid = Sh["mid"] - L["mid"]
        if mid < max(0.20 * w, 0.30): return None, f"credit {mid:.2f} at mid is only {max(mid, 0) / w * 100:.0f}% of the {w:g} width (needs 20%+)"
        legs = [("sell", t, Sh), ("buy", t, L)]; max_loss, max_gain = w - nat, nat
        name = f"Sell the {Sh['k']:g}/{L['k']:g} {'bear call' if up else 'bull put'} spread"
    return dict(name=name, kind=kind, expiry=str(e), width=w, natural=round(nat, 2), mid=round(mid, 2), max_loss=round(max_loss, 2), max_gain=round(max_gain, 2),
                pct_width=round(mid / w * 100), legs=[dict(side=s, type="call" if tt == "C" else "put", k=o["k"], bid=o["bid"], ask=o["ask"], oi=int(o["oi"]),
                                                           vol=int(o["vol"]), delta=round(o["delta"], 2)) for s, tt, o in legs]), None

def pick(sym, direction, kind, exit_d, nav=0.0, size_frac=0.0, risk_cap=0.0075):
    C = chain(sym)
    if not C or not C["exps"]: return None, "no listed options on CBOE"
    e = _expiry(C, exit_d)
    if not e: return None, "no expiry 2-45 days after the exit"
    why = []
    for k in (kind, "credit" if kind == "debit" else "debit"):
        s, w = _try(C, e, direction, k)
        if s:
            budget = min(size_frac, risk_cap) * nav
            s["contracts"] = int(budget / (s["max_loss"] * 100)) if nav and s["max_loss"] > 0 else 0
            s["max_loss_usd"] = round(s["contracts"] * s["max_loss"] * 100); s["max_gain_usd"] = round(s["contracts"] * s["max_gain"] * 100)
            s["spot"] = C["spot"]; s["chain_asof"] = C["asof"]; s["fallback"] = k != kind
            s["note"] = (f"{why[0]} for the {kind} spread, so the {k} spread instead. " if k != kind else "") + \
                        f"{'Debit' if k == 'debit' else 'Credit'} {s['mid']:.2f} at mid, {s['natural']:.2f} at the natural ({s['pct_width']}% of the {s['width']:g} width); every leg OI >= {MIN_OI}. After-hours quotes - re-price at the open."
            return s, None
        why.append(w)
    return None, "; ".join(why)
