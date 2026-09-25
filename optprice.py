# Black-Scholes vertical-spread valuation — used by the auto-ladder to estimate what a spread was
# worth AT the stock rung it fired on (best-practice fill pricing), instead of the round-tripped mark.
# Per-leg IV comes from the live chain (remark stamps iv_long/iv_short); T = days-to-expiry/365.
import math

def _N(x):                                   # standard normal CDF
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))

def bs(cp, S, K, T, sigma, r=0.045):
    """Black-Scholes price of one European option. cp 'c'|'p'. Falls back to intrinsic at T<=0/vol<=0."""
    S = float(S); K = float(K)
    if T <= 0 or sigma <= 0:
        return max(0.0, (S - K) if cp == "c" else (K - S))
    d1 = (math.log(S / K) + (r + sigma * sigma / 2.0) * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)
    if cp == "c":
        return S * _N(d1) - K * math.exp(-r * T) * _N(d2)
    return K * math.exp(-r * T) * _N(-d2) - S * _N(-d1)

def spread_value_at(struct, S, klong, kshort, iv_long, iv_short, T, r=0.045):
    """Model a vertical spread's value at underlying price S. Debit → net long premium; credit → the
    COST TO CLOSE (buy back), which decays to 0 as the trade wins. Clamped to [0, width]."""
    il = (iv_long or 30.0) / 100.0; is_ = (iv_short or 30.0) / 100.0
    if struct == "call_spread":                       # debit: long lower call − short higher call
        v = bs("c", S, klong, T, il, r) - bs("c", S, kshort, T, is_, r); w = abs(kshort - klong)
    elif struct == "put_spread":                      # debit bearish: long higher put − short lower put
        v = bs("p", S, klong, T, il, r) - bs("p", S, kshort, T, is_, r); w = abs(klong - kshort)
    elif struct == "bull_put_spread":                 # credit: short higher put − long lower put (cost to close)
        v = bs("p", S, kshort, T, is_, r) - bs("p", S, klong, T, il, r); w = abs(kshort - klong)
    elif struct == "bear_call_spread":                # credit: short lower call − long higher call (cost to close)
        v = bs("c", S, kshort, T, is_, r) - bs("c", S, klong, T, il, r); w = abs(klong - kshort)
    else:
        return None
    return round(min(max(v, 0.0), w), 2)
