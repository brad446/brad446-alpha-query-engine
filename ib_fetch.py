"""
IBKR data adapter (ib_insync)
=============================
Headless OHLCV from a running IB Gateway / TWS / IBKR Desktop socket API, returned
in the SAME (field, ticker) MultiIndex shape as yf.download — so it drops straight
into the platform's fetch layer (scan cache, range_close, outside_reversal, …).

Requires the socket API enabled in TWS/Gateway/Desktop:
  Configure/Settings → API → Settings → Enable ActiveX and Socket Clients,
  note the port (7496 live-TWS / 4001 live-Gateway), add 127.0.0.1 to Trusted IPs.

    python ib_fetch.py SPY MRVL NVDA          # smoke test
    from ib_fetch import hist_many            # -> MultiIndex OHLCV frame
"""
import asyncio
try:                                       # Py 3.12+/3.14: ib_async's import-time get_event_loop() needs a loop
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())
import pandas as pd
from ib_async import IB, Stock, util

PORTS = [7496, 4001, 7497, 4002]          # live-TWS, live-GW, paper-TWS, paper-GW

def connect(port=None, client_id=17, host="127.0.0.1", timeout=8, retries=3, backoff=3):
    """Connect to IBKR, retrying the port list a few times so a TRANSIENT drop
    (connection momentarily refused) self-recovers instead of failing the mark run."""
    import time
    ib = IB()
    ports = [port] if port else PORTS
    for attempt in range(max(1, retries)):
        for p in ports:
            try:
                ib.connect(host, p, clientId=client_id, timeout=timeout, readonly=True)
                if ib.isConnected():
                    return ib, p
            except Exception:
                try: ib.disconnect()
                except Exception: pass
        if attempt < retries - 1:
            time.sleep(backoff)                      # brief backoff, then retry the whole port list
    raise ConnectionError(f"No IBKR API on {host}:{[port] if port else PORTS} after {retries} tries — "
                          f"enable the socket API in TWS/Gateway/Desktop.")

_SYM_MAP = {"BRK-B": "BRK B", "BRK.B": "BRK B", "BF-B": "BF B", "BF.B": "BF B"}  # IBKR uses a space

def hist(ib, symbol, duration="1 Y", bar="1 day", what="ADJUSTED_LAST"):
    c = Stock(_SYM_MAP.get(symbol, symbol), "SMART", "USD")
    if not ib.qualifyContracts(c):
        return None
    bars = ib.reqHistoricalData(c, endDateTime="", durationStr=duration,
                                barSizeSetting=bar, whatToShow=what, useRTH=True, formatDate=1)
    if not bars:
        return None
    df = util.df(bars)
    df.index = pd.DatetimeIndex(pd.to_datetime(df["date"]).dt.tz_localize(None))
    return df[["open", "high", "low", "close", "volume"]].rename(
        columns={"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"})

# TWS can stay CONNECTED while every contract lookup hangs (2026-10-28: SPY qualify timed out; ib_async's RequestTimeout defaults to 0 =
# wait forever, so daily_testing / range_close hung in merge_tail until the watchdog killed them - 3 sessions of Daily Testing lost).
# Every request in hist_many / futures_many now has a time limit, and STALL_N timeouts in a row abort the batch -> None (callers fall back).
STALL_N = 5


def hist_many(symbols, duration="1 Y", bar="1 day", port=None, pace=0.05, verbose=True, req_timeout=30):
    ib, p = connect(port)
    ib.RequestTimeout = req_timeout
    if verbose: print(f"IBKR connected on port {p}")
    frames, miss = {}, []; stall = 0
    try:
        for i, s in enumerate(symbols, 1):
            try:
                d = hist(ib, s, duration, bar)
                if d is not None and len(d): frames[s] = d
                else: miss.append(s)
                stall = 0
            except TimeoutError:
                miss.append(s); stall += 1
                if stall >= STALL_N:
                    print(f"IBKR not answering ({stall} requests in a row timed out at {req_timeout}s) - batch skipped, caller falls back")
                    return None
            except Exception:
                miss.append(s)
            ib.sleep(pace)
            if verbose and i % 50 == 0: print(f"  {i}/{len(symbols)} ({len(frames)} ok)")
    finally:
        ib.disconnect()
    if verbose: print(f"IBKR: {len(frames)}/{len(symbols)} fetched" + (f" · miss: {', '.join(miss[:8])}" if miss else ""))
    if not frames:
        return None
    out = {fld: pd.concat({s: frames[s][fld] for s in frames}, axis=1)
           for fld in ("Open", "High", "Low", "Close", "Volume")}
    return pd.concat(out, axis=1)          # columns: (field, ticker) — matches yf.download

# ── continuous commodity futures ───────────────────────────────────────────────
_CONT_EXCH = {                              # root -> exchange for the continuous front month
    "CL": "NYMEX", "NG": "NYMEX", "RB": "NYMEX", "HO": "NYMEX",          # energy
    "GC": "COMEX", "SI": "COMEX", "HG": "COMEX", "PL": "NYMEX", "PA": "NYMEX",  # metals
    "ZC": "CBOT", "ZW": "CBOT", "ZS": "CBOT", "ZL": "CBOT", "ZM": "CBOT",       # grains
    "KC": "NYBOT", "SB": "NYBOT", "CT": "NYBOT", "CC": "NYBOT",          # softs
    "LE": "CME", "HE": "CME",                                            # meats
    "BTC": "CME", "MBT": "CME", "ETH": "CME", "MET": "CME"}              # CME crypto (BTC = 5 bitcoin, MBT micro = 0.1)
KNOWN_NO_CONTFUT = {"BTC", "ETH"}        # IBKR has never served a CONTFUT for these roots here ('Unknown contract') - not an alert; MBT / MET work
# DATED-CONTRACT universe (marking / replay / booking of specific months) = the commodity map above + rates, FX, Eurex, gilts.
# Kept separate so build_rc_history.py, which loops _CONT_EXCH for its continuous-contract universe, is unchanged. (2026-09-24)
_SPEC_EXCH = dict(_CONT_EXCH, **{
    "ZT": "CBOT", "ZF": "CBOT", "ZN": "CBOT", "ZB": "CBOT",              # US Treasury futures
    "EUR": "CME", "JPY": "CME", "GBP": "CME", "AUD": "CME", "CAD": "CME", "CHF": "CME", "MXP": "CME",   # CME FX (EUR = 6E, 125k)
    "GBL": "EUREX", "GBM": "EUREX", "GBS": "EUREX", "GBX": "EUREX", "BTP": "EUREX", "OAT": "EUREX",   # Eurex govvies (EUR)
    "R": "ICEEU",                                                        # ICE Long Gilt (GBP)
    "ES": "CME", "FDAX": "EUREX", "FCE": "MONEP"})                       # equity index: E-mini S&P, full DAX (EUR 25), CAC 40 (EUR 10) - 2026-10-01
_CCY = {"EUREX": "EUR", "ICEEU": "GBP", "MONEP": "EUR"}                                  # contract currency by exchange (default USD)

_TCLASS = {"EUR": "6E", "JPY": "6J", "GBP": "6B", "AUD": "6A", "CAD": "6C", "CHF": "6S", "MXP": "6M",   # CME FX: IBKR symbol -> trading class
           "GBL": "FGBL", "GBM": "FGBM", "GBS": "FGBS", "GBX": "FGBX", "BTP": "FBTP", "OAT": "FOAT", "R": "R",
           "ES": "ES", "FDAX": "FDAX", "FCE": "FCE"}
# contract-code root -> IBKR SYMBOL where they differ (one IBKR symbol, several contract sizes): FDAXZ26 = DAX/FDAX, FCEV26 = CAC40/FCE
_SYM = {"FDAX": "DAX", "FDXM": "DAX", "FDXS": "DAX", "FCE": "CAC40"}

_DUR_STEPS = ["30 Y", "20 Y", "15 Y", "10 Y", "5 Y", "3 Y", "2 Y", "1 Y"]
def _dur_years(d):
    n, u = str(d).split()
    return int(n) * {"Y": 1.0, "M": 1 / 12, "W": 1 / 52, "D": 1 / 365, "S": 1 / 31536000}.get(u, 1.0)

LAST_SHORT = {}          # root -> (requested, served) for the latest futures_many / hist_cont calls that got LESS history than asked

def hist_cont(ib, root, exch, duration="1 Y", bar="1 day", what="TRADES"):
    """IBKR continuous front-month OHLCV. When IBKR refuses a LONG history it steps down (15 Y -> 10 Y -> ... -> 1 Y) and marks the
    frame: df.attrs['served'] != df.attrs['requested']. Callers that keep deep history splice the short series onto what they hold.
    Why (2026-11-01/02): right after the HO and LE October contracts expired, IBKR answered 'Unknown contract' (error 162) to any HO / LE
    CONTFUT request longer than 2 Y - every other root still served 15 Y - so the nightly silently kept 12-day-old HO / LE histories."""
    from ib_async import ContFuture
    c = ContFuture(root, exch, currency="USD")
    if not ib.qualifyContracts(c):
        return None
    served = duration
    bars = ib.reqHistoricalData(c, endDateTime="", durationStr=duration,
                                barSizeSetting=bar, whatToShow=what, useRTH=False, formatDate=1)
    if not bars and str(duration).endswith(" Y") and _dur_years(duration) > 1:
        for dur in [x for x in _DUR_STEPS if _dur_years(x) < _dur_years(duration)]:
            ib.sleep(0.5)
            bars = ib.reqHistoricalData(c, endDateTime="", durationStr=dur,
                                        barSizeSetting=bar, whatToShow=what, useRTH=False, formatDate=1)
            if bars:
                served = dur; break
    if not bars:
        return None
    if served != duration:
        LAST_SHORT[root] = (duration, served)
        try:
            import data_events
            data_events.record("short_history", "ib_fetch.hist_cont", root + "=F", f"IBKR refused {duration} of continuous history; served {served} ({getattr(c, 'localSymbol', '')})")
        except Exception:
            pass
    df = util.df(bars)
    df.index = pd.DatetimeIndex(pd.to_datetime(df["date"]).dt.tz_localize(None))
    out = df[["open", "high", "low", "close", "volume"]].rename(
        columns={"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"})
    out.attrs["requested"], out.attrs["served"] = duration, served
    return out

_MONTH = {"F": "01", "G": "02", "H": "03", "J": "04", "K": "05", "M": "06",
          "N": "07", "Q": "08", "U": "09", "V": "10", "X": "11", "Z": "12"}
def parse_contract(code):
    """'HOX26' -> ('HO','202611'). Root = leading letters, then month-letter + 2-digit year."""
    import re
    m = re.match(r"^([A-Z]+)([FGHJKMNQUVXZ])(\d{2})$", str(code).strip().upper())
    if not m:
        return None
    root, mon, yy = m.groups()
    return root, f"20{yy}{_MONTH[mon]}"

def hist_spec(ib, root, exch, yyyymm, duration="1 D", bar="1 day", what="TRADES"):
    """OHLCV for a SPECIFIC futures contract month (not the continuous), e.g. HO 202611."""
    from ib_async import Future
    ccy = _CCY.get(exch, "USD")
    sym = _SYM.get(root, root)
    c = Future(sym, yyyymm, exch, currency=ccy, tradingClass=_TCLASS.get(root, root))   # tradingClass pins SI vs SIL, FDAX vs FDXM, etc.
    if not ib.qualifyContracts(c):
        c = Future(sym, yyyymm, exch, currency=ccy)                     # retry without the hint
        if not ib.qualifyContracts(c):
            return None
    if exch == "ICEEU":                                                  # ib_async re-sends ICE's "YYYYMMDD HH:MM:SS GB" expiry, which IBKR rejects -
        from ib_async import Contract                                    # request by conId alone
        c = Contract(secType="FUT", conId=c.conId, exchange=exch, currency=ccy)
    bars = ib.reqHistoricalData(c, endDateTime="", durationStr=duration,
                                barSizeSetting=bar, whatToShow=what, useRTH=False, formatDate=1)
    if not bars:
        return None
    df = util.df(bars)
    # intraday bars arrive in the EXCHANGE's own zone (Eurex MET, ICE GB-Eire, CBOT US/Central, NYMEX US/Eastern).
    # Convert to ET before dropping the zone - stripping it raw put a Bund bar 6h away from an ET timestamp and paired
    # Gilt/Bund bars an hour apart (2026-09-24). Daily bars are plain dates and pass through unchanged.
    s = pd.to_datetime(df["date"])
    if getattr(s.dt, "tz", None) is not None:
        s = s.dt.tz_convert("America/New_York")
    df.index = pd.DatetimeIndex(s.dt.tz_localize(None))
    return df[["open", "high", "low", "close", "volume"]].rename(
        columns={"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"})

def spread_sync(ib, p, duration="2 D", bar="5 mins", with_legs=False):
    """Value a two-leg futures position (fx_a*A - ratio2*fx_b*B) at the LAST BAR WHERE BOTH LEGS TRADED.
    Latest-print-per-leg is wrong when the legs keep different hours: Euro-BTP stops at 19:00 CET while the Bund trades
    overnight, so a 21:37 ET mark paired a 12:55 ET BTP with a live Bund and booked +$5.4k of phantom P&L (2026-09-24).
    Returns (value, et_timestamp) or (None, None)."""
    a_c, b_c = parse_contract(p["contract"]), parse_contract(p["contract2"])
    none = (None, None, None, None) if with_legs else (None, None)
    if not a_c or not b_c:
        return none
    a = hist_spec(ib, a_c[0], _SPEC_EXCH.get(a_c[0], "NYMEX"), a_c[1], duration, bar)
    b = hist_spec(ib, b_c[0], _SPEC_EXCH.get(b_c[0], "NYMEX"), b_c[1], duration, bar)
    if a is None or b is None or not len(a) or not len(b):
        return none
    j = pd.concat([a["Close"].rename("a"), b["Close"].rename("b")], axis=1, join="inner").dropna()
    # Skip bars still forming on the ~10-min delayed futures feed (2026-09-28): a 06:46 mark took the 06:30 bar
    # while it was partial (2.4934) and the finished bar read 2.5331, a $397 overstatement on the Gilt/Bund.
    try:
        _n, _u = bar.split()[0], bar.split()[1]
        _step = pd.Timedelta(minutes=int(_n)) if _u.startswith("min") else (pd.Timedelta(hours=int(_n)) if _u.startswith("hour") else None)
        if _step is not None:
            _now = pd.Timestamp.now(tz="America/New_York").tz_localize(None)
            _idx = j.index.tz_convert("America/New_York").tz_localize(None) if getattr(j.index, "tz", None) is not None else j.index
            j = j[_idx + _step + pd.Timedelta(minutes=10) <= _now]
    except Exception:
        pass
    if not len(j):
        return none
    fa, fb, r2 = float(p.get("fx_a") or 1), float(p.get("fx_b") or 1), float(p.get("ratio2") or 1)
    t = j.index[-1]
    v = round(fa * j["a"].iloc[-1] - r2 * fb * j["b"].iloc[-1], 4)
    return (v, t, float(j["a"].iloc[-1]), float(j["b"].iloc[-1])) if with_legs else (v, t)

def specifics_many(codes, exch_map=None, duration="1 D", bar="1 day", port=None, pace=0.08, verbose=True):
    """Latest close per SPECIFIC contract code (e.g. 'HOX26','CLV26','SIZ26').
    Returns {code: last_close}. Skips codes that don't parse / qualify / return data."""
    exch_map = exch_map or _SPEC_EXCH
    ib, p = connect(port)
    if verbose: print(f"IBKR (specific contracts) connected on port {p}")
    out = {}
    try:
        for code in codes:
            pc = parse_contract(code)
            if not pc:
                continue
            root, yyyymm = pc; e = exch_map.get(root)
            if not e:
                continue
            try:
                d = hist_spec(ib, root, e, yyyymm, duration, bar)
                if d is not None and len(d):
                    out[code] = float(d["Close"].dropna().iloc[-1])
            except Exception:
                pass
            ib.sleep(pace)
    finally:
        ib.disconnect()
    if verbose: print(f"IBKR specifics: {len(out)}/{len(codes)} fetched")
    return out

def futures_many(roots, duration="1 Y", bar="1 day", port=None, exch_map=None, pace=0.08, verbose=True, req_timeout=90):
    """Continuous-futures OHLCV for a list of roots, in the same (field, ticker) MultiIndex
    shape as hist_many / yf.download. Roots with no exchange mapping or no data are skipped."""
    exch_map = exch_map or _CONT_EXCH
    LAST_SHORT.clear()                                   # per batch: which roots came back with less history than asked
    ib, p = connect(port)
    ib.RequestTimeout = req_timeout
    if verbose: print(f"IBKR (futures) connected on port {p}")
    frames, miss = {}, []; stall = 0
    try:
        for i, root in enumerate(roots, 1):
            e = exch_map.get(root)
            if not e:
                miss.append(root); continue
            try:
                d = hist_cont(ib, root, e, duration, bar)
                if d is not None and len(d): frames[root] = d
                else: miss.append(root)
                stall = 0
            except TimeoutError:
                miss.append(root); stall += 1
                if stall >= STALL_N:
                    print(f"IBKR futures not answering ({stall} requests in a row timed out at {req_timeout}s) - batch skipped")
                    return None
            except Exception:
                miss.append(root)
            ib.sleep(pace)
        # one retry pass for the misses (2026-10-29 06:5x: CL NG RB HO timed out while IBKR was recovering from its overnight reset, the
        # other 16 came back, and Daily Testing commodities published without the two energy ideas the nightly had)
        retry, miss = [r for r in miss if exch_map.get(r)], [r for r in miss if not exch_map.get(r)]
        for root in retry:
            try:
                ib.sleep(1.0); d = hist_cont(ib, root, exch_map[root], duration, bar)
                if d is not None and len(d): frames[root] = d
                else: miss.append(root)
            except Exception:
                miss.append(root)
    finally:
        ib.disconnect()
    if verbose: print(f"IBKR futures: {len(frames)}/{len(roots)} fetched" + (f" · miss: {', '.join(miss)}" if miss else "") + (f" (retried {len(retry)})" if retry else "")
                      + (f" · SHORT history: {', '.join(f'{r} {LAST_SHORT[r][1]} of {LAST_SHORT[r][0]}' for r in frames if r in LAST_SHORT)}" if any(r in LAST_SHORT for r in frames) else ""))
    try:
        import data_events
        for r in miss:
            if r not in KNOWN_NO_CONTFUT: data_events.record("fetch_miss", "ib_fetch.futures_many", r + "=F", f"no continuous bars for {duration} (after a retry)")
    except Exception:
        pass
    if not frames:
        return None
    frames = {s + "=F": v for s, v in frames.items()}    # namespace: futures roots (CL, HE…) collide with tickers (Colgate, Hawaiian El.)
    out = {fld: pd.concat({s: frames[s][fld] for s in frames}, axis=1)
           for fld in ("Open", "High", "Low", "Close", "Volume")}
    return pd.concat(out, axis=1)

def add_commodities(HLCO, roots, duration="1 Y", port=None):
    """Add continuous-futures OHLC columns to existing (H,L,C,O) frames.
    Returns ((H,L,C,O), added_roots). No-op if the gateway is down or nothing fetched."""
    H, L, C, O = HLCO
    up = port or port_open()
    if not up:
        return (H, L, C, O), []
    cf = futures_many(roots, duration=duration, port=up, verbose=True)
    if cf is None:
        return (H, L, C, O), []
    cH, cL, cC, cO = cf["High"], cf["Low"], cf["Close"], cf["Open"]
    idx = C.index.union(cC.index)
    H, L, C, O = H.reindex(idx), L.reindex(idx), C.reindex(idx), O.reindex(idx)
    added = []
    for r in cC.columns:
        H[r] = cH[r].reindex(idx); L[r] = cL[r].reindex(idx)
        C[r] = cC[r].reindex(idx); O[r] = cO[r].reindex(idx)
        added.append(r)
    return (H, L, C, O), added

# ── commodity calendar spreads (front-vs-deferred, real intraday combo OHLC) ─────
_MON_ABBR = {"01": "Jan", "02": "Feb", "03": "Mar", "04": "Apr", "05": "May", "06": "Jun",
             "07": "Jul", "08": "Aug", "09": "Sep", "10": "Oct", "11": "Nov", "12": "Dec"}

def list_futures(ib, sym, exch, asof_yyyymmdd, currency="USD"):
    """All listed outright futures for a root, future-dated, sorted by expiry ascending.
    Returns [(conId, lastTradeYmd, localSymbol, contractMonth), ...].
    NB: lastTradeYmd is the EXPIRY date (energy expires the month before delivery);
    contractMonth ('YYYYMM') is the DELIVERY month — the authoritative label."""
    from ib_async import Future
    det = ib.reqContractDetails(Future(sym, exchange=exch, currency=currency))
    out = []
    for d in det:
        c = d.contract
        ymd = (c.lastTradeDateOrContractMonth or "")[:8]
        cm = (d.contractMonth or ymd)[:6]                 # delivery month YYYYMM
        if len(ymd) == 8 and ymd >= asof_yyyymmdd and c.conId:
            out.append((c.conId, ymd, c.localSymbol, cm))
    out.sort(key=lambda t: t[1])
    # de-dup by delivery month (some roots list dupes across trading classes)
    seen, uniq = set(), []
    for t in out:
        if t[3] in seen: continue
        seen.add(t[3]); uniq.append(t)
    return uniq

def cal_specs(contracts, per_anchor=3, far_extra=1, dec_anchor=True):
    """front-vs-deferred spread specs from a sorted contract list.
    Anchors on the front month and (optionally) the first December contract beyond it."""
    if len(contracts) < 2:
        return []
    anchors = [0]
    if dec_anchor:
        for i, c in enumerate(contracts):
            if i > 0 and c[3][4:6] == "12":              # Dec DELIVERY contract
                anchors.append(i); break
    specs, seen = [], set()
    for a in anchors:
        near = contracts[a]
        backs = list(range(a + 1, min(a + 1 + per_anchor, len(contracts))))
        if far_extra and a + per_anchor + 2 < len(contracts):
            backs.append(a + per_anchor + 2)
        for b in backs:
            far = contracts[b]
            k = (near[0], far[0])
            if k in seen: continue
            seen.add(k); specs.append((near, far))
    return specs

def _spread_key(sym, near_local, far_local):
    far_suf = far_local[len(sym):] if far_local.startswith(sym) else far_local
    return f"{near_local}-{far_suf}"                       # e.g. CLV6-Z6 , NGZ26-H27

def _spread_lbl(near_ymd, far_ymd):
    return f"{_MON_ABBR.get(near_ymd[4:6], near_ymd[4:6])}{near_ymd[2:4]}-{_MON_ABBR.get(far_ymd[4:6], far_ymd[4:6])}{far_ymd[2:4]}"

def spread_hist(ib, sym, exch, near_con, far_con, duration="1 Y", bar="1 day", what="MIDPOINT"):
    from ib_async import Contract, ComboLeg
    combo = Contract(symbol=sym, secType="BAG", currency="USD", exchange=exch)
    combo.comboLegs = [ComboLeg(conId=near_con, ratio=1, action="BUY", exchange=exch),
                       ComboLeg(conId=far_con, ratio=1, action="SELL", exchange=exch)]
    bars = ib.reqHistoricalData(combo, endDateTime="", durationStr=duration,
                                barSizeSetting=bar, whatToShow=what, useRTH=False, formatDate=1)
    if not bars:
        return None
    df = util.df(bars)
    df.index = pd.DatetimeIndex(pd.to_datetime(df["date"]).dt.tz_localize(None))
    return df[["open", "high", "low", "close", "volume"]].rename(
        columns={"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"})

def spreads_many(cmdty_exch, asof_yyyymmdd, duration="1 Y", bar="1 day", what="MIDPOINT",
                 per_anchor=3, port=None, pace=0.1, verbose=True):
    """Build front-vs-deferred calendar-spread OHLC for {root: exchange}.
    Returns (frame, meta) — frame is a (field, key) MultiIndex like yf.download;
    meta maps key -> {'root','exch','near','far','label'}.  None if nothing fetched."""
    ib, p = connect(port)
    if verbose: print(f"IBKR (cal-spreads) connected on port {p}")
    frames, meta, miss = {}, {}, []
    try:
        for root, exch in cmdty_exch.items():
            try:
                contracts = list_futures(ib, root, exch, asof_yyyymmdd)
            except Exception:
                miss.append(f"{root}:list"); continue
            specs = cal_specs(contracts, per_anchor=per_anchor)
            for near, far in specs:
                key = _spread_key(root, near[2], far[2])
                try:
                    d = spread_hist(ib, root, exch, near[0], far[0], duration, bar, what)
                    if d is not None and len(d):
                        frames[key] = d
                        meta[key] = {"root": root, "exch": exch, "near": near[3], "far": far[3],
                                     "label": _spread_lbl(near[3], far[3])}
                    else:
                        miss.append(key)
                except Exception:
                    miss.append(key)
                ib.sleep(pace)
    finally:
        ib.disconnect()
    if verbose: print(f"IBKR cal-spreads: {len(frames)} built" + (f" · miss: {', '.join(miss[:10])}" if miss else ""))
    if not frames:
        return None, {}
    out = {fld: pd.concat({s: frames[s][fld] for s in frames}, axis=1)
           for fld in ("Open", "High", "Low", "Close", "Volume")}
    return pd.concat(out, axis=1), meta

def add_cal_spreads(HLCO, cmdty_exch, asof_yyyymmdd, duration="1 Y", what="MIDPOINT", per_anchor=3, port=None):
    """Overlay calendar-spread OHLC columns onto (H,L,C,O). Returns ((H,L,C,O), meta).
    No-op if the gateway is down or nothing fetched."""
    H, L, C, O = HLCO
    up = port or port_open()
    if not up:
        return (H, L, C, O), {}
    cf, meta = spreads_many(cmdty_exch, asof_yyyymmdd, duration=duration, what=what, per_anchor=per_anchor, port=up)
    if cf is None:
        return (H, L, C, O), {}
    cH, cL, cC, cO = cf["High"], cf["Low"], cf["Close"], cf["Open"]
    idx = C.index.union(cC.index)
    H, L, C, O = H.reindex(idx), L.reindex(idx), C.reindex(idx), O.reindex(idx)
    for k in cC.columns:
        H[k] = cH[k].reindex(idx); L[k] = cL[k].reindex(idx)
        C[k] = cC[k].reindex(idx); O[k] = cO[k].reindex(idx)
    return (H, L, C, O), meta

def port_open(ports=None):
    import socket
    for p in (ports or PORTS):
        try:
            s = socket.create_connection(("127.0.0.1", p), timeout=0.5); s.close(); return p
        except Exception:
            pass
    return None

def merge_tail(HLCO, tickers, days=12, port=None):
    """Overlay IBKR's reliable recent OHLC onto existing (H,L,C,O) frames — IBKR wins
    on the recent dates where it has a real bar. Returns ((H,L,C,O), reached_ibkr).
    No-op (frames unchanged, False) if the gateway isn't listening."""
    H, L, C, O = HLCO
    up = port or port_open()
    if not up:
        return (H, L, C, O), False
    ib = hist_many([t for t in tickers if t in C.columns], duration=f"{max(6, days)} D",
                   port=up, verbose=False)
    if ib is None:
        return (H, L, C, O), False
    iH, iL, iC, iO = ib["High"], ib["Low"], ib["Close"], ib["Open"]
    idx = C.index.union(iC.index)
    H, L, C, O = H.reindex(idx), L.reindex(idx), C.reindex(idx), O.reindex(idx)
    for t in iC.columns:
        if t not in C.columns:
            continue
        cm = [d for d in iC.index if pd.notna(iC[t].get(d))]
        if not cm:
            continue
        O.loc[cm, t] = iO[t].reindex(cm).values; H.loc[cm, t] = iH[t].reindex(cm).values
        L.loc[cm, t] = iL[t].reindex(cm).values; C.loc[cm, t] = iC[t].reindex(cm).values
    return (H, L, C, O), True

if __name__ == "__main__":
    import sys
    syms = [s.upper() for s in sys.argv[1:]] or ["SPY", "MRVL", "NVDA", "COIN", "AMD"]
    df = hist_many(syms, duration="10 D")
    if df is None:
        print("no data"); raise SystemExit
    C = df["Close"]
    print("last bar in frame:", C.dropna(how="all").index[-1].date())
    for s in syms:
        if s in C.columns:
            cc = C[s].dropna()
            print(f"  {s}: last {cc.index[-1].date()}  close {cc.iloc[-1]:.2f}")
