"""regime_gate.py - cross-asset absorption-ratio overlay for MA-stretch mean-reversion entries.

AR2 is the variance share of the top 2 principal components of a rolling 63-day correlation matrix of
daily returns on a 10-asset universe (SPX, NDX, EEM, TLT, HYG, DXY, USDJPY, GOLD, WTI, COPPER). The
value for day t uses closes through day t. A graded multiplier in [floor, 1] throttles NEW entries
and the stretch book's gross cap. Open positions are left alone. The overlay is not a signal filter
and does not re-tier a scaled size back onto the house bands.

Config lives in regime_gate.json. `enabled` defaults to false, so merging this module changes no
sizes until the owner turns it on. Missing or stale cross-asset data fails safe: multiplier = 1.0
and a warning is logged.

Live entries use the multiplier known at the previous completed session (signal at close t, trade
from t+1), matching the research convention.

    python regime_gate.py     # prints today's reading (needs local price stores or Yahoo)
"""
from __future__ import annotations

import bisect
import json
import logging
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "regime_gate.json"
LOG = logging.getLogger("regime_gate")

UNIVERSE = ["SPX", "NDX", "EEM", "TLT", "HYG", "DXY", "USDJPY", "GOLD", "WTI", "COPPER"]
CALENDAR_COL = "SPX"
RETURN_CLIPS = {"WTI": (-0.35, 0.35)}

# Local-store tickers, then Yahoo fallbacks. SPY / QQQ stand in for the cash indexes when the
# analog cache has no ^GSPC / ^NDX file: both ETFs are already in the Range-Close universe.
LOCAL_MAP = {
    "SPX": [("analog", "^GSPC"), ("rc", "SPY")],
    "NDX": [("analog", "^NDX"), ("rc", "QQQ")],
    "EEM": [("rc", "EEM")],
    "TLT": [("rc", "TLT")],
    "HYG": [("rc", "HYG")],
    "DXY": [("analog", "DX-Y.NYB")],
    "USDJPY": [("analog_fred", "DEXJPUS"), ("analog", "JPY=X")],
    "GOLD": [("fut", "GC=F"), ("rc", "GC=F"), ("analog", "GC=F")],
    "WTI": [("fut", "CL=F"), ("rc", "CL=F"), ("analog", "CL=F")],
    "COPPER": [("fut", "HG=F"), ("rc", "HG=F"), ("analog", "HG=F")],
}
YAHOO_MAP = {
    "SPX": "^GSPC", "NDX": "^NDX", "EEM": "EEM", "TLT": "TLT", "HYG": "HYG",
    "DXY": "DX-Y.NYB", "USDJPY": "JPY=X", "GOLD": "GC=F", "WTI": "CL=F", "COPPER": "HG=F",
}


@dataclass(frozen=True)
class GateConfig:
    enabled: bool = False
    window: int = 63
    min_obs_frac: float = 0.70
    smooth_span: int = 0
    pct_min_periods: int = 252
    start_pct: float = 0.70
    full_pct: float = 0.95
    floor: float = 0.25
    hysteresis: bool = True
    reentry_pct: float = 0.60
    max_step_up: float = 0.25


DEFAULT_CONFIG = GateConfig()


def load_config(path: Optional[Path] = None) -> GateConfig:
    """Read regime_gate.json. Missing file or missing keys keep the defaults (flag OFF)."""
    p = Path(path) if path else CONFIG_PATH
    raw = {}
    if p.is_file():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            LOG.warning("regime_gate config unreadable (%s) - using defaults, flag OFF", e)
            raw = {}
    allowed = {f.name for f in fields(GateConfig)}
    kw = {k: raw[k] for k in allowed if k in raw}
    return GateConfig(**{**asdict(DEFAULT_CONFIG), **kw})


def prepare_prices(prices: pd.DataFrame, universe=UNIVERSE, calendar_col: str = CALENDAR_COL) -> pd.DataFrame:
    """Align a daily close panel to the US equity calendar and keep the universe columns."""
    px = prices.copy()
    px.index = pd.to_datetime(px.index)
    px = px.sort_index()
    missing = [c for c in universe if c not in px.columns]
    if missing:
        raise ValueError(f"prices is missing universe columns: {missing}")
    if calendar_col in px.columns:
        px = px[px[calendar_col].notna()]
    px = px[px.index.day_of_week < 5]
    return px[list(universe)].ffill(limit=5)


def universe_returns(prices: pd.DataFrame, universe=UNIVERSE) -> pd.DataFrame:
    px = prepare_prices(prices, universe)
    rets = px.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
    for c, (lo, hi) in RETURN_CLIPS.items():
        if c in rets.columns:
            rets[c] = rets[c].clip(lo, hi)
    return rets


def absorption_ratio(rets: pd.DataFrame, window: int = 63, n_components: int = 2, min_obs_frac: float = 0.70) -> pd.Series:
    """Causal rolling absorption ratio. Value at t uses returns in (t-window, t]."""
    vals = rets.values
    n = len(rets)
    out = np.full(n, np.nan)
    min_obs = max(30, int(window * min_obs_frac))
    for i in range(window, n):
        w = vals[i - window + 1 : i + 1]
        w = w[~np.isnan(w).any(axis=1)]
        if len(w) < min_obs:
            continue
        sd = w.std(axis=0)
        if (sd <= 0).any():
            continue
        C = np.corrcoef(w, rowvar=False)
        if np.isnan(C).any():
            continue
        eig = np.maximum(np.linalg.eigvalsh(C)[::-1], 1e-12)
        out[i] = float(eig[:n_components].sum() / eig.sum())
    return pd.Series(out, index=rets.index, name=f"AR{n_components}")


def expanding_percentile(s: pd.Series, min_periods: int = 252) -> pd.Series:
    """Causal expanding percentile rank of s_t among all non-NaN values up to and including t."""
    v = s.values.astype(float)
    out = np.full(len(v), np.nan)
    hist: list[float] = []
    for i, x in enumerate(v):
        if np.isnan(x):
            continue
        bisect.insort(hist, x)
        if len(hist) >= min_periods:
            out[i] = bisect.bisect_right(hist, x) / len(hist)
    return pd.Series(out, index=s.index, name=(str(s.name) + "_pct") if s.name else "pct")


def graded_multiplier(pct: pd.Series, start_pct: float = 0.70, full_pct: float = 0.95, floor: float = 0.25) -> pd.Series:
    """Map an expanding percentile to a raw multiplier in [floor, 1]."""
    if not (0 <= floor <= 1) or not (0 < start_pct < full_pct <= 1):
        raise ValueError("need 0 <= floor <= 1 and 0 < start_pct < full_pct <= 1")
    p = pct.astype(float)
    m = pd.Series(1.0, index=p.index)
    mid = (p > start_pct) & (p < full_pct)
    m[mid] = floor + (1.0 - floor) * (full_pct - p[mid]) / (full_pct - start_pct)
    m[p >= full_pct] = floor
    m[p.isna()] = 1.0
    return m.clip(floor, 1.0)


def apply_hysteresis(raw: pd.Series, pct: pd.Series, reentry_pct: float = 0.60, max_step_up: float = 0.25) -> pd.Series:
    """Cuts immediate; increases only once pct <= reentry_pct, ramped by <= max_step_up per day."""
    r = raw.values.astype(float)
    p = pct.values.astype(float)
    out = np.empty(len(r))
    prev = 1.0
    for i in range(len(r)):
        target = r[i]
        if target <= prev:
            cur = target
        elif not np.isnan(p[i]) and p[i] <= reentry_pct:
            cur = min(target, prev + max_step_up)
        else:
            cur = prev
        out[i] = cur
        prev = cur
    return pd.Series(out, index=raw.index, name="multiplier")


def compute_gate(prices: pd.DataFrame, config: GateConfig = DEFAULT_CONFIG, universe=UNIVERSE) -> pd.DataFrame:
    """Full pipeline. Row t is known at the close of t and applies to entries from t+1."""
    rets = universe_returns(prices, universe)
    ar2 = absorption_ratio(rets, config.window, 2, config.min_obs_frac)
    if config.smooth_span and config.smooth_span > 1:
        used = ar2.ewm(span=config.smooth_span, adjust=False).mean().where(ar2.notna())
    else:
        used = ar2
    pct = expanding_percentile(used, config.pct_min_periods)
    raw = graded_multiplier(pct, config.start_pct, config.full_pct, config.floor)
    mult = apply_hysteresis(raw, pct, config.reentry_pct, config.max_step_up) if config.hysteresis else raw.copy()
    state = pd.Series("normal", index=pct.index, dtype=object)
    state[pct.isna()] = "warmup"
    state[(mult < 1.0) & (raw < 1.0)] = "throttle"
    held = (mult < 1.0) & (raw >= 1.0)
    rising = mult.diff().fillna(0) > 1e-12
    state[held & ~rising] = "reentry-hold"
    state[held & rising] = "reentry-ramp"
    return pd.DataFrame({"ar2": ar2, "ar2_used": used, "ar2_pct": pct, "raw": raw, "multiplier": mult, "state": state})


def _as_date(x) -> date:
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    return pd.Timestamp(x).date()


def _prev_weekday(d: date) -> date:
    x = d - timedelta(days=1)
    while x.weekday() >= 5:
        x -= timedelta(days=1)
    return x


def _fail(reason: str, config: GateConfig, extra=None) -> dict:
    LOG.warning("regime_gate fail-safe multiplier=1.0: %s", reason)
    print(f"regime_gate WARNING: {reason} - multiplier 1.0")
    out = {"enabled": bool(config.enabled), "ok": False, "multiplier": 1.0, "warning": reason,
           "date": None, "ar2": None, "ar2_pct": None, "state": "fail-safe", "config": asdict(config)}
    if extra:
        out.update(extra)
    return out


def _off(config: GateConfig) -> dict:
    return {"enabled": False, "ok": True, "multiplier": 1.0, "warning": None,
            "date": None, "ar2": None, "ar2_pct": None, "state": "off", "config": asdict(config)}


def _analog_name(ticker: str) -> str:
    return "yf_" + "".join(c if c.isalnum() else "_" for c in ticker) + ".csv"


def _read_rc(root: Path, ticker: str) -> Optional[pd.Series]:
    p = root / "web" / "data" / "rc_hist" / f"{ticker}.json"
    if not p.is_file():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        s = pd.Series(d["c"], index=pd.to_datetime(d["dates"]), dtype=float).dropna()
        return s if len(s) else None
    except Exception:
        return None


def _read_fut(root: Path, ticker: str) -> Optional[pd.Series]:
    p = root / "web" / "data" / "fut_base" / f"{ticker}.json"
    if not p.is_file():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        s = pd.Series(d["c"], index=pd.to_datetime(d["dates"]), dtype=float).dropna()
        return s if len(s) else None
    except Exception:
        return None


def _read_analog(root: Path, ticker: str) -> Optional[pd.Series]:
    p = root / "web" / "data" / "analog_cache" / _analog_name(ticker)
    if not p.is_file():
        return None
    try:
        s = pd.read_csv(p, index_col=0, parse_dates=True).iloc[:, 0]
        s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
        s = pd.to_numeric(s, errors="coerce").dropna()
        return s if len(s) else None
    except Exception:
        return None


def _read_analog_fred(root: Path, series: str) -> Optional[pd.Series]:
    p = root / "web" / "data" / "analog_cache" / f"fred_{series}.csv"
    if not p.is_file():
        return None
    try:
        d = pd.read_csv(p)
        d.columns = ["d", series]
        s = pd.to_numeric(d.assign(d=pd.to_datetime(d["d"])).set_index("d")[series], errors="coerce").dropna()
        return s if len(s) else None
    except Exception:
        return None


def load_local_prices(root: Optional[Path] = None) -> tuple[Optional[pd.DataFrame], list[str]]:
    """Assemble the 10-asset panel from stores the nightly already writes. No network."""
    root = Path(root) if root else ROOT
    cols, missing = {}, []
    for name, sources in LOCAL_MAP.items():
        series = None
        for kind, ticker in sources:
            if kind == "analog":
                series = _read_analog(root, ticker)
            elif kind == "analog_fred":
                series = _read_analog_fred(root, ticker)
            elif kind == "fut":
                series = _read_fut(root, ticker)
            else:
                series = _read_rc(root, ticker)
            if series is not None:
                break
        if series is None:
            missing.append(name)
        else:
            cols[name] = series
    if missing:
        return None, missing
    px = pd.DataFrame(cols).sort_index()
    return px, []


def load_yahoo_prices() -> tuple[Optional[pd.DataFrame], list[str]]:
    """Yahoo daily closes for the research universe. Used only when local stores are incomplete."""
    try:
        import yfinance as yf
        try:
            import ibkr_yf  # noqa: F401 - IBKR-first daily bars when IBKR_PRIMARY is set
        except Exception:
            pass
    except Exception as e:
        return None, [f"yfinance unavailable ({e})"]
    cols, missing = {}, []
    for name, ticker in YAHOO_MAP.items():
        try:
            d = yf.download(ticker, start="2010-01-01", auto_adjust=True, progress=False)
            c = d["Close"]
            c = c.iloc[:, 0] if isinstance(c, pd.DataFrame) else c
            c = c.dropna()
            c.index = pd.to_datetime(c.index).tz_localize(None).normalize()
            if len(c) < 300:
                missing.append(name)
            else:
                cols[name] = c
        except Exception:
            missing.append(name)
    if missing:
        return None, missing
    return pd.DataFrame(cols).sort_index(), []


def load_prices(root: Optional[Path] = None, fetch: bool = False) -> tuple[Optional[pd.DataFrame], str]:
    px, missing = load_local_prices(root)
    if px is not None:
        return px, "local"
    if fetch:
        ypx, ymiss = load_yahoo_prices()
        if ypx is not None:
            return ypx, "yahoo"
        return None, "missing " + ", ".join(missing + [m for m in ymiss if m not in missing])
    return None, "missing " + ", ".join(missing)


def entry_reading(prices: Optional[pd.DataFrame] = None, config: Optional[GateConfig] = None,
                  today=None, root: Optional[Path] = None, fetch: bool = False) -> dict:
    """Multiplier for entries placed on `today`. Uses the last completed session before today.

    Flag off -> multiplier 1.0 and no data load. Flag on with missing/stale data -> 1.0 + warning.
    """
    config = config or load_config()
    if not config.enabled:
        return _off(config)
    today_d = _as_date(today or date.today())
    src = "caller"
    if prices is None:
        prices, src = load_prices(root=root, fetch=fetch)
        if prices is None:
            return _fail(f"cross-asset data {src}", config)
    if prices is None or getattr(prices, "empty", True):
        return _fail("cross-asset prices missing", config)
    try:
        px = prices.copy()
        px.index = pd.to_datetime(px.index)
        px = px[px.index.date < today_d]          # drop a still-forming today bar
        if px.empty:
            return _fail("no completed cross-asset session before today", config)
        last = px.index.max().date()
        need = _prev_weekday(today_d)
        if last < need:
            return _fail(f"cross-asset data stale (last {last}, need {need})", config, {"src": src})
        gate = compute_gate(px, config)
        if gate.empty:
            return _fail("regime gate produced no rows", config)
        last_row = gate.iloc[-1]
        mult = float(last_row["multiplier"])
        if not np.isfinite(mult):
            return _fail("regime multiplier is not finite", config)
        mult = float(np.clip(mult, config.floor, 1.0))
        return {"enabled": True, "ok": True, "multiplier": round(mult, 4), "warning": None,
                "date": str(gate.index[-1].date()),
                "ar2": None if pd.isna(last_row["ar2"]) else round(float(last_row["ar2"]), 4),
                "ar2_pct": None if pd.isna(last_row["ar2_pct"]) else round(float(last_row["ar2_pct"]), 4),
                "raw": round(float(last_row["raw"]), 4), "state": str(last_row["state"]),
                "src": src, "config": asdict(config)}
    except Exception as e:
        return _fail(f"regime gate failed ({e})", config)


def _mult_of(reading) -> float:
    if reading is None:
        return 1.0
    if isinstance(reading, dict):
        if not reading.get("enabled", True):
            return 1.0
        return float(np.clip(reading.get("multiplier", 1.0), 0.0, 1.0))
    return float(np.clip(reading, 0.0, 1.0))


def scale_weight(weight: float, reading) -> float:
    """Scale a sized weight. Does not re-tier. A skip stays a skip."""
    w = float(weight or 0.0)
    if w <= 0:
        return 0.0
    return w * _mult_of(reading)


def gross_cap(gross_max: float, reading) -> float:
    return float(gross_max) * _mult_of(reading)


def apply_overlay(size, reading, size_key: str = "blend"):
    """Scale an AQI desk size after the house band. Leaves the tier label unchanged."""
    m = _mult_of(reading)
    if isinstance(size, dict):
        out = dict(size)
        base = float(size.get(size_key, 0.0) or 0.0)
        out["regime_multiplier"] = round(m, 4)
        out[f"{size_key}_ungated"] = base
        out[size_key] = base * m
        return out
    return float(size) * m


def scale_stretch_entry(q: float, gross_max: float, reading) -> tuple[float, float, dict]:
    """Scale a stretch-book entry weight and the gross cap together."""
    m = _mult_of(reading)
    q0 = float(q or 0.0)
    meta = {"regime_multiplier": round(m, 4), "q_ungated": q0, "blend": q0}
    return scale_weight(q0, reading), gross_cap(gross_max, reading), meta


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(json.dumps(entry_reading(fetch=True), indent=2, default=str))
