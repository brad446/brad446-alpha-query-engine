"""
Gap-Open Regime Study — forward intraday paths after significant gap opens
==========================================================================
Backdrop (Brad, Sep 14 2026): oil + a growth-slowdown note gapped QQQ ~-1.5%,
semis/memory much lower, and a bid into energy/refiners. This study asks: given
a significant gap open, what do the forward returns look like — hour by hour —
over the next 10 sessions, measured within each group's own regime.

Groups, regimes and gap triggers (directional):
  index        QQQ/SPY/…      Oct 1 2025   gap <= -1.25%   (the market backdrop)
  tech_etf     SMH/SOXX/…     Oct 1 2025   gap <= -3%
  tech_name    NVDA/MU/…      Oct 1 2025   gap <= -5%
  energy_etf   XOP/CRAK/…     Mar 1 2026   gap >= +3%
  energy_name  VLO/MPC/…      Mar 1 2026   gap >= +3%
  energy_fut   CL/RB/HO/BZ    Mar 1 2026   gap >= +3%   (outright; cal spreads = follow-up)

Method: gap% = open/prev_close - 1 (daily). For each event, chain the cumulative
return from the event-day open across the next 10 sessions' RTH 60-min bars (~65
windows). Pool all events in the group. Report the median path with p25/p75, plus
the SAME path measured relative to the index backdrop (name - QQQ, aligned by
timestamp) — the headline. A session x hour-of-day heatmap shows the time-of-day
structure. Output: web/gap_regime.html (+ web/data/gap_regime.json).
"""
import os, sys, json
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
WEB = Path(__file__).parent / "web"; (WEB / "data").mkdir(parents=True, exist_ok=True)

REGIME_TECH = "2025-10-01"
REGIME_ENER = "2026-03-01"
TODAY_ET = pd.Timestamp.now(tz="America/New_York").date()   # LIVE tags fire only when the latest bar is actually today
FWD_SESSIONS = 10
N_WIN = 70                       # cap on forward RTH 60-min windows (~10 sessions x 7)
RTH0, RTH1 = "09:30", "16:00"    # regular-hours filter (America/New_York)
BENCH = "QQQ"                    # index backdrop for the relative path

# group -> (regime_start, direction, threshold_pct, [tickers])
GROUPS = {
    "index":       (REGIME_TECH, "down", -1.25, ["QQQ", "SPY", "IWM", "DIA"]),
    "tech_etf":    (REGIME_TECH, "down", -3.0,  ["SMH", "SOXX", "XSD", "SOXQ"]),
    "tech_name":   (REGIME_TECH, "down", -5.0,  ["NVDA", "AMD", "AVGO", "MU", "TSM", "ASML", "LRCX",
                                                 "AMAT", "KLAC", "MRVL", "MPWR", "WDC", "STX", "ARM", "SMCI", "PLTR"]),
    "energy_etf":  (REGIME_ENER, "up",   3.0,   ["XOP", "XLE", "CRAK", "OIH", "VDE"]),
    "energy_name": (REGIME_ENER, "up",   3.0,   ["VLO", "MPC", "PSX", "DINO", "PBF", "DK",
                                                 "XOM", "CVX", "COP", "EOG", "DVN", "OXY", "FANG"]),
    "energy_fut":  (REGIME_ENER, "up",   3.0,   ["CL=F", "RB=F", "HO=F", "BZ=F"]),
}
GROUP_LBL = {"index": "Index backdrop", "tech_etf": "Semi / AI ETFs", "tech_name": "Semi / AI single names",
             "energy_etf": "Energy ETFs", "energy_name": "Energy single names", "energy_fut": "Energy futures (outright)"}
NICE = {"CL=F": "WTI Crude", "RB=F": "RBOB", "HO=F": "Heating Oil", "BZ=F": "Brent"}

# ── mirror lens: the SAME groups / regimes / universes with the direction flipped ──
#    tested = tech gaps DOWN (bounce?) / energy gaps UP (continuation?)
#    mirror = tech gaps UP  (continuation?) / energy gaps DOWN (bounce?)
#    Built as a second set of groups (key + "_m") so every downstream path — full build,
#    --live refresh, per-name briefs, Radar standouts — handles both lenses identically.
MIRROR_SFX = "_m"
TESTED_KEYS = list(GROUPS.keys())
for _k in TESTED_KEYS:
    _reg, _dir, _thr, _tks = GROUPS[_k]
    GROUPS[_k + MIRROR_SFX] = (_reg, "up" if _dir == "down" else "down", -_thr, _tks)
    GROUP_LBL[_k + MIRROR_SFX] = GROUP_LBL[_k] + " · mirror"
def lens_of(k):
    return "mirror" if k.endswith(MIRROR_SFX) else "tested"

ALL_TK = sorted({t for _, _, _, ts in GROUPS.values() for t in ts} | {BENCH})
EQ_TK = [t for t in ALL_TK if "=F" not in t]
FUT_TK = [t for t in ALL_TK if "=F" in t]

# ── fetch: daily (gap detection) + 60-min (forward path) ─────────────────────
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
LIVE = "--live" in sys.argv          # lightweight open-time refresh: recompute today's gaps + standouts only, reuse last night's paths/stats
GJSON = WEB / "data" / "gap_regime.json"
def dl(tks, **kw):
    if not tks:
        return None
    return yf.download(tks, progress=False, auto_adjust=False, group_by="ticker", **kw)

print(f"Fetching {'daily only (live refresh)' if LIVE else 'daily + 60m'} for {len(ALL_TK)} tickers...")
DAILY = dl(ALL_TK, period=("20d" if LIVE else "2y"), interval="1d")
H60_EQ = None if LIVE else dl(EQ_TK, period="730d", interval="60m")
H60_FUT = None if LIVE else dl(FUT_TK, period="730d", interval="60m")

def _col(df, tk, field):
    """robust column access across yfinance single/multi shapes."""
    try:
        if isinstance(df.columns, pd.MultiIndex):
            return df[tk][field].dropna()
        return df[field].dropna()
    except Exception:
        return None

def daily_ohlc(tk):
    o = _col(DAILY, tk, "Open"); c = _col(DAILY, tk, "Close")
    if o is None or c is None or not len(o):
        return None
    df = pd.concat([o, c], axis=1); df.columns = ["open", "close"]
    return df.dropna()

# ── today's TRUE open = the first RTH 1-min print. yfinance's intraday daily row carries a dirty
#    "Open" early in the session (Sep 16: PBF showed -7.4% on the daily bar, -1.6% on the first RTH
#    print) — so today's gap is measured off the 1-min open vs the last SETTLED daily close.
#    Historical daily opens settle by EOD and are used as-is.
M1 = dl(ALL_TK, period="1d", interval="1m", prepost=False)
# FUTURES: Yahoo's daily =F bar and its 1-min series can sit on DIFFERENT contract months around a roll — that printed a
# spurious RBOB -7%/-8% and HO -5% "gap" three mornings running (Sep 16-18). For =F tickers today's gap is measured
# like-for-like on ONE series: the previous session's last RTH 1-min print vs today's first RTH print.
M1F = dl(FUT_TK, period="5d", interval="1m", prepost=False) if FUT_TK else None
# IBKR FRONT-MONTH GAPS (2026-10-05): RBOB printed a fake +5.98% "gap" at 09:31 - Yahoo's 1-min bars for today were not out
# yet, so the old fallback compared today's DAILY open (already on the Nov contract) with yesterday's 1-min close (Oct). The gap
# is now measured on IBKR's DATED front-month contract (nearest expiry more than 2 days out): the prior session's last RTH 1-min
# close vs today's first RTH 1-min print ON THE SAME CONTRACT - a roll cannot create a gap. Yahoo (below) is only the fallback.
def _ibkr_fut_gaps(tks):
    out = {}
    try:
        import ib_fetch
        from ib_async import Future
        ib, _ = ib_fetch.connect(client_id=47, retries=1)
    except Exception as e:
        print(f"  [ibkr gaps] IBKR unavailable ({str(e)[:60]}) - Yahoo fallback")
        return out
    try:
        cut = (pd.Timestamp(TODAY_ET) + pd.Timedelta(days=2)).strftime("%Y%m%d")
        for tk in tks:
            root = tk.replace("=F", ""); exch = ib_fetch._SPEC_EXCH.get(root, "NYMEX")
            try:
                cds = ib.reqContractDetails(Future(root, exchange=exch, currency=ib_fetch._CCY.get(exch, "USD")))
                fronts = sorted((c for c in cds if c.contract.lastTradeDateOrContractMonth[:8] > cut),
                                key=lambda c: c.contract.lastTradeDateOrContractMonth)
                if not fronts:
                    continue
                fc = fronts[0].contract; cmonth = fronts[0].contractMonth     # CONTRACT month (Nov = 202611), not the last trade date (Oct 20)
                bars = ib_fetch.hist_spec(ib, root, exch, cmonth, duration="3 D", bar="1 min")
                if bars is None or not len(bars):
                    continue
                s = bars.copy(); s.index = pd.to_datetime(s.index)
                rth = s.between_time(RTH0, RTH1)
                today = rth[[t.date() == TODAY_ET for t in rth.index]]; prev = rth[[t.date() < TODAY_ET for t in rth.index]]
                if not len(prev):
                    continue
                if not len(today):
                    out[tk] = ("pending", fc.localSymbol); continue          # today's RTH print not out yet: NO gap yet
                g = (float(today["Open"].iloc[0]) / float(prev["Close"].iloc[-1]) - 1.0) * 100.0
                out[tk] = (g, fc.localSymbol)
                print(f"  [ibkr gaps] {tk} on {fc.localSymbol}: prev RTH close {float(prev['Close'].iloc[-1])} ({prev.index[-1]:%m-%d %H:%M}) "
                      f"-> today first RTH {float(today['Open'].iloc[0])} ({today.index[0]:%H:%M}) = {g:+.2f}%")
            except Exception as e:
                print(f"  [ibkr gaps] {tk}: {str(e)[:70]} - Yahoo fallback")
    finally:
        ib.disconnect()
    return out
IBKR_FUT_GAPS = _ibkr_fut_gaps(FUT_TK) if FUT_TK else {}


def fut_gap(tk, d=None):
    ig = IBKR_FUT_GAPS.get(tk)
    if ig is not None:
        return None if ig[0] == "pending" else ig[0]           # IBKR answered for the same contract - authoritative
    c = _col(M1F, tk, "Close"); o = _col(M1F, tk, "Open")
    if c is None or o is None or not len(c):
        return None
    try:
        ci = c.index.tz_convert("America/New_York") if c.index.tz is not None else c.index.tz_localize("UTC").tz_convert("America/New_York")
    except Exception:
        return None
    cs = pd.Series(c.values, index=ci).between_time(RTH0, RTH1); os_ = pd.Series(o.values, index=ci).between_time(RTH0, RTH1)
    today = os_[[t.date() == TODAY_ET for t in os_.index]]; prev = cs[[t.date() < TODAY_ET for t in cs.index]]
    if not len(prev) or float(prev.iloc[-1]) <= 0:
        return None
    if len(today):
        t_open = float(today.iloc[0])
    else:                                        # no 1-min print for today yet (Yahoo is ~10-15 min late). The old fallback to today's DAILY
        return None                              # open was the 2026-10-05 RBOB +5.98% bug (daily row on Nov vs 1-min close on Oct) - removed
    # ROLL GUARD (2026-09-25): Yahoo can switch contract months INSIDE its own 1-min series overnight - Brent printed one
    # -6.62% bar at 03:30 and a fake -8.07% "gap" while WTI was -2.2%. A genuine overnight move builds over many bars; a single
    # 1-min jump >= ROLL_JUMP% between yesterday's RTH close and now is a roll, so it is taken OUT of the gap (and logged).
    seg = pd.Series(c.values, index=ci)
    seg = seg[(seg.index >= prev.index[-1])]
    if len(seg) > 2:
        r = seg.pct_change().dropna()
        jumps = r[r.abs() >= ROLL_JUMP / 100]
        if len(jumps):
            adj = float(np.prod(1 + jumps.values))
            print(f"  [roll guard] {tk}: removed {len(jumps)} one-bar jump(s) " + ", ".join(f"{v*100:+.2f}% at {t:%m-%d %H:%M}" for t, v in jumps.items())
                  + f" -> gap {((t_open / float(prev.iloc[-1])) - 1) * 100:+.2f}% becomes {((t_open / adj / float(prev.iloc[-1])) - 1) * 100:+.2f}%")
            t_open = t_open / adj
    return (t_open / float(prev.iloc[-1]) - 1.0) * 100.0
ROLL_JUMP = 1.5
def today_open(tk):
    o = _col(M1, tk, "Open")
    if o is None or not len(o):
        return None, None
    try:
        idx = o.index.tz_convert("America/New_York") if o.index.tz is not None else o.index.tz_localize("UTC").tz_convert("America/New_York")
    except Exception:
        return None, None
    o = pd.Series(o.values, index=idx).between_time(RTH0, RTH1)
    o = o[[t.date() == TODAY_ET for t in o.index]]
    return (float(o.iloc[0]), TODAY_ET) if len(o) else (None, None)

def live_gap(tk, d):
    """(gap%, session date) for the latest session: first RTH 1-min open vs last settled daily close
    when today's tape is printing; otherwise the daily bar (open / prior close)."""
    if "=F" in tk:                                            # futures: like-for-like on the 1-min series (see fut_gap)
        fg = fut_gap(tk, d)
        if fg is not None:
            return fg, TODAY_ET
        return 0.0, d.index[-1].date()                       # no like-for-like print -> report NO gap rather than a cross-contract artifact
    to, td = today_open(tk)
    if to is not None and td == TODAY_ET:
        prev = d["close"][[ts.date() < TODAY_ET for ts in d.index]]
        if len(prev):
            return (to / float(prev.iloc[-1]) - 1.0) * 100.0, TODAY_ET
    return (float(d["open"].iloc[-1]) / float(d["close"].iloc[-2]) - 1.0) * 100.0, d.index[-1].date()

def make_standouts(gdict):
    """names that genuinely beat their pool (win>pool, ≥50%, median≥0, n≥3), live-flagged."""
    out = []
    for k, g in gdict.items():
        gw = g["win_abs"]
        for r in g["names"]:
            if (r["win_abs"] is not None and gw is not None and r["win_abs"] > gw
                    and r["win_abs"] >= 50 and (r["med_abs"] or 0) >= 0 and r["n"] >= 3):
                out.append({"name": r["name"], "tk": r["tk"], "group": k, "glabel": g["label"], "lens": lens_of(k),
                            "dir": g["dir"], "thr": g["thr"], "regime_lbl": g["regime_lbl"],
                            "n": r["n"], "win": r["win_abs"], "med": r["med_abs"], "med_rel": r["med_rel"],
                            "gap": r["gap"], "live": r.get("last_gap") is not None, "last_gap": r.get("last_gap"),
                            "href": f"https://alphaquery-research.pages.dev/gap_regime.html#g_{k}_{r['tk']}"})
    out.sort(key=lambda x: (-(1 if x["live"] else 0), -x["win"], -(x["med"] if x["med"] is not None else -999)))
    return out

# ── --live fast-path: recompute today's opening gaps + standouts on last night's study, no 60m fetch ──
if LIVE:
    if not GJSON.exists():
        print("[--live] no existing gap_regime.json — run the full build first"); sys.exit(0)
    prev = json.loads(GJSON.read_text(encoding="utf-8"))
    latest = None
    for k, (regime, direction, thr, tks) in GROUPS.items():
        g = prev["groups"].get(k)
        if not g:
            continue
        today, lastgap = [], {}
        for tk in tks:
            d = daily_ohlc(tk)
            if d is None or len(d) < 2:
                continue
            lg, ld = live_gap(tk, d)                          # first RTH 1-min print when today is live
            latest = max(latest, ld) if latest else ld
            hit = (lg <= thr) if direction == "down" else (lg >= thr)
            if hit and ld == TODAY_ET:                        # date-gate: only genuine same-day gaps
                today.append({"name": NICE.get(tk, tk), "tk": tk, "gap": round(lg, 2), "date": str(ld)})
                lastgap[tk] = round(lg, 2)
        g["today"] = today
        for r in g["names"]:
            r["last_gap"] = lastgap.get(r["tk"])
    prev["standouts"] = make_standouts(prev["groups"])
    if latest:
        prev["asof"] = str(latest)
    prev["generated"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    GJSON.write_text(json.dumps(prev, separators=(",", ":")), encoding="utf-8")
    nl = sum(1 for s in prev["standouts"] if s["live"])
    print(f"[--live] refreshed today's gaps + standouts from first RTH prints · {len(prev['standouts'])} standouts, {nl} LIVE · asof {latest}")
    # fall through to the page render off the cached study + fresh gaps (the today strip and per-name
    # "Live today" banners are server-rendered, so the HTML must be regenerated, not just the JSON)
    groups, asof, standouts = prev["groups"], prev.get("asof", ""), prev["standouts"]

def h60(tk):
    src = H60_FUT if "=F" in tk else H60_EQ
    o = _col(src, tk, "Open"); c = _col(src, tk, "Close")
    if o is None or c is None or not len(o):
        return None
    df = pd.concat([o, c], axis=1); df.columns = ["open", "close"]
    df = df.dropna()
    # to America/New_York, RTH only
    try:
        idx = df.index
        idx = idx.tz_convert("America/New_York") if idx.tz is not None else idx.tz_localize("UTC").tz_convert("America/New_York")
        df.index = idx
    except Exception:
        pass
    df = df.between_time(RTH0, RTH1)
    return df

# pre-build bench 60m once
BENCH60 = h60(BENCH)

def find_gaps(tk, regime, direction, thr):
    d = daily_ohlc(tk)
    if d is None or len(d) < 2:
        return []
    d = d[d.index >= pd.Timestamp(regime)]
    prev_close = d["close"].shift(1)
    gap = (d["open"] / prev_close - 1.0) * 100.0
    if direction == "down":
        ev = gap[gap <= thr]
    else:
        ev = gap[gap >= thr]
    return [(ts, float(g)) for ts, g in ev.items() if np.isfinite(g)]

def fwd_path(series60, base_open, event_date, sessions=FWD_SESSIONS):
    """cumulative % return from base_open across the next `sessions` RTH days,
    one point per RTH 60-min bar. Returns list aligned to window index 0..K."""
    if series60 is None or not len(series60):
        return None
    days = sorted({t.date() for t in series60.index if t.date() >= event_date})
    if not days:
        return None
    days = days[:sessions]
    mask = series60.index.map(lambda t: t.date() in set(days))
    seg = series60[mask]
    if len(seg) < 3:
        return None
    return [(t, float(seg["close"].iloc[i] / base_open - 1.0) * 100.0) for i, t in enumerate(seg.index)]

def build_group(key):
    regime, direction, thr, tks = GROUPS[key]
    reg_date = pd.Timestamp(regime).date()
    paths_abs, paths_rel, events, today = [], [], [], []
    names_hit = set()
    latest_session = None; last_px = {}
    for tk in tks:
        s60 = h60(tk)
        if s60 is None:
            continue
        # session opens per day (first RTH bar open)
        day_open = s60.groupby(s60.index.map(lambda t: t.date()))["open"].first()
        gaps = find_gaps(tk, regime, direction, thr)
        # today's live trigger = the most recent daily session gap meeting the threshold
        d = daily_ohlc(tk)
        if d is not None and len(d) >= 2:
            last_px[tk] = float(d["close"].iloc[-1])
            lg, ld = live_gap(tk, d)                          # first RTH 1-min print when today is live
            latest_session = max(latest_session, ld) if latest_session else ld
            hit = (lg <= thr) if direction == "down" else (lg >= thr)
            if hit and ld == TODAY_ET:                        # date-gate: only genuine same-day gaps
                today.append({"name": NICE.get(tk, tk), "tk": tk, "gap": round(lg, 2), "date": str(ld)})
        for ev_ts, g in gaps:
            ev_date = ev_ts.date()
            if ev_date not in day_open.index:
                continue
            base = float(day_open.loc[ev_date])
            pa = fwd_path(s60, base, ev_date)          # [(t, cum_ret%), ...]
            if not pa or len(pa) < 5:
                continue
            # relative to bench over the same timestamps
            pr = None
            if BENCH60 is not None and key != "index":
                bopen = BENCH60.groupby(BENCH60.index.map(lambda t: t.date()))["open"].first()
                if ev_date in bopen.index:
                    bbase = float(bopen.loc[ev_date])
                    bmap = (BENCH60["close"] / bbase - 1.0) * 100.0
                    pr = [(t, (rv - float(bmap.get(t))) if (bmap.get(t) is not None and np.isfinite(bmap.get(t))) else None) for t, rv in pa]
            paths_abs.append((ev_date, tk, pa[:N_WIN]))
            if pr is not None:
                paths_rel.append((ev_date, tk, pr[:N_WIN]))
            names_hit.add(tk)
            end_abs = pa[-1][1]
            end_rel = next((pr[i][1] for i in range(len(pr) - 1, -1, -1) if pr and pr[i][1] is not None), None) if pr else None
            events.append({"name": NICE.get(tk, tk), "tk": tk, "date": str(ev_date), "gap": round(g, 2),
                           "end_abs": round(end_abs, 2), "end_rel": (round(end_rel, 2) if end_rel is not None else None)})
    HRS = ["09:30", "10:30", "11:30", "12:30", "13:30", "14:30", "15:30"]
    # pool median path by window index
    def pool(paths):
        if not paths:
            return {"n": 0, "med": [], "p25": [], "p75": []}
        K = min(N_WIN, max(len(v) for _, _, v in paths))
        med, p25, p75 = [], [], []
        for i in range(K):
            col = [v[i][1] for _, _, v in paths if i < len(v) and v[i][1] is not None]
            if not col:
                med.append(None); p25.append(None); p75.append(None); continue
            med.append(round(float(np.median(col)), 2))
            p25.append(round(float(np.percentile(col, 25)), 2))
            p75.append(round(float(np.percentile(col, 75)), 2))
        return {"n": len(paths), "med": med, "p25": p25, "p75": p75}
    A, R = pool(paths_abs), pool(paths_rel)
    # session x hour heatmap: median cumulative return per (session 1..10, hour-of-day) cell
    def heatmap(paths):
        cells = {}
        for ev_date, tk, pairs in paths:
            days = []
            for t, v in pairs:
                dd = t.date()
                if not days or days[-1] != dd:
                    days.append(dd)
                sess = len(days)                       # 1-based session index
                if sess > FWD_SESSIONS or v is None:
                    continue
                hh = t.strftime("%H:%M")
                slot = HRS.index(hh) if hh in HRS else min(range(len(HRS)), key=lambda j: abs(int(hh[:2]) * 60 + int(hh[3:]) - (int(HRS[j][:2]) * 60 + int(HRS[j][3:]))))
                cells.setdefault((sess, slot), []).append(v)
        grid = [[None] * len(HRS) for _ in range(FWD_SESSIONS)]
        for (s, sl), arr in cells.items():
            grid[s - 1][sl] = round(float(np.median(arr)), 2)
        return grid
    heat_abs, heat_rel = heatmap(paths_abs), heatmap(paths_rel)
    # win rates on 10-session-end
    def winrate(paths):
        ends = [v[-1][1] for _, _, v in paths if v and v[-1][1] is not None]
        return (round(sum(1 for x in ends if x > 0) / len(ends) * 100), round(float(np.median(ends)), 2)) if ends else (None, None)
    wa, ma = winrate(paths_abs); wr, mr = winrate(paths_rel)
    # per-name aggregation: each name's own win% / median forward return + pooled path
    def poolpairs(plist, band=True):
        if not plist:
            return None
        K = min(N_WIN, max(len(p) for p in plist))
        med, lo, hi = [], [], []
        for i in range(K):
            col = [p[i][1] for p in plist if i < len(p) and p[i][1] is not None]
            if not col:
                med.append(None); lo.append(None); hi.append(None); continue
            med.append(round(float(np.median(col)), 2))
            if band:
                lo.append(round(float(np.percentile(col, 25)), 2)); hi.append(round(float(np.percentile(col, 75)), 2))
        return {"med": med, "lo": lo, "hi": hi} if band else {"med": med}
    pa_by, pr_by = {}, {}
    for ev_date, tk, pairs in paths_abs:
        pa_by.setdefault(tk, []).append(pairs)
    for ev_date, tk, pairs in paths_rel:
        pr_by.setdefault(tk, []).append(pairs)
    byname = {}
    for e in events:
        byname.setdefault(e["tk"], []).append(e)
    names = []
    for tk, evs in byname.items():
        ea = [x["end_abs"] for x in evs if x["end_abs"] is not None]
        er = [x["end_rel"] for x in evs if x["end_rel"] is not None]
        names.append({
            "name": NICE.get(tk, tk), "tk": tk, "n": len(evs),
            "px": round(last_px.get(tk, 0), 2), "gap": round(float(np.median([x["gap"] for x in evs])), 2),
            "win_abs": (round(sum(1 for v in ea if v > 0) / len(ea) * 100) if ea else None),
            "med_abs": (round(float(np.median(ea)), 2) if ea else None),
            "p25_abs": (round(float(np.percentile(ea, 25)), 2) if ea else None),
            "p75_abs": (round(float(np.percentile(ea, 75)), 2) if ea else None),
            "win_rel": (round(sum(1 for v in er if v > 0) / len(er) * 100) if er else None),
            "med_rel": (round(float(np.median(er)), 2) if er else None),
            "path_abs": poolpairs(pa_by.get(tk), band=True),
            "path_rel": poolpairs(pr_by.get(tk), band=False),
            "last_gap": next((round(t["gap"], 2) for t in today if t.get("tk") == tk), None),
        })
    # rank best setup first by a shrunk win rate (add-2 smoothing toward 50% so a lone
    # n=1/100% name doesn't outrank a deep n=8/75% one), then median forward return
    def _shrunk(r):
        w, n = r["win_abs"], r["n"]
        if w is None:
            return -1.0
        return ((w / 100.0 * n) + 1.0) / (n + 2.0)
    names.sort(key=lambda x: (-_shrunk(x), -(x["med_abs"] if x["med_abs"] is not None else -999)))
    events.sort(key=lambda e: e["date"], reverse=True)
    return {
        "key": key, "label": GROUP_LBL[key], "regime": regime,
        "regime_lbl": pd.Timestamp(regime).strftime("%b %-d, %Y") if os.name != "nt" else pd.Timestamp(regime).strftime("%b %d, %Y"),
        "dir": direction, "thr": thr, "n_events": len(paths_abs), "n_names": len(names_hit), "n_universe": len(tks),
        "win_abs": wa, "med_abs_end": ma, "win_rel": wr, "med_rel_end": mr,
        "abs": A, "rel": R, "hrs": HRS, "heat_abs": heat_abs, "heat_rel": heat_rel,
        "names": names, "events": events[:40], "today": today,
        "asof": str(latest_session) if latest_session else "",
    }

if not LIVE:                                   # full build (nightly): 60m paths + stats for every group, both lenses
    groups = {k: build_group(k) for k in GROUPS}
    for k, g in groups.items():
        print(f"  {k:12s} n={g['n_events']:3d} ({g['n_names']}/{g['n_universe']} names) · "
              f"win_abs={g['win_abs']}% med_abs={g['med_abs_end']}% · win_rel={g['win_rel']}% med_rel={g['med_rel_end']}% · "
              f"today={len(g['today'])}")

    asof = max((g["asof"] for g in groups.values() if g["asof"]), default="")
    # standouts for the terminal Radar (names that genuinely beat their pool, live-flagged)
    standouts = make_standouts(groups)
    out = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "asof": asof,
           "fwd_sessions": FWD_SESSIONS, "bench": BENCH, "groups": groups, "standouts": standouts}
    (WEB / "data" / "gap_regime.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(f"Saved: {WEB/'data'/'gap_regime.json'}  ({(WEB/'data'/'gap_regime.json').stat().st_size:,} bytes)  asof {asof}")

# ══════════════ research page ══════════════
try:
    from export_dashboard import (_build_research_nav_html, _aq_chrome_header, _aq_chrome_footer, _fmt_stamp)
except Exception:
    _build_research_nav_html = lambda *a, **k: ""
    _aq_chrome_header = lambda *a, **k: ""
    _aq_chrome_footer = lambda *a, **k: ""
    _fmt_stamp = lambda: asof

TECH_KEYS = ["index", "tech_etf", "tech_name"]
ENER_KEYS = ["energy_etf", "energy_name", "energy_fut"]
TECH_KEYS_M = [k + MIRROR_SFX for k in TECH_KEYS]
ENER_KEYS_M = [k + MIRROR_SFX for k in ENER_KEYS]
GDATA = json.dumps(groups, separators=(",", ":"))

CSS = """
<style>
:root{--acc:#2C5468;--ink:#14212B;--mut:#63727E;--line:#DCE4E8;--card:#fff;--bg:#EEF2F4;
 --up:#1B7A43;--dn:#C0392B;--amb:#B4711E;--band:rgba(44,84,104,.10)}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums}
.wrap{max-width:1320px;margin:0 auto;padding:18px 20px 60px}
.intro{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 20px;margin:14px 0 14px;border-top:3px solid var(--acc)}
.intro h1{font-size:19px;margin:0 0 5px}
.intro p{font-size:12.5px;line-height:1.6;color:#33424E;margin:6px 0 0;max-width:1050px}
.today{display:flex;flex-wrap:wrap;gap:8px;align-items:center;background:#FBF6EC;border:1px solid #ECD9B4;border-radius:10px;padding:10px 14px;margin:0 0 16px;font-size:12.5px}
.today b{color:var(--amb)}
.tchip{font-size:11.5px;font-weight:700;background:#fff;border:1px solid #E4CFA0;border-radius:16px;padding:3px 10px;cursor:pointer;transition:border-color .1s,box-shadow .1s}
.tchip:hover{border-color:var(--acc);box-shadow:0 1px 5px rgba(44,84,104,.15)}
.tchip .g{color:var(--dn)} .tchip .gu{color:var(--up)}
.tclk{font-size:9px;color:var(--acc);font-weight:700;opacity:.6}
.tchip:hover .tclk{opacity:1}
.mtag{font-size:8.5px;font-weight:800;letter-spacing:.04em;text-transform:uppercase;color:#5A6B78;background:#E6EBEE;border-radius:8px;padding:1px 6px;margin-left:3px;vertical-align:middle}
.lens{display:flex;flex-wrap:wrap;gap:0;border:1px solid var(--line);border-radius:10px;overflow:hidden;margin:0 0 16px;background:#fff;width:fit-content;max-width:100%}
.lens button{font:inherit;font-size:12px;font-weight:700;padding:8px 16px;border:none;background:#fff;color:var(--mut);cursor:pointer;text-align:left;line-height:1.3}
.lens button small{display:block;font-size:10px;font-weight:600;opacity:.8}
.lens button.on{background:var(--acc);color:#fff}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media(max-width:1000px){.cols{grid-template-columns:1fr}}
.colhd{font-size:12px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--mut);margin:2px 2px 8px;display:flex;align-items:center;gap:8px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:0 0 16px}
.card.dn{border-left:3px solid var(--dn)} .card.up{border-left:3px solid var(--up)}
.chd{display:flex;align-items:baseline;gap:9px;flex-wrap:wrap;margin:0 0 3px}
.chd h3{font-size:15.5px;margin:0}
.pill{font-size:10px;font-weight:700;border-radius:20px;padding:2px 8px;letter-spacing:.02em}
.pReg{background:#EAF0F3;color:var(--acc)} .pThr{background:#F3E7E6;color:var(--dn)} .pThrU{background:#E7F1EA;color:var(--up)}
.sub{font-size:11px;color:var(--mut);margin:0 0 9px}
.stats{display:flex;flex-wrap:wrap;gap:14px;margin:0 0 10px}
.st .k{font-size:9.5px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--mut)}
.st .v{font-size:17px;font-weight:800;margin-top:1px}
.thin{font-size:10px;font-weight:700;color:var(--amb);background:#FBF1DD;border-radius:5px;padding:1px 6px;margin-left:5px}
.toggle{display:inline-flex;border:1px solid var(--line);border-radius:8px;overflow:hidden;margin:0 0 8px}
.toggle button{font:inherit;font-size:11px;font-weight:700;padding:4px 11px;border:none;background:#fff;color:var(--mut);cursor:pointer}
.toggle button.on{background:var(--acc);color:#fff}
.chart{width:100%;height:230px}
.hmwrap{overflow-x:auto;margin-top:10px}
table.hm{border-collapse:collapse;font-size:10px;width:100%}
table.hm th{color:var(--mut);font-weight:700;font-size:9px;padding:2px 4px;text-align:center;white-space:nowrap}
table.hm td{padding:0;text-align:center}
table.hm .rl{color:var(--mut);font-weight:700;font-size:9px;padding:2px 6px 2px 2px;text-align:right;white-space:nowrap}
table.hm .cell{width:30px;height:19px;font-size:9px;font-weight:700;border-radius:3px}
.nmhd{font-size:10px;font-weight:800;letter-spacing:.05em;text-transform:uppercase;color:var(--mut);margin:13px 0 5px}
.nmwrap{overflow-x:auto}
table.nmt{width:100%;border-collapse:collapse;font-size:11px}
table.nmt th{color:var(--mut);font-size:9px;font-weight:700;text-transform:uppercase;text-align:right;padding:3px 6px;border-bottom:1px solid var(--line);white-space:nowrap}
table.nmt th.l{text-align:left}
table.nmt td{text-align:right;padding:3px 6px;border-bottom:1px solid #F0F3F5;white-space:nowrap}
table.nmt td.l{text-align:left;font-weight:600}
table.nmt tr.beat td{background:#F0F7F2}
.bdg{font-size:8.5px;font-weight:800;color:#fff;background:var(--up);border-radius:9px;padding:1px 6px;margin-left:4px;letter-spacing:.02em}
.thn{font-size:9px;color:var(--mut);margin-left:4px}
.evtoggle{font-size:11px;color:var(--acc);cursor:pointer;font-weight:600;margin-top:9px;display:inline-block}
table.ev{width:100%;border-collapse:collapse;font-size:11px;margin-top:7px}
table.ev th{color:var(--mut);font-size:9px;font-weight:700;text-transform:uppercase;text-align:right;padding:3px 6px;border-bottom:1px solid var(--line)}
table.ev th.l{text-align:left} table.ev td{text-align:right;padding:3px 6px;border-bottom:1px solid #F0F3F5} table.ev td.l{text-align:left}
.pos{color:var(--up);font-weight:700} .neg{color:var(--dn);font-weight:700}
.note{font-size:11px;color:var(--mut);margin:14px 2px 0;line-height:1.55}
.empty{font-size:12px;color:var(--mut);font-style:italic;padding:20px 4px}
.clk{font-size:9.5px;color:var(--acc);font-weight:600;opacity:0;transition:opacity .1s}
table.nmt tr:hover .clk{opacity:1}
/* per-asset modal */
.gov{display:none;position:fixed;inset:0;background:rgba(20,33,43,.55);z-index:200;align-items:flex-start;justify-content:center;padding:34px 16px;overflow:auto}
.gbox{background:#fff;border-radius:14px;max-width:680px;width:100%;box-shadow:0 20px 60px rgba(0,0,0,.3);overflow:hidden;border-top:3px solid var(--acc)}
.ghd{padding:14px 20px;border-bottom:1px solid var(--line);display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.ghd .eyebrow{font-size:10px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--acc)}
.ghd h3{margin:1px 0 0;font-size:20px}
.ghd .x{margin-left:auto;cursor:pointer;font-size:22px;color:var(--mut);border:none;background:none}
.gbody{padding:14px 20px 20px}
.gchart{width:100%;height:260px;margin-bottom:6px}
.brf h4{margin:14px 0 5px;font-size:10.5px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--acc)}
.brf p{font-size:13px;line-height:1.55;margin:0;color:#28313E}
.brf .trade{background:#F3F7F7;border:1px solid #D5E5E6;border-left:4px solid var(--acc);border-radius:0 9px 9px 0;padding:11px 14px;margin-top:4px}
.brf .trade .nm{font-size:14.5px;font-weight:800;color:var(--acc);margin-bottom:2px}
.brf .cav{font-size:11.5px;color:var(--mut);margin-top:11px;border-top:1px solid var(--line);padding-top:8px;line-height:1.5}
</style>
"""

JS = r"""
<script>
const G=__GDATA__, HRS=%HRS%, G_FWD=%FWD%;
const UP='#1B7A43',DN='#C0392B',ACC='#2C5468';
function fnum(v,dp){return v==null?'—':(v>=0?'+':'')+v.toFixed(dp==null?1:dp);}
function heatColor(v,cap){if(v==null)return '#F3F5F6';
  const t=Math.max(-1,Math.min(1,v/cap));
  if(t>=0){const a=t;return 'rgba(27,122,67,'+(0.12+0.72*a).toFixed(3)+')';}
  const a=-t;return 'rgba(192,57,43,'+(0.12+0.72*a).toFixed(3)+')';}
function sessLines(K){const sh=[],an=[];for(let s=1;s<=Math.ceil(K/HRS.length);s++){const x=s*HRS.length-0.5;
  if(x<K){sh.push({type:'line',x0:x,x1:x,y0:0,y1:1,yref:'paper',line:{color:'#E2E8EB',width:1}});}
  an.push({x:(s-1)*HRS.length+HRS.length/2-0.5,y:1,yref:'paper',yanchor:'bottom',text:'S'+s,showarrow:false,font:{size:8,color:'#9AA7B0'}});}
  return {sh:sh,an:an};}
function drawChart(id,g,mode){
  const A=g.abs,R=g.rel,hasR=R&&R.n&&R.med.some(v=>v!=null);
  const prim=(mode==='rel'&&hasR)?R:A, K=prim.med.length, x=Array.from({length:K},(_,i)=>i);
  const band={x:x.concat(x.slice().reverse()),y:prim.p75.concat(prim.p25.slice().reverse()),fill:'toself',
    fillcolor:'rgba(44,84,104,0.10)',line:{width:0},hoverinfo:'skip',showlegend:false};
  const medln={x:x,y:prim.med,mode:'lines',line:{width:2.6,color:ACC},name:(mode==='rel'?'median (vs QQQ)':'median'),
    hovertemplate:'win %{x}: %{y:+.2f}%<extra></extra>'};
  const data=[band,medln];
  if(mode==='abs'&&hasR){data.push({x:x,y:R.med.slice(0,K),mode:'lines',line:{width:1.4,color:'#B4711E',dash:'dot'},name:'vs QQQ',hovertemplate:'rel %{x}: %{y:+.2f}%<extra></extra>'});}
  const sl=sessLines(K);
  Plotly.newPlot(id,data,{margin:{l:40,r:8,t:12,b:20},font:{size:11,family:'-apple-system,Segoe UI,sans-serif'},
    shapes:sl.sh.concat([{type:'line',x0:0,x1:K-1,y0:0,y1:0,line:{color:'#C4D0D6',width:1,dash:'dot'}}]),annotations:sl.an,
    xaxis:{showticklabels:false,gridcolor:'#EEF2F4',zeroline:false,range:[0,K-1]},
    yaxis:{ticksuffix:'%',gridcolor:'#EEF2F4',zeroline:false,tickfont:{size:9}},
    showlegend:true,legend:{orientation:'h',x:0,y:-0.04,font:{size:9}},paper_bgcolor:'#fff',plot_bgcolor:'#fff'},
    {displayModeBar:false,responsive:true});
}
function drawHeat(id,g,mode){
  const H=(mode==='rel'&&g.heat_rel&&g.heat_rel.flat().some(v=>v!=null))?g.heat_rel:g.heat_abs;
  let cap=0.5; H.forEach(r=>r.forEach(v=>{if(v!=null)cap=Math.max(cap,Math.abs(v));}));
  let html='<table class="hm"><tr><th></th>'+HRS.map(h=>'<th>'+h+'</th>').join('')+'</tr>';
  for(let s=0;s<H.length;s++){html+='<tr><td class="rl">S'+(s+1)+'</td>'+
    H[s].map(v=>'<td><div class="cell" style="background:'+heatColor(v,cap)+'" title="'+(v==null?'':fnum(v,2)+'%')+'">'+(v==null?'':(Math.abs(v)>=0.05?fnum(v,1):''))+'</div></td>').join('')+'</tr>';}
  html+='</table>';document.getElementById(id).innerHTML=html;
}
function nameTable(k,g){
  if(!g.names||!g.names.length)return '<div class="empty">No per-name events.</div>';
  const gw=g.win_abs;
  let h='<table class="nmt"><tr><th class="l">Name</th><th>n</th><th>Gap</th><th>Win%</th><th>Med 10-sess</th><th>vs QQQ</th></tr>';
  g.names.forEach(r=>{
    const beat=(r.win_abs!=null&&gw!=null&&r.win_abs>gw&&r.win_abs>=50&&(r.med_abs||0)>=0);
    const thin=r.n<3;
    h+='<tr'+(beat?' class="beat"':'')+' onclick="openName(\''+k+'\',\''+r.tk+'\')" style="cursor:pointer"><td class="l">'+r.name+
      (beat?' <span class="bdg">beats pool</span>':'')+(thin?' <span class="thn">n'+r.n+'</span>':'')+' <span class="clk">chart ›</span></td>'+
      '<td>'+r.n+'</td>'+
      '<td class="'+(r.gap>=0?'pos':'neg')+'">'+fnum(r.gap,1)+'%</td>'+
      '<td class="'+((r.win_abs||0)>=50?'pos':'neg')+'"><b>'+(r.win_abs==null?'—':r.win_abs+'%')+'</b></td>'+
      '<td class="'+((r.med_abs||0)>=0?'pos':'neg')+'">'+(r.med_abs==null?'—':fnum(r.med_abs,1)+'%')+'</td>'+
      '<td class="'+(r.med_rel==null?'':((r.med_rel||0)>=0?'pos':'neg'))+'">'+(r.med_rel==null?'—':fnum(r.med_rel,1)+'%')+'</td></tr>';
  });
  return h+'</table>';
}
function evTable(g){
  if(!g.events||!g.events.length)return '<div class="empty">No events in this regime window.</div>';
  let h='<table class="ev"><tr><th class="l">Name</th><th>Date</th><th>Gap</th><th>10-sess</th><th>vs QQQ</th></tr>';
  g.events.forEach(e=>{h+='<tr><td class="l">'+e.name+'</td><td>'+e.date+'</td>'+
    '<td class="'+(e.gap>=0?'pos':'neg')+'">'+fnum(e.gap,1)+'%</td>'+
    '<td class="'+(e.end_abs>=0?'pos':'neg')+'">'+fnum(e.end_abs,1)+'%</td>'+
    '<td class="'+(e.end_rel==null?'':(e.end_rel>=0?'pos':'neg'))+'">'+(e.end_rel==null?'—':fnum(e.end_rel,1)+'%')+'</td></tr>';});
  return h+'</table>';
}
const MODE={};
function setMode(k,m){MODE[k]=m;const g=G[k];drawChart('ch_'+k,g,m);drawHeat('hm_'+k,g,m);
  document.querySelectorAll('#tg_'+k+' button').forEach(b=>b.classList.toggle('on',b.dataset.m===m));}
function toggleEv(k){const el=document.getElementById('ev_'+k);el.hidden=!el.hidden;
  document.getElementById('evl_'+k).textContent=(el.hidden?'▸ show':'▾ hide')+' the '+(G[k].events.length)+' events';}
function renderGroup(k){
  const g=G[k];if(!g.n_events){document.getElementById('ch_'+k).innerHTML='<div class="empty">No qualifying gap events in this regime window.</div>';return;}
  const dflt='abs';MODE[k]=dflt;   // absolute is the landing view; vs-QQQ is a click
  drawChart('ch_'+k,g,dflt);drawHeat('hm_'+k,g,dflt);
  document.getElementById('nm_'+k).innerHTML=nameTable(k,g);
  document.getElementById('ev_'+k).innerHTML=evTable(g);
  document.querySelectorAll('#tg_'+k+' button').forEach(b=>b.classList.toggle('on',b.dataset.m===dflt));
}
/* ── per-asset modal: clean chart + trading research brief ── */
let GMODE='rel', GCUR=null;
function drawNameChart(id,r,mode){
  const useR=(mode==='rel'&&r.path_rel&&r.path_rel.med&&r.path_rel.med.some(v=>v!=null));
  const P=useR?r.path_rel:r.path_abs; if(!P||!P.med){document.getElementById(id).innerHTML='<div class="empty">No path.</div>';return;}
  const K=P.med.length, x=Array.from({length:K},(_,i)=>i), data=[];
  if(!useR&&r.path_abs.lo){data.push({x:x.concat(x.slice().reverse()),y:r.path_abs.hi.concat(r.path_abs.lo.slice().reverse()),fill:'toself',fillcolor:'rgba(44,84,104,0.10)',line:{width:0},hoverinfo:'skip',showlegend:false});}
  data.push({x:x,y:P.med,mode:'lines',line:{width:2.8,color:ACC},name:useR?'median vs QQQ':'median',hovertemplate:'win %{x}: %{y:+.2f}%<extra></extra>'});
  if(!useR&&r.path_rel&&r.path_rel.med&&r.path_rel.med.some(v=>v!=null)){data.push({x:x,y:r.path_rel.med.slice(0,K),mode:'lines',line:{width:1.5,color:'#B4711E',dash:'dot'},name:'vs QQQ',hovertemplate:'rel %{x}: %{y:+.2f}%<extra></extra>'});}
  const sl=sessLines(K);
  Plotly.newPlot(id,data,{margin:{l:42,r:10,t:14,b:20},font:{size:11,family:'-apple-system,Segoe UI,sans-serif'},
    shapes:sl.sh.concat([{type:'line',x0:0,x1:K-1,y0:0,y1:0,line:{color:'#C4D0D6',width:1,dash:'dot'}}]),annotations:sl.an,
    xaxis:{showticklabels:false,gridcolor:'#EEF2F4',zeroline:false,range:[0,K-1]},
    yaxis:{ticksuffix:'%',gridcolor:'#EEF2F4',zeroline:false,tickfont:{size:9}},
    showlegend:true,legend:{orientation:'h',x:0,y:-0.05,font:{size:9}},paper_bgcolor:'#fff',plot_bgcolor:'#fff'},
    {displayModeBar:false,responsive:true});
}
function px(v){return v>=100?v.toFixed(0):v.toFixed(2);}
function tradeFor(r,g){
  const up=g.dir==='up', p=r.px||0, em=Math.abs(r.med_abs||0);
  const good=(r.win_abs>=55&&(r.med_abs||0)>0), bad=(r.win_abs<=45&&(r.med_abs||0)<0);
  const upl=v=>px(p*(1+v/100)), dnl=v=>px(p*(1-v/100));
  if(!up){ // gap DOWN — testing the bounce
    if(good&&em>=5) return {dir:'LONG · buy the gap',nm:'Long calls / ATM call spread',
      dt:`Buy near spot (~$${px(p)}); if paying for convexity, a call spread to ~$${upl(em)} caps cost at the median snap-back.`,
      wy:`A -${Math.abs(g.thr)}% gap in ${r.name} has bounced ${r.win_abs}% of the time for a +${em}% median — a genuine dip-buy, better than the ${g.win_abs}% pool.`};
    if(good) return {dir:'LONG · buy the gap',nm:'Bull put spread / long stock',
      dt:`Sell the $${dnl(3)} put vs the $${dnl(7)} put, or just get long near $${px(p)} with a stop under the gap low.`,
      wy:`${r.win_abs}% bounce with a modest +${em}% median — collect the reversion, defined risk.`};
    if(bad) return {dir:'SHORT / stand aside',nm:'Bear call spread / long puts (or no trade)',
      dt:`The gap keeps bleeding — press with a $${upl(3)}/$${upl(7)} bear call, or buy puts; do NOT buy the dip.`,
      wy:`${r.name} only bounces ${r.win_abs}% and the median is ${r.med_abs}% — the -${Math.abs(g.thr)}% gap is a continuation-lower tell, not a reversal.`};
    return {dir:'NEUTRAL · wait',nm:'No edge — stand aside',dt:`Coin-flip bounce (${r.win_abs}%); wait for a cleaner name or an intraday reclaim.`,
      wy:`Neither a reliable bounce nor a clean bleed — the pool median is ${g.med_abs_end}%.`};
  } else { // gap UP — testing continuation
    if(good) return {dir:'LONG · ride it',nm:'Long stock / call spread',
      dt:`Get long near $${px(p)}; a call spread to ~$${upl(Math.max(3,em))} rides the drift with defined risk.`,
      wy:`A +${Math.abs(g.thr)}% gap in ${r.name} has kept rising ${r.win_abs}% of the time for a +${em}% median — momentum, not exhaustion.`};
    return {dir:'FADE risk · caution',nm:'Trim / bear call spread',
      dt:`The pop tends to fade — trim longs into it or sell a $${upl(3)}/$${upl(7)} call spread.`,
      wy:`${r.name} only follows through ${r.win_abs}% of the time (median ${r.med_abs}%) — the gap up is closer to exhaustion than trend.`};
  }
}
function briefHtml(r,g){
  const up=g.dir==='up', beat=(r.win_abs>g.win_abs&&r.win_abs>=50&&(r.med_abs||0)>=0);
  const t=tradeFor(r,g);
  const rel=(r.med_rel!=null)?` Versus QQQ over the same window it ran <b>${fnum(r.med_rel)}%</b> (${r.win_rel}% of events beat the index).`:'';
  const live=(r.last_gap!=null)?`<div style="background:#FBF6EC;border:1px solid #ECD9B4;border-radius:8px;padding:8px 12px;margin-bottom:10px;font-size:12px"><b style="color:#B4711E">Live today</b> — ${r.name} gapped <b>${fnum(r.last_gap)}%</b>, into its trigger. This setup is armed now.</div>`:'';
  const thin=(r.n<5)?` <b>Small sample</b> (n=${r.n}) — read it as directional, not precise.`:'';
  return `${live}<div class="brf">
    <h4>Why it registers</h4>
    <p><b>${r.name}</b> gaps <b>${up?'up ≥ +':'down ≤ '}${Math.abs(g.thr)}%</b> ${up?'':''} within the <b>${g.label}</b> group, measured since <b>${g.regime_lbl}</b>. In <b>${r.n}</b> prior instances the forward path over the next ${G_FWD} sessions ran the trade's way <b>${r.win_abs}%</b> of the time with a <b>${fnum(r.med_abs)}%</b> median${beat?` — <b>better than the ${g.win_abs}% pooled</b> read`:` (pool: ${g.win_abs}%)`}.</p>
    <h4>The evidence</h4>
    <p>Median forward return <b>${fnum(r.med_abs)}%</b>, win <b>${r.win_abs}%</b> (n=${r.n}). Middle-half of outcomes <b>${fnum(r.p25_abs)}%</b> to <b>${fnum(r.p75_abs)}%</b>.${rel} The chart above pools this name's own gap events; the band is p25–p75.</p>
    <h4>The trade</h4>
    <div class="trade"><div class="nm">${t.dir}</div><div style="font-size:12.5px;margin:2px 0 4px;color:#28313E">${t.nm} — ${t.dt}</div><div style="font-size:11.5px;color:var(--mut);font-style:italic">${t.wy}</div></div>
    <div class="cav">Gap = open ÷ prior close − 1; forward path from the gap-day open, RTH 60-min bars. Odds are this name's own history inside the ${g.regime_lbl} regime — not a promise.${thin} Educational research, not advice.</div>
  </div>`;
}
function openName(k,tk){
  const g=G[k]; const r=(g.names||[]).find(x=>x.tk===tk); if(!r)return; GCUR={k:k,tk:tk};
  const hasRel=(r.path_rel&&r.path_rel.med&&r.path_rel.med.some(v=>v!=null)); GMODE='abs';   // absolute first
  document.getElementById('gT').textContent=r.name+' · '+(g.dir==='up'?'+':'')+r.gap+'% gap';
  document.getElementById('gtag').textContent=g.label+' · since '+g.regime_lbl;
  document.getElementById('gtgwrap').innerHTML=hasRel
    ? '<div class="toggle" id="gtg"><button data-m="abs" class="on" onclick="setGMode(\'abs\')">absolute</button><button data-m="rel" onclick="setGMode(\'rel\')">vs QQQ</button></div>' : '';
  document.getElementById('gbrief').innerHTML=briefHtml(r,g);
  document.getElementById('gov').style.display='flex';
  drawNameChart('gchart',r,GMODE);
}
function setGMode(m){GMODE=m;if(!GCUR)return;const g=G[GCUR.k],r=g.names.find(x=>x.tk===GCUR.tk);
  document.querySelectorAll('#gtg button').forEach(b=>b.classList.toggle('on',b.dataset.m===m));drawNameChart('gchart',r,m);}
function closeName(e){if(e&&e.target!==document.getElementById('gov')&&e.type==='click')return;document.getElementById('gov').style.display='none';}
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeName();});
/* ── lens switch: tested vs mirror. Charts render lazily the first time a lens is shown
   (Plotly sizes to zero inside a hidden container), then just resize on later switches. */
const LENS_DONE={};
function lensKeys(l){return Object.keys(G).filter(k=>(l==='mirror')===k.endsWith('_m'));}
function setLens(l){
  ['tested','mirror'].forEach(x=>{document.getElementById('lens_'+x).hidden=(x!==l);});
  document.querySelectorAll('#lens button').forEach(b=>b.classList.toggle('on',b.dataset.l===l));
  if(!LENS_DONE[l]){lensKeys(l).forEach(renderGroup);LENS_DONE[l]=true;}
  else{document.querySelectorAll('#lens_'+l+' .chart').forEach(el=>{if(el.data)Plotly.Plots.resize(el);});}
}
window.addEventListener('load',function(){
  const m=(location.hash||'').match(/^#g_([a-z_]+)_(.+)$/);
  const want=(m&&G[m[1]]&&m[1].endsWith('_m'))?'mirror':'tested';
  setLens(want);
  if(m&&G[m[1]])openName(m[1],decodeURIComponent(m[2]));});
</script>
"""

def _card(k):
    g = groups[k]
    up = g["dir"] == "up"
    thr_cls = "pThrU" if up else "pThr"
    thr_txt = f"gap {'≥ +' if up else '≤ '}{abs(g['thr']) if up else g['thr']}%"
    thin = '<span class="thin">thin n&lt;5</span>' if 0 < g["n_events"] < 5 else ""
    winlbl = "bounced" if not up else "kept rising"
    wv = g["win_abs"]; wc = "pos" if (wv or 0) >= 50 else "neg"
    mv = g["med_abs_end"]; mc = "pos" if (mv or 0) >= 0 else "neg"
    rv = g["med_rel_end"]
    rel_stat = (f'<div class="st"><div class="k">Median vs QQQ</div><div class="v {"pos" if (rv or 0)>=0 else "neg"}">'
                f'{("+" if (rv or 0)>=0 else "")}{rv}%</div></div>') if rv is not None else ""
    hasrel = g["win_rel"] is not None
    tg = (f'<div class="toggle" id="tg_{k}"><button data-m="abs" onclick="setMode(\'{k}\',\'abs\')">absolute</button>'
          f'<button data-m="rel" onclick="setMode(\'{k}\',\'rel\')">vs QQQ</button></div>') if hasrel else \
         f'<div class="toggle" id="tg_{k}"><button data-m="abs" class="on" onclick="setMode(\'{k}\',\'abs\')">absolute</button></div>'
    return f"""
    <div class="card {'up' if up else 'dn'}">
      <div class="chd"><h3>{g['label']}</h3>
        <span class="pill pReg">since {g['regime_lbl']}</span>
        <span class="pill {thr_cls}">{thr_txt}</span></div>
      <div class="sub">{g['n_events']} gap events across {g['n_names']}/{g['n_universe']} names · forward path over {FWD_SESSIONS} sessions{thin}</div>
      <div class="stats">
        <div class="st"><div class="k">{winlbl} (10-sess)</div><div class="v {wc}">{wv}%</div></div>
        <div class="st"><div class="k">Median 10-sess</div><div class="v {mc}">{'+' if (mv or 0)>=0 else ''}{mv}%</div></div>
        {rel_stat}
      </div>
      {tg}
      <div class="chart" id="ch_{k}"></div>
      <div class="hmwrap" id="hm_{k}"></div>
      <div class="nmhd">Per-name setups · best probability first</div>
      <div class="nmwrap" id="nm_{k}"></div>
      <span class="evtoggle" id="evl_{k}" onclick="toggleEv('{k}')">▸ show the {g['n_events']} individual events</span>
      <div id="ev_{k}" hidden></div>
    </div>"""

today_all = [(k, t) for k in GROUPS for t in groups[k]["today"]]    # tested first (dict order), then mirror
if today_all:
    chips = " ".join(
        f'<span class="tchip" onclick="{"setLens(&quot;mirror&quot;);" if lens_of(k)=="mirror" else ""}openName(\'{k}\',\'{t["tk"]}\')">{t["name"]} '
        f'<span class="{"gu" if t["gap"]>=0 else "g"}">{"+" if t["gap"]>=0 else ""}{t["gap"]}%</span>'
        f'{" <span class=&quot;mtag&quot;>mirror</span>" if lens_of(k)=="mirror" else ""} '
        f'<span class="tclk">brief ›</span></span>' for k, t in today_all)
    n_t = sum(1 for k, _ in today_all if lens_of(k) == "tested"); n_m = len(today_all) - n_t
    today_html = (f'<div class="today"><b>Live triggers · {asof}</b> — {n_t} in the tested direction, {n_m} in the mirror · '
                  f'click any name for its chart &amp; trade brief: {chips}</div>')
else:
    today_html = f'<div class="today"><b>Live triggers · {asof}</b> — no names have gapped into a threshold <b>today</b> in either lens (lights up at/after the 9:30 open as the tape prints).</div>'

tech_cards = "".join(_card(k) for k in TECH_KEYS)
ener_cards = "".join(_card(k) for k in ENER_KEYS)
tech_cards_m = "".join(_card(k) for k in TECH_KEYS_M)
ener_cards_m = "".join(_card(k) for k in ENER_KEYS_M)

body = f"""
{_aq_chrome_header("Gap-Open Regime Study", f"Forward intraday paths after significant gap opens, by group &amp; regime · {_fmt_stamp()}")}
{_build_research_nav_html("ANALYTICS", "🕳 Gap-Open Regime")}
{CSS}
<div class="wrap">
  <div class="intro">
    <h1>What happens after a significant gap — hour by hour, over the next 10 sessions</h1>
    <p>The backdrop: oil and a growth-slowdown note gapped the index lower, semis &amp; memory much more, and a bid ran into energy &amp; refiners. This study pools every <b>gap open</b> (open vs prior close) that clears a group's threshold, then chains the <b>cumulative forward return in 60-minute windows across the next {FWD_SESSIONS} sessions</b>. Each group reads inside its own regime — <b>semi / AI / index since Oct 1 2025</b>, <b>energy since Mar 1 2026</b>. The landing line is absolute; toggle to <b>relative to {BENCH}</b> (name minus the index backdrop). The heatmap is the median cumulative return at each session × time-of-day cell. <b>Tested direction:</b> down-gaps (index −1.25% · tech ETFs −3% · tech names −5%) test the bounce; up-gaps (energy +3%) test the continuation. <b>Mirror lens:</b> the same universes and regimes with the thresholds flipped — tech / index gapping <i>up</i> (+1.25 / +3 / +5%) tests continuation, energy gapping <i>down</i> (−3%) tests the bounce — so a morning like Sep 16 (semis up into strength, energy down after the run) gets a forward-path read too.</p>
  </div>
  {today_html}
  <div class="lens" id="lens">
    <button data-l="tested" class="on" onclick="setLens('tested')">Tested direction<small>tech / index gap DOWN · energy gap UP — the Sep 14 backdrop</small></button>
    <button data-l="mirror" onclick="setLens('mirror')">Mirror lens<small>tech / index gap UP · energy gap DOWN — same regimes, thresholds flipped</small></button>
  </div>
  <div id="lens_tested">
  <div class="cols">
    <div><div class="colhd"><span style="color:var(--dn)">▼</span> Gap-down · semi / AI / index · since Oct 1 2025</div>{tech_cards}</div>
    <div><div class="colhd"><span style="color:var(--up)">▲</span> Gap-up · energy · since Mar 1 2026</div>{ener_cards}</div>
  </div>
  </div>
  <div id="lens_mirror" hidden>
  <div class="cols">
    <div><div class="colhd"><span style="color:var(--up)">▲</span> Gap-up · semi / AI / index · since Oct 1 2025 <span class="mtag">mirror</span></div>{tech_cards_m}</div>
    <div><div class="colhd"><span style="color:var(--dn)">▼</span> Gap-down · energy · since Mar 1 2026 <span class="mtag">mirror</span></div>{ener_cards_m}</div>
  </div>
  </div>
  <div class="gov" id="gov" onclick="closeName(event)">
    <div class="gbox" onclick="event.stopPropagation()">
      <div class="ghd"><div><div class="eyebrow">Alpha Query · Gap forward-return study</div>
        <h3 id="gT">—</h3><div style="font-size:11.5px;color:var(--mut)" id="gtag"></div></div>
        <span id="gtgwrap"></span><button class="x" onclick="closeName()">×</button></div>
      <div class="gbody"><div class="gchart" id="gchart"></div><div id="gbrief"></div></div>
    </div>
  </div>
  <div class="note"><b>Method.</b> Gap = open ÷ prior close − 1. For each qualifying event, cumulative return is measured from the event-day open at each regular-hours 60-minute bar (09:30–15:30 ET, ~7 per session) over the next {FWD_SESSIONS} sessions; futures are restricted to the same RTH window so they align with the index. Paths are pooled by window index; the band is p25–p75. Relative = the name's path minus {BENCH}'s over the same clock. Energy futures are outright (CL/RB/HO/BZ) — calendar spreads are a follow-up. Small samples (n&lt;5) are flagged; read them as directional, not precise. Educational research, not advice.</div>
</div>
{_aq_chrome_footer(f"Gap-Open Regime Study · {_fmt_stamp()} · pooled across {sum(g['n_events'] for g in groups.values())} gap events")}
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
{JS.replace("__GDATA__", GDATA).replace("%HRS%", json.dumps(["09:30","10:30","11:30","12:30","13:30","14:30","15:30"])).replace("%FWD%", str(FWD_SESSIONS))}
"""
html = ("<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Gap-Open Regime Study — Alpha Query</title></head><body>" + body + "</body></html>")
(WEB / "gap_regime.html").write_text(html, encoding="utf-8")
print(f"Saved: {WEB/'gap_regime.html'}  ({len(html):,} bytes)")
