"""The studies the honest check can score in one pass.

One Study(...) line is one study. ma_dist is the Query Machine rule: the close's
percent distance from its own N-day average, including that close and nothing
after it. "3% below" means the close is at least 3% under that average.
move is an n-bar percent change. freq W uses completed weeks.

    python study_stats.py --catalog
    python study_stats.py --catalog --json catalog_honest.json
"""


class Study:
    def __init__(self, id, symbol, kind, label, n, side, pct, freq="D"):
        self.id, self.symbol, self.kind, self.label = id, symbol, kind, label
        self.n, self.side, self.pct, self.freq = int(n), side, float(pct), freq

    def as_dict(self):
        return {"id": self.id, "symbol": self.symbol, "kind": self.kind, "label": self.label,
                "n": self.n, "side": self.side, "pct": self.pct, "freq": self.freq}


def _slug(symbol, kind, n, side, pct, freq):
    return f"{symbol.replace('/', '_')}_{kind}_{n}_{side}_{pct:g}_{freq}".lower()


def _ma(symbol, side, pct, n=65):
    sign = "-" if side == "below" else "+"
    return Study(_slug(symbol, "ma", n, side, pct, "D"), symbol, "ma_dist",
                 f"{symbol} · {sign}{pct:g}% {side} {n}d MA", n, side, pct, "D")


def _move(symbol, pct, freq, n=1):
    unit = {"D": "day", "W": "week", "M": "month"}[freq]
    return Study(_slug(symbol, "move", n, "down", pct, freq), symbol, "move",
                 f"{symbol} down {pct:g}% in a {unit}", n, "down", pct, freq)


# Names the MA screen already treats as a book, plus the ratios Brad scored by hand.
_MA_NAMES = ["QQQ", "SPY", "QQQ/SPY", "IWF/IWD", "MTUM/SPYV", "SMH/SPY",
             "IWM/SPY", "XLK/XLF", "XLY/XLP", "GLD/SLV", "HYG/TLT"]

# These come from the Compass ratio panel (sector_compass.py).
# SPY/RSP was already on this grid; it lives here so the pair is scored once.
_COMPASS_RATIOS = ["SPY/RSP", "MTUM/RSP", "SMH/QQQE", "QQQ/QQQE", "SPHB/SPLV", "IJR/IWM",
                   "SPYV/SPY", "SPMO/SPY", "COPX/GLD", "HYG/LQD", "SPYV/SPMO"]

# New Compass legs. The catalog's missing-price hint lists these for build_rc_history.py.
COMPASS_LEGS = ["QQQE", "SPHB", "SPLV", "SPMO", "COPX", "LQD"]

STUDIES = (
    [_move("QQQ", 3, "D"), _move("QQQ", 3, "W"), _move("SPY", 3, "D")]
    + [_ma(sym, side, pct) for sym in _MA_NAMES for side in ("below", "above") for pct in (3, 6)]
    + [_ma(sym, side, pct) for sym in _COMPASS_RATIOS for side in ("below", "above") for pct in (3, 6)]
)


def studies():
    ids = [s.id for s in STUDIES]
    if len(ids) != len(set(ids)):
        raise ValueError("catalog ids must be unique")
    return list(STUDIES)


def symbols_needed(rows=None):
    out = []
    for s in rows or studies():
        out.extend(s.symbol.split("/") if "/" in s.symbol else [s.symbol])
    return sorted(set(out))
