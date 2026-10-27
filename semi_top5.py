"""
semi_top5.py - forward returns after a TOP-5 DAY in the semis + memory stocks (Brad, 2026-09-21).
  -> web/semi_top5.html (TESTING nav) + web/data/semi_top5.json + the nightly bucket web/data/dt_ideas_top5.json.

EVENT (point-in-time, no look-ahead): day t's return ranks among the 5 largest daily returns of that stock's trailing 252 sessions
(the window ends at t, so each day is judged only against the year BEFORE it). Applied day by day, so a stock collects roughly 5 new
qualifying days a year - more in a strong run, because a day counts if it was top-5 AT THE TIME.

TWO ANCHORS ONLY (Brad: "the current environment ... and AI start (April 1 2023) as the 2 anchors only ... default to ... July 1 2025"):
   cur  = Current environment - events and base rates since 2025-07-01   (the DEFAULT view)
   ai   = AI era              - events and base rates since 2023-04-01
Nothing before Apr 2023 enters any statistic. Every base rate is measured over the SAME window as its events.
Forward returns from the event close at 1/5/10/21 sessions and the full 0-21 session path.

BUCKET (feeds the Testing Hub + Testing 15): stocks whose LAST session printed a top-5 day. Fixed 10-session horizon (no horizon shopping).
Estimator = adaptive blend of the current environment with the AI-era history (regime_blend.blend on AI-era events, regime = 2025-07-01,
lambda = n_cur/(n_cur+10)); the base is blended at the SAME lambda (like-for-like). Listed only if win >= 50%, win > its own blended base,
median > +0.3%.
"""
import json, sys, warnings
from pathlib import Path
from datetime import datetime
import numpy as np, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
warnings.filterwarnings("ignore"); sys.stdout.reconfigure(encoding="ascii", errors="replace")
D = Path(__file__).parent; WEB = D / "web"; sys.path.insert(0, str(D))
from regime_blend import blend
try:
    from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer, _fmt_stamp
except Exception:
    _build_research_nav_html = lambda *a, **k: ""; _aq_chrome_header = lambda *a, **k: ""; _aq_chrome_footer = lambda *a, **k: ""; _fmt_stamp = lambda: datetime.now().strftime("%b %d, %Y")
SEMI = ["ADI", "ALAB", "AMAT", "AMD", "AMKR", "ARM", "ASML", "AVGO", "COHR", "CRDO", "ENTG", "GFS", "INTC", "KLAC", "LITE", "LRCX", "LSCC", "MCHP",
        "MPWR", "MRVL", "NVDA", "NXPI", "ON", "ONTO", "QCOM", "QRVO", "RMBS", "SMCI", "SWKS", "TER", "TSM", "TXN"]
MEM = ["MU", "NTAP", "PSTG", "SNDK", "STX", "WDC"]
ANCH = [("cur", "2025-07-01", "Current environment", "since Jul 1 2025"), ("ai", "2023-04-01", "AI era", "since Apr 1 2023")]
DEFAULT = "cur"; A = {k: s for k, s, _, _ in ANCH}
H = [1, 5, 10, 21]; WIN, TOPK, START, PATH, BH = 252, 5, "2022-01-01", 21, 10     # START: a full trailing year before the AI anchor

px = yf.download(SEMI + MEM, start=START, auto_adjust=True, progress=False, threads=True)["Close"]
# Yahoo sometimes serves the LAST session's daily bar blank after the close (2026-09-21: every name NaN at 20:00 while the 1-min data had it).
# A blank last row would silently drop today's top-5 prints. Fill it from (1) IBKR's official daily close when the gateway is up
# (verified = Twelve Data's official close to the cent), else (2) the last regular-session 1-min close from Yahoo.
_lr = px.index[-1]; _miss = [t for t in px.columns if pd.isna(px.at[_lr, t])]
if _miss:
    _src = {}
    try:
        import ib_fetch
        from ib_async import Stock
        if ib_fetch.port_open():
            _ib, _ = ib_fetch.connect(None)
            try:
                for t in _miss:
                    try:
                        _c = Stock(t, "SMART", "USD"); _ib.qualifyContracts(_c)
                        _b = _ib.reqHistoricalData(_c, endDateTime="", durationStr="3 D", barSizeSetting="1 day", whatToShow="TRADES", useRTH=True, formatDate=1)
                        if _b and str(_b[-1].date)[:10] == _lr.strftime("%Y-%m-%d"): px.at[_lr, t] = float(_b[-1].close); _src[t] = "IBKR"
                    except Exception: pass
            finally:
                _ib.disconnect()
    except Exception as _e:
        print("IBKR fill skipped:", str(_e)[:70])
    _left = [t for t in _miss if t not in _src]
    if _left:
        try:
            _m1 = yf.download(_left, period="1d", interval="1m", auto_adjust=True, prepost=False, progress=False)["Close"]
            if isinstance(_m1, pd.Series): _m1 = _m1.to_frame(_left[0])
            _m1.index = _m1.index.tz_convert("America/New_York"); _m1 = _m1[_m1.index.strftime("%H:%M") < "16:00"]
            if len(_m1) and _m1.index[-1].date() == _lr.date():
                _last = _m1.ffill().iloc[-1]
                for t in _left:
                    if t in _last.index and pd.notna(_last[t]): px.at[_lr, t] = float(_last[t]); _src[t] = "yahoo-1m"
        except Exception as _e:
            print("1-min fill skipped:", str(_e)[:70])
    print(f"blank last session {_lr.date()}: filled {sum(1 for v in _src.values() if v == 'IBKR')} from IBKR, {sum(1 for v in _src.values() if v != 'IBKR')} from Yahoo 1-min, {len(_miss) - len(_src)} still blank")
last_day = px.dropna(how="all").index[-1]
def pstats(mat):
    if not len(mat): return None
    a = np.array(mat, dtype=float)
    return {"med": [round(float(x), 2) for x in np.nanmedian(a, 0)], "p25": [round(float(x), 2) for x in np.nanpercentile(a, 25, 0)], "p75": [round(float(x), 2) for x in np.nanpercentile(a, 75, 0)]}
rows, ev_all, today_hits, charts, ideas = [], [], [], {}, []
POOL = {k: [] for k in A}; BASEP = {k: {h: [] for h in range(1, PATH + 1)} for k in A}
SHIFT_EV = []; SHIFT_BASE = {}      # regime shift watch: every AI-era top-5 day scored BOTH ways + the same-window base
for tk in SEMI + MEM:
    if tk not in px.columns: continue
    c = px[tk].dropna()
    if len(c) < WIN + 30: continue
    r = c.pct_change(); v = c.values; ix = c.index; pos = {t: i for i, t in enumerate(ix)}
    thr = r.rolling(WIN).apply(lambda w: np.sort(w[~np.isnan(w)])[-TOPK] if (~np.isnan(w)).sum() >= TOPK else np.nan, raw=True)
    ev = (r >= thr) & (r > 0) & thr.notna()
    idx = [t for t in ev[ev].index if t.strftime("%Y-%m-%d") >= A["ai"]]
    fw = {h: (c.shift(-h) / c - 1) * 100 for h in H}
    ch = {"ev": [[t.strftime("%Y-%m-%d"), round(float(r.loc[t]) * 100, 1), (round(float(fw[BH].loc[t]), 2) if pd.notna(fw[BH].loc[t]) else None)] for t in idx][-30:]}
    for k, s0 in A.items():
        paths = [[(v[pos[t] + j] / v[pos[t]] - 1) * 100 for j in range(PATH + 1)] for t in idx if t.strftime("%Y-%m-%d") >= s0 and pos[t] + PATH < len(v)]
        POOL[k] += paths
        bp = [0.0]
        for j in range(1, PATH + 1):
            f = ((c.shift(-j) / c - 1) * 100).dropna(); f = f[f.index >= s0]; bp.append(round(float(f.median()), 2)); BASEP[k][j].append(f.values)
        ch[k] = pstats(paths); ch["n_" + k] = len(paths); ch["base_" + k] = bp
    charts[tk] = ch
    for t in idx:                                                   # buy-the-SPIKE vs buy-the-DIP, per event, with the date each outcome was KNOWN
        i = pos[t]
        sp = ((v[i + 10] / v[i] - 1) * 100, ix[i + 10]) if i + 10 < len(v) else (None, None)
        took = i + 5 < len(v) and v[i + 5] < v[i]
        dp = ((v[i + 21] / v[i + 5] - 1) * 100, ix[i + 21]) if (took and i + 21 < len(v)) else (None, None)
        SHIFT_EV.append({"tk": tk, "d": t, "spike": sp[0], "spike_known": sp[1], "dip": dp[0], "dip_known": dp[1]})
    for i in range(len(v) - 16):                                    # same-window base: any day, hold 10 (spike) and hold 16 (dip)
        t = ix[i]
        if t < pd.Timestamp(A["ai"]): continue
        z = SHIFT_BASE.setdefault(t, [0, 0, 0, 0])
        z[0] += (v[i + 10] > v[i]); z[1] += 1; z[2] += (v[i + 16] > v[i]); z[3] += 1
    today = last_day in idx
    if today:
        rank = int((r.loc[:last_day].tail(WIN) > r.loc[last_day]).sum()) + 1
        today_hits.append({"tk": tk, "ret": round(float(r.loc[last_day]) * 100, 2), "rank": rank})
    rec = {"tk": tk, "grp": "memory" if tk in MEM else "semis", "today": today}
    for k, s0 in A.items():
        e_ = [t for t in idx if t.strftime("%Y-%m-%d") >= s0]
        for h in H:
            e = fw[h].loc[e_].dropna(); b = fw[h].dropna(); b = b[b.index >= s0]
            rec[f"{k}_w{h}"] = round(float((e > 0).mean() * 100), 1) if len(e) else None; rec[f"{k}_m{h}"] = round(float(e.median()), 2) if len(e) else None
            rec[f"{k}_bw{h}"] = round(float((b > 0).mean() * 100), 1) if len(b) else None; rec[f"{k}_bm{h}"] = round(float(b.median()), 2) if len(b) else None
        rec[f"{k}_n"] = len(e_)
    evb = [(t.strftime("%Y-%m-%d"), float(fw[BH].loc[t])) for t in idx if pd.notna(fw[BH].loc[t])]
    bb_ev = [(d.strftime("%Y-%m-%d"), float(x)) for d, x in fw[BH].dropna().items() if d.strftime("%Y-%m-%d") >= A["ai"]]
    if len(evb) >= 5:
        bl = blend(evb, regime=A["cur"]); bs = blend(bb_ev, regime=A["cur"], lam=bl["lam"])
        rec["bl"] = {"win": bl["win"], "med": bl["med"], "base": bs["win"], "base_med": bs["med"], "lam": bl["lam"], "thin": bl["thin"], "n": bl["n"], "cur_n": bl["reg"]["n"]}
        if today:
            rec["bl"]["idea"] = bool(bl["win"] is not None and bl["win"] >= 50 and bl["win"] > (bs["win"] or 0) and (bl["med"] or 0) > 0.3)
            if rec["bl"]["idea"]:
                ideas.append({"t": tk, "dir": "long", "h": BH, "dur": "~2 weeks", "favw": round(bl["win"]), "favm": round(bl["med"], 2), "n": bl["n"],
                              "base_favw": round(bs["win"]), "base_favm": round(bs["med"], 2), "p25": round(float(np.percentile([x for _, x in evb], 25)), 1),
                              "lead": f"Top-5 day ({today_hits[-1]['ret']:+.1f}%, #{today_hits[-1]['rank']} of the past year)",
                              "blend": {"reg": bl["reg"], "all": bl["all"], "lam": bl["lam"], "thin": bl["thin"], "regime": A["cur"], "theme": "memory" if tk in MEM else "semis",
                                        "label": "Current environment (since Jul 1 2025) blended with the AI era (since Apr 1 2023)", "short": "Jul-25 / AI-era blend"}})
    rows.append(rec)
    for t in idx:
        ev_all.append({"tk": tk, "d": t.strftime("%Y-%m-%d"), "r": round(float(r.loc[t]) * 100, 2), **{f"f{h}": (round(float(fw[h].loc[t]), 2) if pd.notna(fw[h].loc[t]) else None) for h in H}})

E = pd.DataFrame(ev_all)
def pool(df, s0):
    d = df[df["d"] >= s0]; out = {"events": len(d), "dates": int(d["d"].nunique())}
    for h in H:
        vv = d[f"f{h}"].dropna(); out[f"w{h}"] = round(float((vv > 0).mean() * 100), 1) if len(vv) else None; out[f"m{h}"] = round(float(vv.median()), 2) if len(vv) else None
    return out
def base_pool(s0):
    out = {}
    for h in H:
        vv = []
        for x in rows:
            c = px[x["tk"]].dropna(); f = ((c.shift(-h) / c - 1) * 100).dropna(); vv.append(f[f.index >= s0])
        vv = pd.concat(vv); out[f"bw{h}"] = round(float((vv > 0).mean() * 100), 1); out[f"bm{h}"] = round(float(vv.median()), 2)
    return out
P = {k: {**pool(E, s0), **base_pool(s0), "semis": pool(E[E.tk.isin(SEMI)], s0), "memory": pool(E[E.tk.isin(MEM)], s0)} for k, s0 in A.items()}
charts["_POOL"] = {**{k: pstats(POOL[k]) for k in A}, **{"n_" + k: len(POOL[k]) for k in A},
                   **{"base_" + k: [0.0] + [round(float(np.median(np.concatenate(BASEP[k][j]))), 2) for j in range(1, PATH + 1)] for k in A}}
asof = last_day.strftime("%Y-%m-%d")
# ── REGIME SHIFT WATCH: which entry style is paying in a rolling 6-month window (outcomes known by each date; no look-ahead) ──
SW_WIN, SW_STEP, SW_GAP, SW_MINS, SW_MIND = 182, 5, 5.0, 30, 15
SE = pd.DataFrame(SHIFT_EV); SB = pd.Series(SHIFT_BASE).sort_index()
sessions = [t for t in px.index if t >= pd.Timestamp(A["ai"]) + pd.Timedelta(days=SW_WIN + 35)]
series = []
for T in sessions[::SW_STEP] + ([sessions[-1]] if sessions and sessions[-1] not in sessions[::SW_STEP] else []):
    lo = T - pd.Timedelta(days=SW_WIN)
    s_ = SE[(SE.d > lo) & SE.spike.notna() & (SE.spike_known <= T)]; d_ = SE[(SE.d > lo) & SE.dip.notna() & (SE.dip_known <= T)]
    bw = SB[(SB.index > lo) & (SB.index <= T - pd.Timedelta(days=31))]
    if not len(bw) or len(s_) < 5: continue
    b10 = sum(x[0] for x in bw) / max(sum(x[1] for x in bw), 1) * 100; b16 = sum(x[2] for x in bw) / max(sum(x[3] for x in bw), 1) * 100
    sw = (s_.spike > 0).mean() * 100; dw = (d_.dip > 0).mean() * 100 if len(d_) else None
    se, de = sw - b10, (dw - b16 if dw is not None else None)
    if len(s_) < SW_MINS or len(d_) < SW_MIND or de is None: vd = "thin"
    elif se - de >= SW_GAP and se >= 3: vd = "spike"
    elif de - se >= SW_GAP and de >= 3: vd = "dip"
    else: vd = "mixed"
    series.append({"t": T.strftime("%Y-%m-%d"), "se": round(se, 1), "de": (round(de, 1) if de is not None else None), "ns": len(s_), "nd": len(d_),
                   "sm": round(float(s_.spike.median()), 2), "dm": (round(float(d_.dip.median()), 2) if len(d_) else None), "b10": round(b10, 1), "b16": round(b16, 1), "v": vd})
flip = None; prev = None
for pt in series:
    if pt["v"] in ("spike", "dip"):
        if prev and pt["v"] != prev: flip = {"t": pt["t"], "from": prev, "to": pt["v"]}
        prev = pt["v"]
cur_v = series[-1] if series else None
# ── EVENT MENU (event_menu.py): for each of today's prints, size-matched pooled analogs -> the full trade menu -> the best VALID trade that
#    the stock's own history AGREES with. That trade (any direction / horizon) is the bucket idea; no agreeing valid trade = not listed.
import event_menu as EM
_E2, _B2 = EM.build(px[[t for t in SEMI + MEM if t in px.columns]])
MENUS = {}; ideas = []
for t_ in today_hits:
    m_cur = EM.menu(_E2, _B2, t_["tk"], t_["ret"], "cur"); m_ai = EM.menu(_E2, _B2, t_["tk"], t_["ret"], "ai")
    MENUS[t_["tk"]] = {"cur": m_cur, "ai": m_ai}
    b = m_cur["best"]
    if b:
        ideas.append({"t": t_["tk"], "dir": b["dir"], "h": b["h"], "dur": f"{b['h']} sessions", "favw": round(b["win"]), "favm": b["med"], "n": b["n"],
                      "base_favw": round(b["base"]), "p25": b["p25"], "p75": b["p75"], "trade": b["name"], "key": b["key"],
                      "lead": f"Top-5 day ({t_['ret']:+.1f}%, #{t_['rank']} of the year) - {b['name']} (analogs >= +{m_cur['thr']}%)"})
BUCKET_STYLE = "spike"          # the menu's live picks enter AT the signal close unless the best trade is a day-5 dip entry
shift = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "window_days": SW_WIN, "gap": SW_GAP, "min_spike": SW_MINS, "min_dip": SW_MIND,
         "series": series, "current": cur_v, "last_flip": flip, "last_style": prev, "bucket_style": BUCKET_STYLE,
         "bucket_in_step": (prev == BUCKET_STYLE) if prev else None}
(WEB / "data" / "regime_shift.json").write_text(json.dumps(shift, separators=(",", ":")), encoding="utf-8")
if cur_v: print(f"shift watch {cur_v['t']}: spike edge {cur_v['se']:+.1f} (n{cur_v['ns']}) | dip edge {cur_v['de']} (n{cur_v['nd']}) -> {cur_v['v']} | last flip {flip}")
(WEB / "data" / "semi_top5.json").write_text(json.dumps({"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "asof": asof, "anchors": ANCH, "default": DEFAULT,
    "win": WIN, "topk": TOPK, "h": H, "stocks": rows, "pooled": P, "today": today_hits, "events": ev_all}, separators=(",", ":")), encoding="utf-8")
(WEB / "data" / "dt_ideas_top5.json").write_text(json.dumps({"asof": asof, "anchors": ANCH, "menus": MENUS, "ideas": ideas,
    "screened": [{"tk": x["tk"], "ret": x["ret"], "rank": x["rank"]} for x in today_hits]}, indent=1), encoding="utf-8")

# ══════════════ page ══════════════
def pc(v): return "&mdash;" if v is None else f"{v:.0f}%"
def md(v): return "&mdash;" if v is None else f"{v:+.2f}%"
def cls(e): return "up" if e is not None and e >= 5 else ("dn" if e is not None and e <= -5 else "")
def edge(a, b): return None if a is None or b is None else a - b
LBL = {k: (t, s) for k, _, t, s in ANCH}
def pool_tbl(k):
    p = P[k]; t = f'<tr><td class="l"><b>All {len(rows)} stocks</b> <span class=dim>{p["events"]} events on {p["dates"]} dates</span></td>'
    t += "".join(f'<td class="{cls(edge(p[f"w{h}"], p[f"bw{h}"]))}">{pc(p[f"w{h}"])} <span class=dim>/ {pc(p[f"bw{h}"])}</span><br><span class=sm>{md(p[f"m{h}"])} vs {md(p[f"bm{h}"])}</span></td>' for h in H) + "</tr>"
    for g in ("semis", "memory"):
        q = p[g]; t += f'<tr><td class="l">{g.title()} <span class=dim>{q["events"]} events</span></td>' + "".join(f'<td>{pc(q[f"w{h}"])}<br><span class=sm>{md(q[f"m{h}"])}</span></td>' for h in H) + "</tr>"
    return f'<div class="tw"><table><thead><tr><th class="l">Sample</th>{"".join(f"<th>+{h} session{chr(115) if h > 1 else chr(32)}</th>" for h in H)}</tr></thead><tbody>{t}</tbody></table></div>'
def stock_tbl(k):
    body = ""
    for x in sorted(rows, key=lambda z: -(edge(z[f"{k}_w10"], z[f"{k}_bw10"]) if z[f"{k}_w10"] is not None else -99)):
        e10 = edge(x[f"{k}_w10"], x[f"{k}_bw10"])
        body += (f'<tr class="clk{" today" if x["today"] else ""}" onclick="st5(\'{x["tk"]}\')"><td class="l"><b>{x["tk"]}</b> <span class=dim>{x["grp"]}</span>{" <span class=tag>TODAY</span>" if x["today"] else ""}</td><td>{x[f"{k}_n"]}</td>'
                 + "".join(f'<td>{pc(x[f"{k}_w{h}"])} <span class=dim>/ {pc(x[f"{k}_bw{h}"])}</span></td>' for h in H)
                 + f'<td class="{cls(e10)}"><b>{("%+.0f" % e10) if e10 is not None else "&mdash;"}</b></td><td>{md(x[f"{k}_m10"])} <span class=dim>vs {md(x[f"{k}_bm10"])}</span></td></tr>')
    return f'<div class="tw"><table><thead><tr><th class="l">Stock</th><th>Events</th>{"".join(f"<th>+{h}d win / base</th>" for h in H)}<th>+10d edge</th><th>+10d median vs base</th></tr></thead><tbody>{body}</tbody></table></div>'
def _card(t):
    m = MENUS.get(t["tk"], {}).get("cur") or {}; b = m.get("best"); bp = m.get("best_pooled")
    top = [r for r in (m.get("trades") or []) if r["valid"]][:3]
    li = "".join(f'<li>{r["name"]}: <b>{r["win"]:.0f}%</b> vs {r["base"]:.0f}% ({r["edge"]:+.0f}), median {r["med"]:+.2f}% <span class=dim>n{r["n"]} &middot; own {r["own_win"] if r["own_win"] is not None else "&mdash;"}% vs {r["own_base"] if r["own_base"] is not None else "&mdash;"}% (n{r["own_n"]})</span>{" <span class=ok>agrees</span>" if r["agree"] else " <span class=no>own history disagrees</span>"}</li>' for r in top)
    verdict = (f'<div class="tv ok2">BEST TRADE: <b>{b["name"]}</b> &mdash; {b["win"]:.0f}% vs {b["base"]:.0f}% base, median {b["med"]:+.2f}% <span class=dim>(p25 {b["p25"]:+.1f}% / p75 {b["p75"]:+.1f}%)</span> &rarr; Testing bucket</div>' if b
               else f'<div class="tv no2">NO TRADE &mdash; ' + ('the best pooled trade (' + bp["name"] + ') is not confirmed by the stock&#39;s own history' if bp else 'nothing on the menu wins, has a positive median and beats its base') + '</div>')
    return (f'<div class="tcard" onclick="st5(&#39;{t["tk"]}&#39;)"><div class="tk">{t["tk"]}</div><div class="tr">{t["ret"]:+.1f}% <span>#{t["rank"]} day of the past year</span></div>'
            f'<div class="tb">Analogs: every top-5 day &ge; +{m.get("thr", 0)}% since Jul 2025 &mdash; {m.get("analogs", 0)} events on {m.get("dates", 0)} days.</div>{verdict}'
            + (f'<ul class="tl">{li}</ul>' if li else '') + '</div>')
today_cards = "".join(_card(t) for t in sorted(today_hits, key=lambda z: -z["ret"])) or '<div class="dim" style="padding:8px">No top-5 day in any of these stocks on the last session.</div>'
views = "".join(f'<div class="view" data-k="{k}"{"" if k == DEFAULT else " hidden"}><div class="sec"><h2>Pooled &mdash; {LBL[k][0]} ({LBL[k][1]})</h2><div class="d">Every event across the stocks in this window, against the same stocks on any day in the same window. Green = at least 5 points better than base.</div></div>{pool_tbl(k)}'
                f'<div class="sec"><h2>By stock &mdash; sorted by the +10-session edge</h2><div class="d">Win % after a top-5 day / the stock\'s any-day base, both {LBL[k][1]}. Click a row for its forward path. Samples per stock are small &mdash; read them as indicative.</div></div>{stock_tbl(k)}</div>' for k in A)
pc_, pa = P["cur"], P["ai"]
CSS = """<style>
:root{--acc:#2C5468;--ink:#14212B;--mut:#63727E;--line:#DCE4E8;--bg:#EEF2F4;--up:#1B7A43;--dn:#C0392B}
body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums}
.wrap{max-width:1240px;margin:0 auto;padding:18px 20px 60px}.intro{background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px 22px;margin:14px 0;border-top:3px solid var(--acc)}
.intro h1{font-size:20px;margin:0 0 6px}.intro p{font-size:13px;line-height:1.65;color:#33424E;margin:6px 0 0;max-width:980px}
.sec h2{font-size:15px;margin:22px 2px 4px}.sec .d{font-size:12.5px;color:var(--mut);margin:0 2px 10px;line-height:1.55;max-width:1000px}
.tw{overflow-x:auto;background:#fff;border:1px solid var(--line);border-radius:12px}table{width:100%;border-collapse:collapse;font-size:12.5px}
th{font-size:10px;color:var(--mut);text-transform:uppercase;letter-spacing:.04em;padding:9px 8px;border-bottom:1px solid var(--line);text-align:center;white-space:nowrap}
td{padding:7px 8px;border-bottom:1px solid #F0F3F5;text-align:center;white-space:nowrap}td.l,th.l{text-align:left}.dim{color:var(--mut);font-size:11px}.sm{font-size:11px;color:var(--mut)}
td.up,td.up b{color:var(--up)}td.dn,td.dn b{color:var(--dn)}tr.clk{cursor:pointer}tr.clk:hover td{background:#F1F6F8}tr.today td{background:#FFF8E6}
.tag{font-size:9px;font-weight:800;color:#8A5A00;background:#FBEBD2;border-radius:8px;padding:1px 6px;margin-left:4px}
.tgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:12px}.tcard{background:#fff;border:1px solid var(--line);border-top:3px solid #B4711E;border-radius:12px;padding:12px 15px;cursor:pointer}
.tcard:hover{border-color:var(--acc)}.tcard .tk{font-size:17px;font-weight:800}.tcard .tr{font-size:22px;font-weight:800;color:var(--up)}.tcard .tr span{font-size:11.5px;color:var(--mut);font-weight:600;margin-left:6px}
.tcard .tb{font-size:12px;color:#33424E;margin-top:6px;line-height:1.5}.tv{font-size:12.5px;margin-top:8px;padding:7px 9px;border-radius:8px;line-height:1.45}.tv.ok2{background:#1B7A4314;color:#14212B}.tv.no2{background:#63727E14;color:#33424E}.tl{margin:6px 0 0 16px;padding:0;font-size:11.5px;line-height:1.55;color:#33424E}.ok{color:var(--up);font-weight:800}.no{color:var(--mut);font-weight:700}
.anch{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 4px}.anch button{font:inherit;font-size:13px;font-weight:700;padding:7px 14px;border:1px solid var(--line);background:#fff;color:var(--mut);border-radius:9px;cursor:pointer}
.anch button.on{background:var(--acc);color:#fff;border-color:var(--acc)}.anch button span{font-weight:500;opacity:.8;margin-left:5px}
.cbox{background:#fff;border:1px solid var(--line);border-radius:12px;padding:10px 12px}.chead{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;margin:0 4px 4px}.chead h3{margin:0;font-size:15px}
.note{font-size:11.5px;color:var(--mut);margin-top:14px;line-height:1.6;max-width:1000px}
</style>"""
JS = """<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script><script>
const C=__CH__, LBL=__LBL__; let ANC='__DEF__', CUR='_POOL';
function setA(k){ANC=k;document.querySelectorAll('.anch button').forEach(b=>b.classList.toggle('on',b.dataset.k===k));document.querySelectorAll('.view').forEach(v=>v.hidden=v.dataset.k!==k);st5(CUR,true);}
function st5(tk,quiet){CUR=tk;const d=C[tk];if(!d)return;const x=[...Array(22).keys()],T=[],o=ANC==='cur'?'ai':'cur',s=d[ANC],so=d[o];
 if(s){T.push({x:x.concat(x.slice().reverse()),y:s.p75.concat(s.p25.slice().reverse()),fill:'toself',fillcolor:'rgba(44,84,104,.10)',line:{width:0},name:LBL[ANC][0]+' p25-p75',hoverinfo:'skip'});
  T.push({x:x,y:s.med,mode:'lines+markers',name:LBL[ANC][0]+' median (n'+d['n_'+ANC]+')',line:{color:'#2C5468',width:2.8},marker:{size:4}});}
 if(so)T.push({x:x,y:so.med,mode:'lines',name:LBL[o][0]+' median (n'+d['n_'+o]+')',line:{color:'#B4711E',width:1.8}});
 T.push({x:x,y:d['base_'+ANC],mode:'lines',name:'any day, '+LBL[ANC][1],line:{color:'#8b98a8',width:1.6,dash:'dash'}});
 document.getElementById('chT').textContent=(tk==='_POOL'?'All stocks pooled':tk)+' - forward path after a top-5 day';
 document.getElementById('chS').textContent=tk==='_POOL'?'':'Recent events (date, day %, +10d %): '+(d.ev||[]).slice(-8).map(e=>e[0].slice(2)+' '+(e[1]>0?'+':'')+e[1]+'% -> '+(e[2]==null?'open':(e[2]>0?'+':'')+e[2]+'%')).join('  |  ');
 Plotly.newPlot('ch',T,{margin:{l:52,r:20,t:10,b:40},paper_bgcolor:'#fff',plot_bgcolor:'#fff',font:{size:12,color:'#14212B'},legend:{orientation:'h',y:1.14},
  xaxis:{title:'sessions after the top-5 day',gridcolor:'#EEF2F4',dtick:5},yaxis:{title:'% from the event close',gridcolor:'#EEF2F4',zeroline:true,zerolinecolor:'#9AA8B1'},hovermode:'x'},{displaylogo:false,responsive:true});
 if(!quiet&&tk!=='_POOL')document.getElementById('chart').scrollIntoView({behavior:'smooth',block:'start'});}
window.addEventListener('load',()=>st5('_POOL'));
</script>"""
html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Top-5 Days · Semis &amp; Memory</title>{CSS}</head><body>
{_aq_chrome_header("Top-5 Days - Semis & Memory", f"Forward returns after a stock's biggest up-days - {_fmt_stamp()}")}
{_build_research_nav_html("TESTING", "🚀 Top-5 Days · Semis & Memory")}
<div class="wrap">
 <div class="intro"><h1>After the biggest up-days of the year &mdash; semis &amp; memory</h1>
  <p>An <b>event</b> is a day whose gain ranks among that stock's <b>5 largest daily returns of the trailing 12 months</b>, judged point-in-time: each day is compared only with the year before it. Applied day by day, a stock collects roughly five new qualifying days a year &mdash; more in a strong run, because a day counts if it was top-5 at the time. Two windows only: the <b>current environment</b> (since Jul 1 2025, the default) and the <b>AI era</b> (since Apr 1 2023); nothing earlier is used, and every base rate is measured over the same window as its events.</p>
  <p><b>The read.</b> Current environment: {pc(pc_['w10'])} win at +10 sessions vs a {pc(pc_['bw10'])} base (median {md(pc_['m10'])} vs {md(pc_['bm10'])}); +21 sessions {pc(pc_['w21'])} vs {pc(pc_['bw21'])}. AI era: +10 sessions {pc(pa['w10'])} vs {pc(pa['bw10'])} (median {md(pa['m10'])} vs {md(pa['bm10'])}); +21 {pc(pa['w21'])} vs {pc(pa['bw21'])}. Events cluster &mdash; {pc_['events']} current-environment events fall on {pc_['dates']} distinct days.</p></div>
 <div class="anch">{"".join(f'<button data-k="{k}" class="{"on" if k == DEFAULT else ""}" onclick="setA(&#39;{k}&#39;)">{t}<span>{s}</span></button>' for k, _, t, s in ANCH)}</div>
 <div class="sec"><h2>Top-5 days on the last session &middot; {asof}</h2><div class="d">Names that printed one of their 5 biggest up-days of the past year. Each print is run through the full trade menu &mdash; long or short at the signal close for 1 to 65 sessions, or long on the day-5 dip &mdash; against every top-5 day at least 70% as large since Jul 2025. A trade is <b>valid</b> when it wins at least half the time with a positive median and beats the same-window base by 3+ points; it goes to the nightly Testing bucket only when the stock&#39;s own history <b>agrees</b>.</div></div>
 <div class="tgrid">{today_cards}</div>
 <div class="sec" id="chart"><h2>Forward path</h2></div>
 <div class="cbox"><div class="chead"><h3 id="chT"></h3><a href="#" onclick="st5('_POOL');return false" style="font-size:12px;color:var(--acc)">show the pooled path</a></div><div class="sm" id="chS" style="margin:0 4px 4px"></div><div id="ch" style="height:420px"></div></div>
 {views}
 <div class="note">Adjusted daily closes (Yahoo) through {asof}. Events near the end of the sample have no forward window yet and are left out of the forward stats. Educational research, not advice.</div>
</div>
{JS.replace("__CH__", json.dumps(charts, separators=(",", ":"))).replace("__LBL__", json.dumps(LBL)).replace("__DEF__", DEFAULT)}
{_aq_chrome_footer(f"Top-5 Days · Semis & Memory · {_fmt_stamp()} · {len(rows)} stocks · since Apr 1 2023")}
</body></html>"""
(WEB / "semi_top5.html").write_text(html, encoding="utf-8")
for k, s0 in A.items():
    p = P[k]; print(f"{LBL[k][0]} ({LBL[k][1]}): {p['events']} events / {p['dates']} dates | " + " | ".join(f"+{h}d {p[f'w{h}']}% vs {p[f'bw{h}']}% med {p[f'm{h}']:+}/{p[f'bm{h}']:+}" for h in H))
print("per-stock event counts (cur / ai):", ", ".join(f"{x['tk']} {x['cur_n']}/{x['ai_n']}" for x in rows))
print("today:", ", ".join(f"{t['tk']} {t['ret']:+.1f}% (#{t['rank']})" for t in today_hits) or "none", "| bucket ideas:", [i["t"] + f" {i['favw']}%/{i['base_favw']}% med {i['favm']:+}" for i in ideas])
print(f"Saved: web/semi_top5.html ({len(html):,} bytes) + data/semi_top5.json + data/dt_ideas_top5.json")
