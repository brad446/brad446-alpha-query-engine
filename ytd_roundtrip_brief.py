"""ytd_roundtrip_brief.py - AQI-ES-2026-QQQ-01 research briefing (PDF + HTML) on the YTD ROUND TRIP
(Brad 2026-11-20: QQQ "was up over 20% YTD and now is negative and it is Q4. What happens forward out 126 days" -> "yes do both" -> "detailed PDF research briefing").

Reads the pooled study outputs (ytd_roundtrip_pooled.py, reports/YTD_RoundTrip_Pooled_<date>_peak20_lvl{0,2}_m101112.csv/.json and the |move| check
_absmove.json), re-derives the index episodes (QQQ / ^NDX / ^IXIC / ^GSPC, yfinance adjusted closes) and the live 2026 cohort, draws the exhibits and prints
reports/AQI-ES-2026-QQQ-01_YTD_RoundTrip.html + .pdf with headless Edge. Research only: no size, no desk route.
    python ytd_roundtrip_brief.py [--study-date 2026-11-20]
"""
import argparse, base64, io, json, subprocess, sys, tempfile, warnings
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import yfinance as yf
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser(); ap.add_argument("--study-date", default="2026-11-20"); A = ap.parse_args()
SD = A.study_date
CODE = "AQI-ES-2026-QQQ-01"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
J0 = json.loads((BASE / f"reports/YTD_RoundTrip_Pooled_{SD}_peak20_lvl0_m101112.json").read_text(encoding="utf-8"))
J2 = json.loads((BASE / f"reports/YTD_RoundTrip_Pooled_{SD}_peak20_lvl2_m101112.json").read_text(encoding="utf-8"))
JA = json.loads((BASE / f"reports/YTD_RoundTrip_Pooled_{SD}_absmove.json").read_text(encoding="utf-8"))
J80 = json.loads((BASE / f"reports/YTD_RoundTrip_Pooled_{SD}_peak20_lvl0_m101112_s1980.json").read_text(encoding="utf-8"))
E = pd.read_csv(BASE / f"reports/YTD_RoundTrip_Pooled_{SD}_peak20_lvl0_m101112.csv")
H = {h: J0["h"][str(h)] for h in (21, 63, 126)}

# palette (house: AQI blue, ink, muted)
INK, MUTE, BLUE, RULE, GOLD, RED, GREEN, PALE = "#1c2730", "#5b6b76", "#2C5468", "#d7dfe4", "#b07a1e", "#9b2c20", "#1f6b41", "#9fb0bb"
plt.rcParams.update({"font.family": ["Segoe UI", "Arial", "sans-serif"], "font.size": 9, "axes.edgecolor": PALE, "axes.labelcolor": MUTE, "xtick.color": MUTE,
                     "ytick.color": MUTE, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": "#edf1f3", "grid.linewidth": 0.8,
                     "svg.fonttype": "none", "legend.frameon": False, "axes.axisbelow": True})

def svg(fig):
    b = io.StringIO(); fig.savefig(b, format="svg", bbox_inches="tight", pad_inches=0.04); plt.close(fig)
    s = b.getvalue(); return s[s.index("<svg"):]

# ---------- index history (adjusted closes) ----------
def closes(t, start):
    s = yf.download(t, start=start, progress=False, auto_adjust=True)["Close"].squeeze().dropna()
    return s[~s.index.duplicated()]

IDX = {"QQQ": ("QQQ (total return)", "1998-01-01"), "^NDX": ("Nasdaq-100", "1985-01-01"), "^IXIC": ("Nasdaq Composite", "1971-01-01"), "^GSPC": ("S&P 500", "1950-01-01")}
S = {t: closes(t, st) for t, (_, st) in IDX.items()}

def ytd_series(s, y):
    p = s[s.index.year == y - 1]
    if not len(p): return None
    return (s[s.index.year == y] / p.iloc[-1] - 1) * 100

epis = []
for t, s in S.items():
    for y in sorted(set(s.index.year)):
        ytd = ytd_series(s, y)
        if ytd is None: continue
        pk = ytd.cummax().shift(1)
        ok = (pk >= 20) & (ytd < 0) & ytd.index.month.isin([10, 11, 12])
        if not ok.any(): continue
        d = ok[ok].index[0]; i = s.index.get_loc(d)
        f = {h: ((s.iloc[i + h] / s.iloc[i] - 1) * 100 if i + h < len(s) else None) for h in (21, 63, 126)}
        pki = ytd[:d].iloc[:-1]
        epis.append({"t": t, "name": IDX[t][0], "year": y, "date": d, "peak": float(pki.max()), "peak_d": pki.idxmax(), "ytd": float(ytd[d]),
                     "f21": f[21], "f63": f[63], "f126": f[126], "path": (s.iloc[i:i + 127] / s.iloc[i] - 1) * 100})
EP = pd.DataFrame(epis)
print("index episodes:", [(e["t"], str(e["date"].date()), round(e["f126"], 1) if e["f126"] is not None else None) for e in epis])

# ---------- QQQ now ----------
q = S["QQQ"]; raw = yf.download("QQQ", start="2025-12-01", progress=False, auto_adjust=False)
raw_c = raw["Close"].squeeze().dropna(); raw0 = float(raw_c[raw_c.index.year == 2025].iloc[-1])
last_raw = float(raw_c.iloc[-1]); last_adj = float(q.iloc[-1]); adj0 = float(q[q.index.year == 2025].iloc[-1])
ytd26 = ytd_series(q, 2026); pk26 = float(ytd26.max()); pk26d = ytd26.idxmax()
low_today = float(raw["Low"].squeeze().dropna().iloc[-1])
raw_a = raw["Adj Close"].squeeze().dropna(); ratio = float(raw_a.iloc[-2] / raw_c.iloc[-2])   # adj/raw factor (no ex-date since Sep 21), from one download
adj0r = float(raw_a[raw_a.index.year == 2025].iloc[-1])
px_ytd = (last_raw / raw0 - 1) * 100; tr_ytd = (last_raw * ratio / adj0r - 1) * 100
tr_line = adj0r / ratio                                            # raw-price level where total-return YTD crosses zero
asof = datetime.now().strftime("%b %d, %Y %H:%M ET").replace(" 0", " ")
intraday = datetime.now().weekday() < 5 and 9 <= datetime.now().hour < 16   # after 16:00 the latest bar is the close
print(f"QQQ last {last_raw:.2f} raw, 2025 close {raw0:.2f}, price YTD {px_ytd:+.2f}%, TR YTD {tr_ytd:+.2f}%, TR zero line {tr_line:.2f}, low {low_today:.2f}, peak {pk26:.1f}% {pk26d.date()}")

# ---------- live 2026 cohort (fresh) ----------
uni = json.loads((BASE / "web/data/rangeclose_universe.json").read_text(encoding="utf-8"))
tks = sorted({(x["t"] if isinstance(x, dict) else x[0] if isinstance(x, list) else x) for k in ("stocks", "etfs") for x in (uni.get(k) or [])} | {"SPY", "QQQ"})
px = yf.download(tks, start="2025-11-01", progress=False, auto_adjust=True, group_by="ticker", threads=True)
coh = []
for t in tks:
    try: s = px[t]["Close"].dropna()
    except Exception: continue
    if len(s) < 30 or not (s.index.year == 2025).any(): continue
    ytd = ytd_series(s, 2026); pk = ytd.cummax().shift(1)
    ok = (pk >= 20) & (ytd < 0) & ytd.index.month.isin([10, 11, 12])
    if not ok.any(): continue
    d = ok[ok].index[0]
    pre = ytd[ytd.index.month < 10]
    coh.append({"sym": t, "date": d, "peak": float(ytd[:d].iloc[:-1].max()), "now": float(ytd.iloc[-1]), "red_now": bool(ytd.iloc[-1] < 0), "fresh": bool(len(pre) and pre.iloc[-1] >= 0),
                "today": d.date() == s.index[-1].date()})
C = pd.DataFrame(coh).sort_values(["date", "sym"]).reset_index(drop=True)
n_today = int(C.today.sum()); print(f"2026 cohort {len(C)} ({n_today} on the latest bar)")

# ================= EXHIBITS =================
# 1. QQQ YTD path, 2000 / 2018 / 2026
fig, ax = plt.subplots(figsize=(7.2, 3.3)); lines_lab = []
for y, col, lw, lab in [(2000, GOLD, 1.3, "2000"), (2018, PALE, 1.3, "2018"), (2026, BLUE, 2.2, "2026")]:
    v = ytd_series(q, y); ax.plot(np.arange(len(v)), v.values, color=col, lw=lw, label=lab)
    lines_lab.append(f"{lab}: {v.iloc[-1]:+.1f}% now" if y == 2026 else f"{lab}: finished {v.iloc[-1]:+.1f}%")
ax.axhline(0, color=INK, lw=0.9); ax.axhline(20, color=RED, lw=0.8, ls=(0, (4, 3)))
ax.text(264, 20, "+20%: first half", color=RED, fontsize=8, va="center")
ax.text(264, 0, "0%: second half", color=INK, fontsize=8, va="center")
ax.legend(ax.get_lines()[:3], lines_lab, loc="lower left", fontsize=8.3, title="QQQ year-to-date, total return", title_fontsize=8)
ax.set_xlim(0, 262); ax.set_ylabel("Year-to-date return, %"); ax.set_xlabel("Trading session of the year")
q4 = len(ytd_series(q, 2026)[ytd_series(q, 2026).index.month < 10]); ax.axvspan(q4, 262, color="#f3f6f8", zorder=0); ax.text(q4 + 2, ax.get_ylim()[1] * 0.9, "Q4", color=MUTE, fontsize=8)
EX1 = svg(fig)

# 2. forward 126-session paths after the Q4 signal: one line per market year (QQQ where it exists, else the widest index)
pick = []
for y, g in EP[EP.f126.notna()].groupby("year"):
    order = ["QQQ", "^NDX", "^IXIC", "^GSPC"]; g = g.assign(o=g.t.map(order.index)).sort_values("o"); pick.append(g.iloc[0])
fig, ax = plt.subplots(figsize=(7.2, 2.45))
cols = {1987: GREEN, 1998: "#4b8a6b", 2000: RED, 2018: BLUE}
for e in pick:
    p = e["path"]; c = cols.get(e["year"], MUTE)
    ax.plot(np.arange(len(p)), p.values, color=c, lw=1.6)
    ax.annotate(f"{e['name']} {e['year']}: {p.iloc[-1]:+.0f}%", (len(p) - 1, p.iloc[-1]), xytext=(4, 0), textcoords="offset points", va="center", fontsize=8.5, color=c)
ax.axhline(0, color=INK, lw=0.9); ax.set_xlim(0, 126); ax.set_ylabel("Return from the signal close, %"); ax.set_xlabel("Sessions after the signal")
EX2 = svg(fig)

# 4. pooled at +126 against three yardsticks (QC 2026-11-20: window / long-run / real-time normals)
NM = J0["h"]["126"]["normals"]; NM63 = J0["h"]["63"]["normals"]; N80 = J80["h"]["126"]["normals"]; N2 = J2["h"]["126"]["normals"]
YS = [("W", "Window"), ("E", "Long-run"), ("C", "Real-time")]
hz = [21, 63, 126]
fp = E[(E.fresh == True) & (E.year >= 2020)].dropna(subset=["x126", "xbE126", "xbC126"])
FP = {"n": len(fp), "beat": float((fp.x126 > 0).mean() * 100), "nE": float(fp.xbE126.mean() * 100), "nC": float(fp.xbC126.mean() * 100),
      "exE": float((fp.x126 - fp.xbmE126).median()), "exC": float((fp.x126 - fp.xbmC126).median())}
UPN = [NM[k]["normal_up"] for k, _ in YS]; BTN = [NM[k]["normal_beat"] for k, _ in YS]
fig, axs = plt.subplots(1, 2, figsize=(7.2, 2.05))
for ax, (ev, nrm, ttl) in zip(axs, [(NM["W"]["up"], UPN, "Finished higher after 126 sessions, %"), (NM["W"]["beat"], BTN, "Beat SPY over 126 sessions, %")]):
    vals = [ev] + nrm; cols = [BLUE, "#c9d4db", PALE, "#6f8796"]
    r = ax.bar(range(4), vals, color=cols, width=0.62)
    for rr, v in zip(r, vals): ax.text(rr.get_x() + rr.get_width() / 2, v + 0.3, f"{v:.1f}", ha="center", va="bottom", fontsize=8, color=INK)
    ax.set_xticks(range(4), ["Round trip", "Window\nnormal", "Long-run\nnormal", "Real-time\nnormal"], fontsize=7.8)
    ax.set_ylim(45, max(vals) + 6); ax.set_title(ttl, fontsize=8.8, color=INK, loc="left")
fig.tight_layout(); EX4 = svg(fig)

# 5. by year: +126 excess over the name's own normal
xb = E.dropna(subset=["x126", "xbmE126"]).assign(ex=lambda d: d.x126 - d.xbmE126)   # long-run yardstick (QC 2026-11-20)
yb = xb.groupby("year").agg(ex=("ex", "mean"), n=("ex", "size"))
fig, ax = plt.subplots(figsize=(7.2, 2.8))
cl = [GREEN if v > 0 else RED for v in yb.ex]
ax.bar(yb.index.astype(str), yb.ex.clip(-40, 40), color=cl, width=0.7)
for i, (y, r) in enumerate(yb.iterrows()):
    ax.text(i, (min(max(r.ex, -40), 40)) + (1.2 if r.ex >= 0 else -1.2), f"{int(r.n)}", ha="center", va="bottom" if r.ex >= 0 else "top", fontsize=6.5, color=MUTE)
    if abs(r.ex) > 40: ax.text(i, 38 if r.ex > 0 else -38, f"{r.ex:+.0f}", ha="center", fontsize=6.5, color="white")
ax.axhline(0, color=INK, lw=0.9); ax.set_ylabel("Avg excess over normal, pts"); ax.tick_params(axis="x", rotation=90, labelsize=7.5)
ax.axvspan(list(yb.index).index(2020) - 0.5, len(yb) - 0.5, color="#f3f6f8", zorder=0); ax.text(list(yb.index).index(2020) - 0.3, ax.get_ylim()[1] * 0.85, "2020+", color=MUTE, fontsize=8)
EX5 = svg(fig)
YB_UP, YB_N = int((yb.ex > 0).sum()), len(yb)

# 6. magnitude
fig, axs = plt.subplots(1, 3, figsize=(7.2, 2.4))
for ax, (a, b, ttl, fmt) in zip(axs, [("med_abs", "normal_med_abs", "Median size of the move, %", "{:.1f}"), ("share_big30", "normal_big30", "Moves larger than 30%, share", "{:.1f}"),
                                      ("share_down30", "normal_down30", "Falls larger than 30%, share", "{:.1f}")]):
    r = ax.bar([0, 1], [JA[a], JA[b]], color=[BLUE, PALE], width=0.6)
    for rr, v in zip(r, [JA[a], JA[b]]): ax.text(rr.get_x() + rr.get_width() / 2, v, fmt.format(v), ha="center", va="bottom", fontsize=8.5, color=INK)
    ax.set_xticks([0, 1], ["Round trip", "Normal"]); ax.set_title(ttl, fontsize=8.8, color=INK, loc="left"); ax.set_ylim(0, max(JA[a], JA[b]) * 1.25)
fig.tight_layout(); EX6 = svg(fig)

LIVE = EP[EP.f126.isna() & (EP.year == 2026)]
LIVE_IDX = (' The ' + ' and '.join(LIVE['name']) + ' price index' + ('es' if len(LIVE) > 1 else '') + f' joined them on the latest {("intraday" if intraday else "closing")} bar, a fifth year with no forward record yet.') if len(LIVE) else ''
MINABS = min(abs(e['f126']) for e in epis if e['f126'] is not None)
N126 = E.dropna(subset=['r126']).sym.nunique()
print('by-year excess over normal', yb.ex.round(1).to_dict())

# ---------- NDX + SOX deep dive (Brad 2026-11-20: "can u run this on NDX AND SOX AS WELL? MORE HISTORY?") ----------
S["^SOX"] = closes("^SOX", "1993-01-01")
def q4_episodes(s, peak=20.0):
    """per year: first Q4 close below zero YTD after a >= peak YTD close earlier that year (same rule as the pooled study)."""
    out = []
    for y in sorted(set(s.index.year)):
        ytd = ytd_series(s, y)
        if ytd is None: continue
        pk = ytd.cummax().shift(1); ok = (pk >= peak) & (ytd < 0) & ytd.index.month.isin([10, 11, 12])
        if not ok.any(): continue
        d = ok[ok].index[0]; i = s.index.get_loc(d); pki = ytd[:d].iloc[:-1]
        out.append({"year": y, "date": d, "peak": float(pki.max()), "peak_d": pki.idxmax(), "ytd": float(ytd[d]),
                    **{f"f{h}": ((s.iloc[i + h] / s.iloc[i] - 1) * 100 if i + h < len(s) else None) for h in (21, 63, 126)}})
    return out
def q4_normal(s, h=126):
    f = (s.shift(-h) / s - 1) * 100; f = f[s.index.month.isin([10, 11, 12])].dropna()
    return float((f > 0).mean() * 100), float(f.median()), float(f.abs().median())
def giveback_eps(s, peak=40.0, keep=0.25):
    out = []
    for y in sorted(set(s.index.year)):
        ytd = ytd_series(s, y)
        if ytd is None: continue
        pk = ytd.cummax().shift(1); ok = (pk >= peak) & (ytd <= keep * pk) & ytd.index.month.isin([10, 11, 12])
        if not ok.any(): continue
        d = ok[ok].index[0]; i = s.index.get_loc(d)
        out.append({"year": y, "date": d, "peak": float(pk[d]), "ytd": float(ytd[d]), "f63": (s.iloc[i + 63] / s.iloc[i] - 1) * 100 if i + 63 < len(s) else None,
                    "f126": (s.iloc[i + 126] / s.iloc[i] - 1) * 100 if i + 126 < len(s) else None})
    return out
DEEP = {}
for t, nm in [("^NDX", "Nasdaq-100"), ("^SOX", "PHLX Semiconductor (SOX)")]:
    s = S[t]; eps = q4_episodes(s); nu, nmed, nabs = q4_normal(s)
    y26 = ytd_series(s, 2026)
    DEEP[t] = {"name": nm, "start": s.index[0], "eps": eps, "normal_up": nu, "normal_med": nmed, "normal_abs": nabs, "now": float(y26.iloc[-1]), "peak": float(y26.max()), "peak_d": y26.idxmax()}
    done = [e for e in eps if e["f126"] is not None]
    DEEP[t]["n"] = len(done); DEEP[t]["up"] = (100 * sum(e["f126"] > 0 for e in done) / len(done)) if done else None
    DEEP[t]["med"] = float(np.median([e["f126"] for e in done])) if done else None
    DEEP[t]["abs"] = float(np.median([abs(e["f126"]) for e in done])) if done else None
    print(t, "episodes", [(e["year"], round(e["f126"], 1) if e["f126"] is not None else None) for e in eps], "normal up", round(nu, 1), "now", round(DEEP[t]["now"], 2))
SOXG = giveback_eps(S["^SOX"]); sx = DEEP["^SOX"]; nd = DEEP["^NDX"]
sox_gb = (1 - sx["now"] / sx["peak"]) * 100
print("SOX giveback eps", [(e["year"], str(e["date"].date()), round(e["f126"], 1) if e["f126"] is not None else None) for e in SOXG], f"SOX gave back {sox_gb:.0f}%")

# semis pooled subset (full-history run)
F80 = BASE / f"reports/YTD_RoundTrip_Pooled_{SD}_peak20_lvl0_m101112_s1980.csv"
E80 = pd.read_csv(F80); J80 = json.loads(F80.with_suffix(".json").read_text(encoding="utf-8")); H80 = {h: J80["h"][str(h)] for h in (21, 63, 126)}
SEMI = "NVDA AMD AVGO QCOM TXN INTC MU AMAT LRCX KLAC ADI MCHP NXPI MRVL SMH SOXX".split()
es = E80[E80.sym.isin(SEMI)].dropna(subset=["r126"])
esx = es.dropna(subset=["x126", "xbE126", "xbmE126"])
from scipy.stats import wilcoxon as _wx
semi = {"n": len(es), "names": es.sym.nunique(), "years": es.year.nunique(), "first": int(es.year.min()), "up": float((es.r126 > 0).mean() * 100), "normal_up": float(es.dropna(subset=["bE126"]).bE126.mean() * 100),
        "beat": float((esx.x126 > 0).mean() * 100), "normal_beat": float(esx.xbE126.mean() * 100), "med_ex": float((esx.x126 - esx.xbmE126).median()),
        "yrs_above": int((esx.assign(ex=esx.x126 - esx.xbmE126).groupby("year").ex.mean() > 0).sum()), "yrs": int(esx.year.nunique()),
        "post": float((esx[esx.year >= 2020].x126 - esx[esx.year >= 2020].xbmE126).median()) if (esx.year >= 2020).any() else None, "n_post": int((esx.year >= 2020).sum())}
yy = esx.assign(ex=esx.x126 - esx.xbmE126).groupby("year").ex.mean(); semi["p_yrs"] = float(_wx(yy).pvalue) if len(yy) >= 6 else None
from scipy.stats import binomtest as _bt
semi["p_beat"] = float(_bt(int((esx.x126 > 0).sum()), len(esx), float(esx.xbE126.mean())).pvalue)
print("semis subset", {k: (round(v, 2) if isinstance(v, float) else v) for k, v in semi.items()})

# EX-S: SOX year-to-date, 2026 vs its giveback analogs
fig, ax = plt.subplots(figsize=(7.2, 2.9)); lab = []
for y, col, lw in [(1997, PALE, 1.3), (2000, GOLD, 1.3), (2026, BLUE, 2.2)]:
    v = ytd_series(S["^SOX"], y); ax.plot(np.arange(len(v)), v.values, color=col, lw=lw)
    lab.append(f"{y}: peak {v.max():+.0f}%, " + (f"now {v.iloc[-1]:+.0f}%" if y == 2026 else f"finished {v.iloc[-1]:+.0f}%"))
ax.axhline(0, color=INK, lw=0.9); ax.set_xlim(0, 262); ax.set_ylabel("Year-to-date return, %"); ax.set_xlabel("Trading session of the year")
ax.legend(ax.get_lines()[:3], lab, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3, fontsize=8.2)
EXS = svg(fig)


# ---------- TECHNICAL PICTURE (Brad 2026-11-20: "as a technical analyst researcher would for AQI") ----------
def dd(x): return pd.Timestamp(x).strftime("%b %d, %Y").replace(" 0", " ")
def pct(v, d=1, s=True): return "-" if v is None or (isinstance(v, float) and np.isnan(v)) else (f"{v:+.{d}f}%" if s else f"{v:.{d}f}%")
def rsi(c, n=14):
    d = c.diff(); up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)
TK = {"QQQ": "QQQ", "^NDX": "Nasdaq-100", "^SOX": "SOX", "SMH": "SMH", "SPY": "SPY"}
RAW = {}
for t in TK:
    d = yf.download(t, start="2024-06-01", progress=False, auto_adjust=False)
    RAW[t] = d["Close"].squeeze().dropna(); RAW[t] = RAW[t][~RAW[t].index.duplicated()]
def tech(t):
    c = RAW[t]; last = float(c.iloc[-1]); m50 = c.rolling(50).mean(); m200 = c.rolling(200).mean(); r = rsi(c)
    hi52 = float(c.iloc[-252:].max()); y0 = float(c[c.index.year == 2025].iloc[-1]); c26 = c[c.index.year == 2026]
    rv20 = float(np.log(c).diff().iloc[-20:].std() * np.sqrt(252) * 100); rv1y = float(np.log(c).diff().iloc[-252:].std() * np.sqrt(252) * 100)
    return {"t": t, "name": TK[t], "last": last, "v50": (last / m50.iloc[-1] - 1) * 100, "v200": (last / m200.iloc[-1] - 1) * 100, "m50": float(m50.iloc[-1]), "m200": float(m200.iloc[-1]),
            "slope50": (m50.iloc[-1] / m50.iloc[-21] - 1) * 100, "cross": "50d above 200d" if m50.iloc[-1] > m200.iloc[-1] else "50d below 200d",
            "rsi": float(r.iloc[-1]), "off_hi": (last / hi52 - 1) * 100, "ytd": (last / y0 - 1) * 100, "y0": y0, "low26": float(c26.min()), "low26_d": c26.idxmin(),
            "rv20": rv20, "rv1y": rv1y, "days_dn": int((c.diff().iloc[-10:] < 0).sum())}
TECH = [tech(t) for t in TK]
TQ = TECH[0]; TS = TECH[2]
print("tech", [(x["t"], round(x["last"], 2), round(x["v200"], 1), round(x["rsi"], 1)) for x in TECH])

# then vs now: QQQ technical state at its two round-trip signals (adjusted closes, long history)
qa = S["QQQ"]; qr = rsi(qa); q200 = qa.rolling(200).mean(); q50 = qa.rolling(50).mean()
def state(d):
    i = qa.index.get_loc(d); c = qa.iloc[:i + 1]; ytd = ytd_series(qa, d.year); yy = ytd[:d]
    return {"date": d, "v200": (qa.iloc[i] / q200.iloc[i] - 1) * 100, "v50": (qa.iloc[i] / q50.iloc[i] - 1) * 100, "rsi": float(qr.iloc[i]),
            "dd": (qa.iloc[i] / c.iloc[-252:].max() - 1) * 100, "rv20": float(np.log(c).diff().iloc[-20:].std() * np.sqrt(252) * 100), "ytd_pk": float(yy.max()), "ytd": float(yy.iloc[-1]),
            "cross": "50d above 200d" if q50.iloc[i] > q200.iloc[i] else "50d below 200d"}
THEN = [state(EP[(EP.t == "QQQ") & (EP.year == y)].date.iloc[0]) for y in (2000, 2018)] + [state(qa.index[-1])]

# EX-T: QQQ and SOX price with 50/200d, key levels, RSI panel
fig = plt.figure(figsize=(7.2, 6.3)); gs = fig.add_gridspec(5, 1, height_ratios=[3, 1, 0.35, 3, 1], hspace=0.14)
for k, (t, ttl, lv) in enumerate([("QQQ", "QQQ", [("2025 close", TQ["y0"], RED)]), ("^SOX", "SOX", [("2025 close", TS["y0"], RED)])]):
    c = RAW[t].iloc[-300:]; m50 = RAW[t].rolling(50).mean().iloc[-300:]; m200 = RAW[t].rolling(200).mean().iloc[-300:]; r = rsi(RAW[t]).iloc[-300:]
    ax = fig.add_subplot(gs[3 * k]); ax.plot(c.index, c.values, color=INK, lw=1.2, label=ttl); ax.plot(m50.index, m50.values, color=BLUE, lw=1.1, label="50-day")
    ax.plot(m200.index, m200.values, color=GOLD, lw=1.1, label="200-day")
    for nm, v, col in lv: ax.axhline(v, color=col, lw=0.8, ls=(0, (4, 3))); ax.text(c.index[2], v, f" {nm} {v:,.0f}", color=col, fontsize=7.5, va="bottom")
    ih = c.idxmax(); ax.annotate(f"high {c.max():,.0f}", (ih, c.max()), xytext=(-40, -4), textcoords="offset points", fontsize=7.5, color=MUTE)
    ax.annotate(f"{c.iloc[-1]:,.0f}", (c.index[-1], c.iloc[-1]), xytext=(4, 0), textcoords="offset points", fontsize=8, color=INK, fontweight="bold", va="center")
    ax.set_title(f"{ttl}: daily close with 50- and 200-day averages", fontsize=8.8, color=INK, loc="left"); ax.legend(loc="upper left", fontsize=7.5, ncol=3); ax.tick_params(labelbottom=False)
    a2 = fig.add_subplot(gs[3 * k + 1], sharex=ax); a2.plot(r.index, r.values, color=BLUE, lw=0.9); a2.axhline(70, color=MUTE, lw=0.6, ls=":"); a2.axhline(30, color=MUTE, lw=0.6, ls=":")
    a2.set_ylim(10, 90); a2.set_yticks([30, 70]); a2.set_ylabel("RSI 14", fontsize=7.5); a2.tick_params(axis="x", labelsize=7.5)
    a2.annotate(f"{r.iloc[-1]:.0f}", (r.index[-1], r.iloc[-1]), xytext=(4, 0), textcoords="offset points", fontsize=7.5, color=BLUE, va="center")
    if k == 0: a2.tick_params(labelbottom=False)
EXT = svg(fig)

def _tr(x):
    return (f"<tr><td><b>{x['name']}</b></td><td class=n>{x['last']:,.2f}</td><td class=n>{x['ytd']:+.1f}%</td><td class=n>{x['v50']:+.1f}%</td><td class=n>{x['v200']:+.1f}%</td>"
            f"<td class=n>{x['slope50']:+.1f}%</td><td>{x['cross']}</td><td class=n>{x['rsi']:.0f}</td><td class=n>{x['off_hi']:+.1f}%</td><td class=n>{x['rv20']:.0f} / {x['rv1y']:.0f}</td></tr>")
TROWS = "".join(_tr(x) for x in TECH)
THROWS = "".join(f"<tr><td>{'Today' if i == 2 else dd(x['date'])}</td><td class=n>{x['ytd_pk']:+.1f}%</td><td class=n>{x['ytd']:+.1f}%</td><td class=n>{x['dd']:+.1f}%</td><td class=n>{x['v50']:+.1f}%</td>"
                 f"<td class=n>{x['v200']:+.1f}%</td><td class=n>{x['rsi']:.0f}</td><td class=n>{x['rv20']:.0f}%</td><td>{x['cross']}</td></tr>" for i, x in enumerate(THEN))

# ================= HTML =================
def pct(v, d=1, s=True): return "-" if v is None or (isinstance(v, float) and np.isnan(v)) else (f"{v:+.{d}f}%" if s else f"{v:.{d}f}%")
def dd(x): return pd.Timestamp(x).strftime("%b %d, %Y").replace(" 0", " ")
h126 = H[126]
ep_rows = "".join(f"<tr><td>{e['name']}</td><td>{dd(e['date'])}</td><td class=n>{pct(e['peak'])}</td><td class=m>{pd.Timestamp(e['peak_d']).strftime('%b %d')}</td><td class=n>{pct(e['ytd'])}</td>"
                  f"<td class=n>{pct(e['f21'])}</td><td class=n>{pct(e['f63'])}</td><td class=n><b>{pct(e['f126']) if e['f126'] is not None and not pd.isna(e['f126']) else 'live'}</b></td></tr>" for _, e in EP.sort_values(["year", "t"]).iterrows())
def hrow(lbl, a, b, fmt, j=H):
    return f"<tr><td>{lbl}</td>" + "".join(f"<td class=n><b>{fmt(j[h][a])}</b></td><td class='n m'>{fmt(j[h][b])}</td>" for h in hz) + "</tr>"
f1 = lambda v: f"{v:.1f}%"; fpp = lambda v: f"{v:+.1f}"
t3 = (hrow("Finished higher", "up", "normal_up", f1) + hrow("Beat SPY", "share_beat_spy", "normal_beat_spy", f1) + hrow("Median return minus SPY (pts)", "med_vs_spy", "normal_med_vs_spy", fpp))
cohort_cells = "".join(f"<div class='c{' tday' if r.today else ''}{'' if r.red_now else ' g'}'><b>{r.sym}</b><span>{pd.Timestamp(r.date).strftime('%b %d')}</span><i>peak {r.peak:+.0f}% · now {r.now:+.1f}%</i></div>" for r in C.itertuples())
n_red_now = int(C.red_now.sum()); n_fresh = int(C.fresh.sum())
SECT = {"Semis": "NVDA AVGO QCOM MCHP AMD MU INTC TXN ADI NXPI MRVL AMAT LRCX KLAC SMH SOXX", "Banks and brokers": "GS MS C JPM BAC WFC SCHW", "Industrials": "CAT ETN GE ROK CARR PCAR UPS DE HON",
        "Defense": "NOC LHX RTX GD LMT", "Gold and miners": "GLD IAU NEM FCX GDX", "Software and internet": "ORCL CDNS TEAM GOOG GOOGL SNPS", "Staples and defensives": "HSY WMT O NEE"}
_conf = C[C.red_now & ~C.today]
sect_txt = "; ".join(f"{k.lower()} ({', '.join(x for x in v.split() if x in set(_conf.sym))})" for k, v in SECT.items() if any(x in set(_conf.sym) for x in v.split()))
live_word = "intraday" if intraday else "closing"
qqq_state = ("below" if px_ytd < 0 else "above")

CSS = """
@page{size:Letter;margin:0}
:root{--ink:#1c2730;--mute:#5b6b76;--blue:#2C5468;--rule:#d7dfe4;--pale:#9fb0bb;--wash:#f3f6f8;--red:#9b2c20;--green:#1f6b41;--gold:#b07a1e}
*{box-sizing:border-box}
html,body{margin:0;background:#fff;color:var(--ink)}
body{font:10.6pt/1.5 'Segoe UI',Arial,sans-serif;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.page{width:8.5in;height:11in;padding:0.62in 0.72in 0.55in;position:relative;page-break-after:always;overflow:hidden}
.page:last-child{page-break-after:auto}
.mast{display:flex;justify-content:space-between;align-items:baseline;border-bottom:2px solid var(--blue);padding-bottom:5px;margin-bottom:16px}
.mast b{font:600 10pt 'Segoe UI';letter-spacing:.14em;color:var(--blue)}
.mast span{font-size:8.5pt;color:var(--mute);letter-spacing:.04em}
.foot{position:absolute;left:0.72in;right:0.72in;bottom:0.32in;display:flex;justify-content:space-between;border-top:1px solid var(--rule);padding-top:4px;font-size:7.6pt;color:var(--mute)}
h1{font:400 25pt/1.12 Georgia,'Times New Roman',serif;margin:6px 0 8px;text-wrap:balance;color:var(--ink)}
.dek{font:italic 12pt/1.45 Georgia,serif;color:var(--mute);margin:0 0 16px;max-width:6.4in}
h2{font:400 15pt/1.2 Georgia,serif;color:var(--blue);margin:2px 0 8px}
h3{font:600 8.4pt 'Segoe UI';letter-spacing:.12em;text-transform:uppercase;color:var(--mute);margin:16px 0 5px}
p{margin:0 0 9px;max-width:7.06in}
.answer{border-left:3px solid var(--blue);background:var(--wash);padding:11px 14px;margin:4px 0 14px;font:400 12.2pt/1.45 Georgia,serif}
.scqa{display:grid;grid-template-columns:1.1in 1fr;gap:5px 12px;margin:0 0 12px;font-size:10.2pt}
.scqa dt{font:600 8pt 'Segoe UI';letter-spacing:.1em;text-transform:uppercase;color:var(--blue);padding-top:2px}
.scqa dd{margin:0}
.tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:6px 0 12px}
.tile{border:1px solid var(--rule);padding:8px 10px}
.tile i{display:block;font-style:normal;font-size:7.8pt;color:var(--mute);letter-spacing:.03em}
.tile b{display:block;font:400 17pt/1.15 Georgia,serif;margin:3px 0 1px;font-variant-numeric:tabular-nums}
.tile small{font-size:7.8pt;color:var(--mute)}
.pts{margin:0;padding:0;list-style:none}
.pts li{display:grid;grid-template-columns:22px 1fr;margin:0 0 8px}
.pts li span{font:600 9pt 'Segoe UI';color:var(--blue)}
.ex{margin:10px 0 4px}
.ex .t{font:600 9.2pt 'Segoe UI';color:var(--ink)}
.ex .s{font-size:9pt;color:var(--mute);margin:1px 0 5px}
.ex svg{width:100%;height:auto;display:block}
.src{font-size:7.6pt;color:var(--mute);margin:3px 0 12px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:8.9pt;margin:2px 0}
th{font:600 7.7pt 'Segoe UI';letter-spacing:.04em;color:var(--mute);text-align:left;border-bottom:1px solid var(--pale);padding:4px 5px;vertical-align:bottom}
td{padding:3px 5px;border-bottom:1px solid #edf1f3;vertical-align:top}
td small{display:block;color:var(--mute);font-size:7.4pt}
.n{text-align:right}.m{color:var(--mute)}
tr.sum td{font-size:8pt;color:var(--mute);border-bottom:1px solid var(--pale);padding-bottom:6px}
th.n{text-align:right}
.verdict{display:inline-block;font:600 8pt 'Segoe UI';letter-spacing:.08em;padding:2px 8px;border-radius:2px;background:#f6dbd7;color:var(--red)}
.ok{background:#dcefe3;color:var(--green)}
.grid{display:grid;grid-template-columns:repeat(8,1fr);gap:4px;margin:6px 0 4px}
.c{border:1px solid var(--rule);padding:3px 5px;font-size:7pt;line-height:1.25}
.c b{display:block;font-size:9pt}.c span{color:var(--mute)}.c i{display:block;font-style:normal;color:var(--mute)}
.c.tday{border-color:var(--gold);background:#fbf4e6}.c.g{opacity:.55}
.two{display:grid;grid-template-columns:1fr 1fr;gap:18px}
.box{border:1px solid var(--rule);padding:10px 12px;font-size:9.2pt}
.box p{font-size:9.2pt;margin-bottom:6px}
"""

def page(n, body):
    return (f"<section class=page><div class=mast><b>ALPHAQUERY INTELLIGENCE</b><span>{CODE} &nbsp;·&nbsp; Event study &nbsp;·&nbsp; {dd(SD)}</span></div>{body}"
            f"<div class=foot><span>AQI · AlphaQuery Intelligence · internal research, not investment advice</span><span>{n}</span></div></section>")

P1 = page(1, f"""
<h1>Up 20%, Back to Zero: The Round Trip Predicts Size, Not Direction</h1>
<p class=dek>QQQ was up 24% in early October. Today it is back at last year's close. Twenty-eight years of large caps show that the next six months tend to be bigger than usual, and no more likely to go up.</p>
<div class=answer>A completed year-to-date round trip (up 20% or more, then negative in the fourth quarter) carries no directional edge over the next 126 sessions under any yardstick we tried. Most of the apparent outperformance against SPY is the survivorship of today's largest names. What remains depends on how the baseline is drawn, and it has vanished since 2020. The one thing the signal does predict is a larger move, which option prices may already charge for.</div>
<dl class=scqa>
<dt>Situation</dt><dd>QQQ closed at +{pk26:.1f}% year-to-date on {dd(pk26d)}, its high-water mark for 2026.</dd>
<dt>Complication</dt><dd>Six weeks later it has given all of it back. At {last_raw:.2f} ({live_word}, {asof}) it is {px_ytd:+.2f}% on price, {'below' if px_ytd < 0 else 'just above'} the 2025 close of {raw0:.2f}, and {tr_ytd:+.2f}% with dividends.</dd>
<dt>Question</dt><dd>When a 20% year-to-date gain turns red in the fourth quarter, what happens over the next 126 sessions?</dd>
<dt>Answer</dt><dd>Nothing you can lean on directionally. Across {h126['n']} completed cases from {N126} names, {NM['W']['up']:.1f}% finished higher against {min(UPN):.1f}% to {max(UPN):.1f}% for the same names normally, whichever yardstick is used. <span class=verdict>FAILS THE HOUSE TEST · NO TRADE</span></dd>
</dl>
<div class=tiles>
<div class=tile><i>QQQ year-to-date now</i><b>{px_ytd:+.2f}%</b><small>price · {tr_ytd:+.2f}% total return</small></div>
<div class=tile><i>QQQ's own cases</i><b>2</b><small>2000: {pct(EP[(EP.t=='QQQ')&(EP.year==2000)].f126.iloc[0],0)} · 2018: {pct(EP[(EP.t=='QQQ')&(EP.year==2018)].f126.iloc[0],0)}</small></div>
<div class=tile><i>Pooled, finished higher</i><b>{NM['W']['up']:.1f}%</b><small>vs {min(UPN):.1f}–{max(UPN):.1f}% normal</small></div>
<div class=tile><i>Pooled, beat SPY</i><b>{NM['W']['beat']:.1f}%</b><small>vs {min(BTN):.1f}–{max(BTN):.1f}% normal</small></div>
</div>
<h3>Why: three findings</h3>
<ul class=pts>
<li><span>1</span><div><b>The indexes are anecdotes pointing both ways.</b> QQQ's two cases lost 60% (2000) and gained 23% (2018) over the next 126 sessions. The Nasdaq-100 since 1985 adds 1987 (+38%). The SOX since 1994 has {sx['n']} cases, {sx['up']:.0f}% of them higher against a {sx['normal_up']:.0f}% normal. None comes near ten independent episodes.</div></li>
<li><span>2</span><div><b>Pooled across 322 names: no directional edge, and the relative edge depends on the yardstick.</b> Against SPY, round-tripped names beat it {NM['W']['beat']:.1f}% of the time. That is {NM['E']['beat']-NM['E']['normal_beat']:+.1f} pts over each name's long-run rate, under the 5-point bar, and {NM['C']['beat']-NM['C']['normal_beat']:+.1f} pts over the rate known at the time. Since 2020 it is about zero. Fresh crosses like QQQ's have lagged SPY since 2020 ({FP['beat']:.0f}% against {FP['nE']:.0f}% normal).</div></li>
<li><span>3</span><div><b>What the round trip does predict is a larger move.</b> The median 126-session move was {JA['med_abs']:.1f}% against {JA['normal_med_abs']:.1f}% for the same names, and {JA['share_big30']:.0f}% of cases moved more than 30% against {JA['normal_big30']:.0f}%. That held in {JA['years_absmove_above']} of {JA['years']} years. This is volatility clustering: a view on volatility, not yet tested against implied volatility.</div></li>
</ul>
""")

P2 = page(2, f"""
<h2>1 · Where QQQ stands today</h2>
<p>The round trip has two halves: a close of at least +20% year-to-date, then a close below the previous year's last close, both in the same calendar year. QQQ completed the first half on May 29 and peaked at +{pk26:.1f}% on {dd(pk26d)}. {'The second half completed at today' + chr(39) + 's close.' if (px_ytd < 0 and not intraday) else 'The second half is now a matter of a few dollars.'} On price, QQQ completes the round trip with a close below <b>{raw0:.2f}</b>. On total return, which credits the dividends paid this year (about {tr_ytd-px_ytd:.1f} pts), the line is about <b>{tr_line:.2f}</b>. The pooled study and the Query Machine use the total-return basis.</p>
<div class=ex><div class=t>Exhibit 1 · QQQ's year-to-date path: 2026 against the two years it completed a round trip</div>
<div class=s>2026 traces 2000 in shape but not depth. In 2000 QQQ had been red since April and was 5.1% down at its Oct 2 signal close; in 2018 it crossed zero on Dec 19 and finished the year at −0.1%.</div>
{EX1}</div>
<div class=src>Source: Yahoo Finance adjusted closes (dividends reinvested), QQQ from Mar 1999. Latest point {live_word} as of {asof}. AQI calculations.</div>
<p>{('QQQ closed below the price line today. On the total-return basis it' + (' also crossed.' if tr_ytd < 0 else ' is still ' + f'{tr_ytd:+.2f}%' + ', so the pooled-study version of the condition is days away at most.')) if (px_ytd < 0 and not intraday) else ('QQQ is trading ' + qqq_state + ' the price line as of ' + asof + '. The close decides it.')} That makes the question live, but it does not make it answerable from QQQ alone. QQQ has traded through only two complete calendar-year round trips since it listed in 1999.</p>
<h3>How the condition is defined</h3>
<p style="font-size:9.6pt">YTD = close against the previous year's last close. Peak = the best year-to-date close earlier in the same year, strictly before the signal day. The signal fires on the first session in October to December whose close is below zero year-to-date after such a peak (or at or below a stated level, such as +2%). Forward returns run from that close. The Query Machine condition <code>ytd_round</code> is live on the research site and reads the desk's question exactly as written, with 126 days taken as 126 trading sessions.</p>
""")


_q_below200 = TQ["v200"] < 0
PT1 = page(0, f"""
<h2>0 · The technical picture</h2>
<p>The round-trip study is about the calendar; the chart says where price sits. QQQ is {TQ['off_hi']:+.1f}% from its 52-week high and {TQ['v200']:+.1f}% {'below' if _q_below200 else 'above'} its 200-day average of {TQ['m200']:,.0f}. The 50-day average is {'falling' if TQ['slope50'] < 0 else 'rising'} ({TQ['slope50']:+.1f}% over 20 sessions) and sits {TQ['cross'].replace('50d ', '').replace(' 200d', ' the 200-day')}. Fourteen-day RSI is {TQ['rsi']:.0f}{', oversold territory' if TQ['rsi'] < 30 else (', approaching oversold' if TQ['rsi'] < 40 else '')}. The SOX is {TS['off_hi']:+.1f}% from its high and {TS['v200']:+.1f}% against its 200-day, with RSI at {TS['rsi']:.0f}. Realized volatility has stepped up: QQQ's 20-day figure is {TQ['rv20']:.0f}% against {TQ['rv1y']:.0f}% over the past year, and the SOX's is {TS['rv20']:.0f}% against {TS['rv1y']:.0f}%.</p>
<div class=ex><div class=t>Exhibit 0 · QQQ and the SOX: price, trend and momentum over the past 300 sessions</div>
<div class=s>Dashed red = the 2025 close, the line that decides the round trip. Lower panels: 14-day RSI with 30 and 70 marked.</div>
{EXT}</div>
<div class=src>Source: Yahoo Finance daily closes (unadjusted), {live_word} as of {asof}. Moving averages and Wilder RSI computed by AQI.</div>
""")

PT2 = page(0, f"""
<div class=ex style="margin-top:0"><div class=t>Exhibit 0 · Technical readings</div>
<div class=s>Trend (price against the 50- and 200-day averages and the 50-day's 20-session slope), momentum (RSI 14), damage (distance from the 52-week high) and volatility (20-day against one-year realized, annualized).</div>
<table><tr><th>Instrument</th><th class=n>Last</th><th class=n>YTD</th><th class=n>vs 50d</th><th class=n>vs 200d</th><th class=n>50d slope</th><th>Averages</th><th class=n>RSI</th><th class=n>Off 52w high</th><th class=n>Vol 20d / 1y</th></tr>{TROWS}</table></div>
<div class=src>Source: Yahoo Finance unadjusted daily closes, {live_word} as of {asof}. AQI calculations.</div>
<div class=ex><div class=t>Exhibit 0 · QQQ at its round-trip signals: then and now</div>
<div class=s>The technical state of QQQ on the day each round trip completed, against today. Adjusted closes, so levels differ slightly from the readings above.</div>
<table><tr><th>Signal</th><th class=n>YTD peak</th><th class=n>YTD at signal</th><th class=n>From 52w high</th><th class=n>vs 50d</th><th class=n>vs 200d</th><th class=n>RSI</th><th class=n>Vol 20d</th><th>Averages</th></tr>{THROWS}</table></div>
<div class=src>Source: Yahoo Finance adjusted closes. AQI calculations. Forward results: 2000 {pct(EP[(EP.t=='QQQ')&(EP.year==2000)].f126.iloc[0],0)} and 2018 {pct(EP[(EP.t=='QQQ')&(EP.year==2018)].f126.iloc[0],0)} over 126 sessions.</div>
<h3>Levels that matter for QQQ</h3>
<table><tr><th style="width:34%">Level</th><th class=n style="width:14%">Price</th><th>Why it matters</th></tr>
<tr><td>2025 close (price basis)</td><td class=n>{raw0:,.2f}</td><td>The round-trip line on price. A close below completes the condition on the basis most charts show.</td></tr>
<tr><td>Total-return zero line</td><td class=n>{tr_line:,.2f}</td><td>The line the pooled study uses; it credits this year's dividends.</td></tr>
<tr><td>200-day average</td><td class=n>{TQ['m200']:,.2f}</td><td>The long-trend reference. In 2000 QQQ was {THEN[0]['v200']:+.0f}% against it at the signal; in 2018, {THEN[1]['v200']:+.0f}%.</td></tr>
<tr><td>2026 closing low ({dd(TQ['low26_d'])})</td><td class=n>{TQ['low26']:,.2f}</td><td>The year's floor. A close below it would turn the round trip into a new low for the year.</td></tr>
</table>
<p style="margin-top:10px"><b>Read:</b> the technical damage is real, with price under the 2025 close, a {'falling' if TQ['slope50'] < 0 else 'flattening'} 50-day and volatility well above its one-year norm. But the two prior QQQ signals came from very different technical states and went opposite ways, so the chart adds context, not an edge. A technical view on QQQ needs its own tested rule (the desk's MA-stretch and fade work), and the stretch reading here is an input to that work, not a substitute for it.</p>
""")

P3 = page(3, f"""
<h2>2 · QQQ and the indexes: four market years, two directions</h2>
<p>Widening the lens to the Nasdaq-100 (from 1985), the Nasdaq Composite (from 1971) and the S&amp;P 500 (from 1950) adds history but not much independent evidence. Every completed round trip lands in one of four years: 1987, 1998, 2000 and 2018. Three of the four rallied hard over the next six months. The fourth, 2000, was the middle of the dot-com bust.{LIVE_IDX}</p>
<div class=ex><div class=t>Exhibit 2 · The next 126 sessions after each index round trip, one line per market year</div>
<div class=s>The directions disagree, but every move was large. The smallest absolute 126-session move among these episodes was {MINABS:.0f}%.</div>
{EX2}</div>
<div class=src>Source: Yahoo Finance adjusted closes for QQQ; price indexes for ^NDX, ^IXIC and ^GSPC. One line per year: QQQ where it exists, otherwise the Nasdaq-100, then the Composite, then the S&amp;P 500. AQI calculations.</div>
<div class=ex><div class=t>Exhibit 3 · Every index round trip since 1950</div>
<div class=s>Signal = the first Q4 close below zero year-to-date after a +20% year-to-date close earlier in the year. The Nasdaq-100 price index peaked just under +20% in 2018, so only QQQ (with dividends) qualifies that year.</div>
<table><tr><th>Index</th><th>Signal</th><th class=n>YTD peak</th><th>on</th><th class=n>YTD at signal</th><th class=n>+21</th><th class=n>+63</th><th class=n>+126</th></tr>{ep_rows}</table></div>
<div class=src>Source: Yahoo Finance. AQI calculations. Forward columns are sessions after the signal close.</div>
<p><b>Read:</b> four market years, three sharply up and one sharply down, settle nothing about direction. The house test needs at least 10 independent episodes, so the test has to be pooled across names.</p>
""")


def _drows(t):
    d = DEEP[t]; r = ""
    for e in d["eps"]:
        r += (f"<tr><td>{d['name'] if e is d['eps'][0] else ''}</td><td>{dd(e['date'])}</td><td class=n>{pct(e['peak'])}</td><td class=m>{pd.Timestamp(e['peak_d']).strftime('%b %d')}</td>"
              f"<td class=n>{pct(e['ytd'])}</td><td class=n>{pct(e['f21'])}</td><td class=n>{pct(e['f63'])}</td><td class=n><b>{pct(e['f126']) if e['f126'] is not None else 'live'}</b></td></tr>")
    r += (f"<tr class=sum><td colspan=5>{d['name']}: {d['n']} complete · {d['up']:.0f}% finished higher against {d['normal_up']:.0f}% on any Q4 session · "
          f"median {d['med']:+.1f}% against {d['normal_med']:+.1f}%</td><td colspan=3 class=n>median size {d['abs']:.0f}% vs {d['normal_abs']:.0f}% normal</td></tr>")
    return r
gb_rows = "".join(f"<tr><td>{dd(e['date'])}</td><td class=n>{pct(e['peak'],0)}</td><td class=n>{pct(e['ytd'])}</td><td class=n>{(1 - e['ytd'] / e['peak']) * 100:.0f}%</td>"
                  f"<td class=n>{pct(e['f63']) if e['f63'] is not None else 'live'}</td><td class=n><b>{pct(e['f126']) if e['f126'] is not None else 'live'}</b></td></tr>" for e in SOXG)
sox_live = any(e["f126"] is None and e["year"] == 2026 for e in SOXG)
nd_state = "below" if nd["now"] < 0 else "above"

P3A = page(4, f"""
<h2>3 · The Nasdaq-100 and the SOX, to the start of their data</h2>
<p>The Nasdaq-100 price index runs from {dd(nd['start'])} and the PHLX Semiconductor index (SOX) from {dd(sx['start'])} in this data. Both get the same rule: the first fourth-quarter close below zero year-to-date after a close of at least +20% earlier in the year. The Nasdaq-100 has completed it {nd['n']} times in {2026 - nd['start'].year} years{' and is doing it again today' if len(nd['eps']) > nd['n'] else ''}. The SOX has completed it {sx['n']} times in {2026 - sx['start'].year}.</p>
<p><b>Today:</b> the Nasdaq-100 is {nd['now']:+.2f}% year-to-date on price after a +{nd['peak']:.1f}% peak on {dd(nd['peak_d'])}, which puts it {nd_state} the line. It has no dividend cushion, so it crosses before QQQ does. The SOX is <b>not</b> in a round trip at {sx['now']:+.1f}% year-to-date. But it has given back <b>{sox_gb:.0f}%</b> of a +{sx['peak']:.0f}% peak from {dd(sx['peak_d'])}, which is a different and rarer condition (next page).</p>
<div class=ex><div class=t>Exhibit 4 · Every Nasdaq-100 and SOX round trip, with each index's own normal</div>
<div class=s>Normal = the share of all fourth-quarter sessions in that index's history that finished higher 126 sessions later. The Query Machine counts 1987 (Nasdaq-100) and 2012 (SOX) twice because each produced two episodes within one year; the year is the independent unit here.</div>
<table><tr><th>Index</th><th>Signal</th><th class=n>YTD peak</th><th>on</th><th class=n>YTD at signal</th><th class=n>+21</th><th class=n>+63</th><th class=n>+126</th></tr>{_drows('^NDX')}{_drows('^SOX')}</table></div>
<div class=src>Source: Yahoo Finance index closes (price, no dividends): ^NDX from Oct 1985, ^SOX from May 1994. Cross-checked against the Query Machine ytd_round condition, whose episode lists match once collapsed to one per year. AQI calculations.</div>
<p><b>Read:</b> the SOX finished higher in {sx['up']:.0f}% of its cases against a {sx['normal_up']:.0f}% normal. On {sx['n']} cases that is not evidence, since one different year would erase it. The Nasdaq-100's {nd['n']} cases split one up and one down. Neither index can reach the house minimum of 10 episodes on its own history. Both show the same signature as the pooled sample: the median move after a round trip ({sx['abs']:.0f}% for the SOX, {nd['abs']:.0f}% for the Nasdaq-100) is well above each index's normal ({sx['normal_abs']:.0f}% and {nd['normal_abs']:.0f}%).</p>
""")

P3B = page(5, f"""
<h2>4 · The SOX's real question: {'an' if str(round(sox_gb)).startswith('8') or round(sox_gb) in (11, 18) else 'a'} {sox_gb:.0f}% giveback</h2>
<p>The SOX doubled into June and has spent five months returning most of it. The round-trip rule does not capture that, because the index is still up on the year. The closer condition is a giveback from the peak: a year-to-date gain of at least +40% at its peak, cut to a quarter of that peak or less in the fourth quarter. The SOX meets it {'on the latest bar' if sox_live else 'this quarter'}. Since 1994 it has done so in only two other years.</p>
<div class=ex><div class=t>Exhibit 5 · SOX year-to-date: 2026 against its two giveback analogs</div>
<div class=s>1997 and 2000 both peaked high and gave back most of the gain by the fourth quarter. They then went separate ways.</div>
{EXS}</div>
<div class=src>Source: Yahoo Finance ^SOX closes (price index). Latest point {live_word} as of {asof}. AQI calculations.</div>
<div class=two>
<div><div class=ex style="margin-top:0"><div class=t>Exhibit 6 · SOX giveback episodes (peak ≥ +40% YTD, now ≤ ¼ of the peak, Q4)</div>
<table><tr><th>Signal</th><th class=n>Peak</th><th class=n>YTD</th><th class=n>Given back</th><th class=n>+63</th><th class=n>+126</th></tr>{gb_rows}</table></div>
<div class=src>Source: Yahoo Finance. AQI calculations. Two completed cases are an anecdote, not a test.</div></div>
<div class=box><h3 style="margin-top:0">Semis, pooled back to {semi['first']}</h3><p>The 16 semiconductor names and ETFs in the universe (NVDA, AMD, AVGO, QCOM, TXN, INTC, MU, AMAT, LRCX, KLAC, ADI, MCHP, NXPI, MRVL, SMH, SOXX) supply <b>{semi['n']}</b> completed round trips from {semi['names']} names in {semi['years']} years. At +126 sessions: {semi['up']:.0f}% finished higher against {semi['normal_up']:.0f}% normal, and {semi['beat']:.0f}% beat the S&amp;P against {semi['normal_beat']:.0f}% for the same names' long-run normal. The median excess over normal was {semi['med_ex']:+.1f} pts, with {semi['yrs_above']} of {semi['yrs']} years above (p {semi['p_yrs']:.2f}). Since 2020 it was {semi['post']:+.1f} pts on {semi['n_post']} cases. The beat-the-S&amp;P gap ({semi['beat']-semi['normal_beat']:+.1f} pts) {'clears' if semi['beat']-semi['normal_beat'] >= 5 else 'misses'} the 5-point bar but not significance (p {semi['p_beat']:.2f} on cases, {semi['p_yrs']:.2f} on years). <span class=verdict>FAIL</span></p></div>
</div>
<p style="margin-top:10px"><b>Read:</b> semis do not change the answer. The group's round trips look like everyone else's: a big move, with no reliable direction once each name is measured against its own normal. For the SOX's {sox_gb:.0f}% giveback specifically, history offers two cases that ended {pct(SOXG[0]['f126'],0)} and {pct(SOXG[1]['f126'],0)} six months later.</p>
""")

def _yrow(k, lbl, sub=None):
    a = NM[k] if sub is None else NM[k]["fresh"]
    upc = (f"<td class=n>{a['up']:.1f}</td><td class='n m'>{a['normal_up']:.1f}</td>" if sub is None else f"<td class=n>{a['up']:.1f}</td><td class='n m'>-</td>")
    post = (f"{a['post2020_ex']:+.1f}" if sub is None else "")
    return (f"<tr><td>{lbl}</td>{upc}<td class=n><b>{a['beat']:.1f}</b></td><td class='n m'>{a['normal_beat']:.1f}</td><td class=n>{a['beat']-a['normal_beat']:+.1f}</td>"
            f"<td class=n>{a['med_ex']:+.1f}</td><td class=n>{a['years_above']}/{a['years']} · {a['p_years']:.2f}</td><td class=n>{post}</td></tr>")
YROWS = (_yrow("W", "Window: start of data to the year after") + _yrow("E", "Long-run: all years except the event year and next") + _yrow("C", "Real-time: windows finished before the signal")
         + f"<tr class=sum><td colspan=9>Fresh crosses only (red for the first time in Q4, n {NM['E']['fresh']['n']})</td></tr>" + _yrow("E", "Long-run", 1) + _yrow("C", "Real-time", 1))

P4 = page(6, f"""
<h2>5 · Pooled: no direction, and a relative edge that depends on the yardstick</h2>
<p>The Range-Close universe (the 250 largest US stocks and 75 liquid ETFs) supplies {J0['n_events']} round trips from {E.sym.nunique()} names over {E.year.nunique()} years, one per name per year from 1999 to 2026. Of these, {h126['n']} have a full 126 sessions of forward data. Raw, they look like a buy: a median {h126['med_raw']:+.1f}% over 126 sessions, {h126['med_vs_spy']:+.1f} pts ahead of SPY, {h126['years_beat_spy']} of {h126['years']} years ahead.</p>
<p>These are today's largest names, so they beat SPY on ordinary days too. Each event is measured against the same name three ways. The <b>window</b> normal uses sessions from the start of the data to the year after the event. The <b>long-run</b> normal uses every year except the event year and the next, so no forward window overlaps the event. The <b>real-time</b> normal uses only windows that had finished before the signal, which is what a trader could have known.</p>
<div class=ex><div class=t>Exhibit 7 · The round trip at +126 sessions against three yardsticks</div>
<div class=s>Finishing higher never beats normal. Beating SPY looks better than normal only against the long-run yardstick.</div>
{EX4}</div>
<div class=src>Source: Yahoo Finance adjusted closes, 1998 to {dd(SD)}. Normals are each name's own Oct to Dec sessions, averaged across events. AQI calculations.</div>
<div class=ex><div class=t>Exhibit 8 · Scorecard at +126 sessions: round trip (bold) against each yardstick (grey)</div>
<table><tr><th>Yardstick</th><th class=n colspan=2>Finished higher, %</th><th class=n colspan=3>Beat SPY, % · gap</th><th class=n>Median excess, pts</th><th class=n>Years above · p</th><th class=n>2020+, pts</th></tr>{YROWS}</table></div>
<div class=src>Years-above p = Wilcoxon signed-rank test on each year's average excess over normal (the year is the independent unit). AQI calculations.</div>
<div class=box style="margin-top:4px"><h3 style="margin-top:0">More history: back to 1980</h3><p>{N80['W']['n']} complete cases over {N80['W']['years']} years. Finished higher: {N80['W']['up']:.1f}% against {N80['W']['normal_up']:.1f}–{max(N80[k]['normal_up'] for k in ('W','E','C')):.1f}% normal. Beat the benchmark: {N80['E']['beat']-N80['E']['normal_beat']:+.1f} pts against the long-run normal ({N80['E']['years_above']} of {N80['E']['years']} years, p {N80['E']['p_years']:.3f}) but {N80['C']['beat']-N80['C']['normal_beat']:+.1f} pts against the real-time normal (p {N80['C']['p_beat']:.2f}). Since 2020: {N80['E']['post2020_ex']:+.1f} pts. Before 1993 the benchmark is the S&amp;P price index, which flatters the names by roughly 1 to 2 pts per 126 sessions, so the long-run residual here is an upper bound.</p></div>
""")

P5 = page(7, f"""
<h2>6 · Fresh crosses, year by year, and since 2020</h2>
<p>{(E.dropna(subset=['r126']).fresh == False).sum()} of the {h126['n']} cases were already red at the end of September; many names drift below zero over the summer. The {NM['E']['fresh']['n']} <b>fresh crosses</b>, which turn red for the first time in Q4 as QQQ is doing, are the closer comparison. They beat SPY {NM['E']['fresh']['beat']:.1f}% of the time against a {NM['E']['fresh']['normal_beat']:.1f}% long-run normal ({NM['E']['fresh']['beat']-NM['E']['fresh']['normal_beat']:+.1f} pts, years p {NM['E']['fresh']['p_years']:.2f}). Against the real-time normal of {NM['C']['fresh']['normal_beat']:.1f}%, the gap is {NM['C']['fresh']['beat']-NM['C']['fresh']['normal_beat']:+.1f} pts (p {NM['C']['fresh']['p_years']:.2f}). <b>Since 2020 they have lagged:</b> {FP['n']} fresh crosses beat SPY {FP['beat']:.0f}% of the time against {FP['nE']:.0f}% normal, with a median excess of {FP['exE']:+.1f} pts.</p>
<div class=ex><div class=t>Exhibit 9 · Average +126-session excess over each name's long-run normal, by signal year (all cases)</div>
<div class=s>{YB_UP} of {YB_N} years are positive. A few dislocations (2001, 2011, 2023) carry most of the total; 2019 and the 2020–21 cohorts went the other way. The small labels give the number of cases in each year.</div>
{EX5}</div>
<div class=src>Source: Yahoo Finance adjusted closes. Excess = (name return − SPY return) minus the name's median excess over SPY on its same-month sessions outside the event year and the next. Bars clipped at ±40 pts. AQI calculations.</div>
<div class=two>
<div class=box><h3 style="margin-top:0">A looser trigger does not help</h3><p>Relaxing "now negative" to "now at or below +2%" gives {J2['n_events']} events ({J2['h']['126']['n']} complete). Beat SPY: {N2['E']['beat']:.1f}% against {N2['E']['normal_beat']:.1f}% long-run ({N2['E']['beat']-N2['E']['normal_beat']:+.1f} pts, p {N2['E']['p_beat']:.2f}) and {N2['C']['normal_beat']:.1f}% real-time ({N2['C']['beat']-N2['C']['normal_beat']:+.1f}). Since 2020: {N2['E']['post2020_ex']:+.1f} pts.</p></div>
<div class=box><h3 style="margin-top:0">The house test</h3><p>At least 10 episodes, at least 5 pts over base on the odds of finishing higher, and p &lt; 0.10. Finishing higher runs {min(NM[k]['up']-NM[k]['normal_up'] for k in ('W','E','C')):+.1f} to {max(NM[k]['up']-NM[k]['normal_up'] for k in ('W','E','C')):+.1f} pts against the three yardsticks. <span class=verdict>FAIL</span></p>
<p>The relative read clears 5 pts only for fresh crosses against the long-run normal ({NM['E']['fresh']['beat']-NM['E']['fresh']['normal_beat']:+.1f} pts; p {NM['E']['fresh']['p_years']:.2f} on years, {NM['F']['fresh']['p_years']:.2f} if the event years are left in). It disappears against the real-time normal, it has reversed since 2020, and it emerged from more than a dozen variants. That makes it a hypothesis to pre-register with the Research Referee, not a trade.</p></div>
</div>
""")

P6 = page(8, f"""
<h2>7 · What the round trip does predict: a bigger move</h2>
<p>A name that rallies 20% and gives it all back within one year is, almost by definition, a name in a volatile spell, and volatility persists. The pooled sample confirms it. The size of the next 126-session move is larger than the same name's normal, in most years and since 2020. The direction is not.</p>
<div class=ex><div class=t>Exhibit 10 · Size of the next 126-session move: round trip against the same names' normal</div>
<div class=s>Larger moves in both directions. Falls of more than 30% are a little more common ({JA['share_down30']:.1f}% against {JA['normal_down30']:.1f}%), but so are rallies of the same size.</div>
{EX6}</div>
<div class=src>Source: Yahoo Finance adjusted closes. Normal = all same-month sessions of the same name through the year after the event. {JA['n']} complete cases; {JA['years_absmove_above']} of {JA['years']} years above normal (Wilcoxon p &lt; 0.001); since 2020 median {JA['post2020_med_abs']:.1f}% against {JA['post2020_normal']:.1f}%. AQI calculations.</div>
<p><b>The caveat is the whole question.</b> Implied volatility rises after a selloff for the same reason realized volatility does. A larger move than the name's own all-years normal is not the same as a larger move than the options market is charging for today. That comparison, realized 126-session moves after a round trip against implied volatility at the signal, has not been run. Until it is, the magnitude finding is a description and not a trade. The Query Machine's option-structure mode prices the structures against live chains, but the test comes first.</p>
<h3>Where this leaves QQQ</h3>
<p>For QQQ the history and the pooled sample agree. Do not expect direction from the round trip. Do expect a large next six months: QQQ's two cases moved −60% and +23%, and the index years moved at least {MINABS:.0f}% either way. Any QQQ view has to come from somewhere else, such as the desk's tested fade rules, its MA-stretch reads or its regime work. It cannot come from the fact that the year's gain is gone.</p>
<h3>Method and data notes</h3>
<p style="font-size:8.6pt;line-height:1.45">Universe: web/data/rangeclose_universe.json (250 stocks and 75 ETFs; 322 with data) (SPY and QQQ among the ETFs). Yahoo Finance adjusted daily closes from 1998. One event per name per year: the first Oct to Dec session meeting the condition. Forward returns are close to close at +21, +63 and +126 sessions, raw and minus SPY over the same sessions. Normals use each name's own Oct to Dec sessions on three yardsticks: window (start of data through the year after the event), long-run (all years except the event year and the next) and real-time (only forward windows completed before the signal). The size-of-move normal uses the window yardstick, which is conservative. The 1980 run splices the S&amp;P 500 price index in before SPY (Jan 1993), with no dividends, so its pre-1993 benchmark comparisons flatter the names by roughly 1 to 2 pts per 126 sessions. Tests: a binomial test against normal (events are not independent, so this is shown for reference only) and a Wilcoxon test on each year's average excess (the honest sample). <b>Survivorship:</b> the universe is today's largest names, so every comparison is against the same names' own baseline and not against SPY alone. Independent QC (Nov 20) reproduced every figure and prompted the three-yardstick and fresh-cross reads. Scripts: ytd_roundtrip_pooled.py, ytd_roundtrip_brief.py. Query Machine condition: ytd_round. This note is research only. It carries no size, no structure and no desk route.</p>

""")

P7 = page(9, f"""
<h2>8 · The 2026 cohort and what would change the read</h2>
<p>{len(C)} names in the universe have been negative year-to-date in this fourth quarter after a +20% peak earlier in 2026, and {n_red_now} of them still are. Only {n_fresh} turned red for the first time in Q4, as QQQ is doing. The rest (most of the Oct 1 group) were already red at the end of September. {n_today} triggered on the latest {live_word} bar, outlined in gold below{', and they need a confirmed close' if intraday else ''}. Confirmed and still red, by group: {sect_txt}. Pairs such as GOOG/GOOGL, GLD/IAU and QQQ/QQQM are one exposure each. The cohort's forward record is the next out-of-sample read: its +63-session windows complete between late December and February 2027, and its +126-session windows between April and May 2027.</p>
<div class=ex><div class=t>Exhibit 11 · The 2026 Q4 round-trip cohort (signal date · YTD peak · YTD now)</div>
<div class=s>Gold outline = triggered on the latest bar. Faded = back above zero year-to-date since the signal.</div>
<div class=grid>{cohort_cells}</div></div>
<div class=src>Source: Yahoo Finance adjusted closes, {live_word} as of {asof}. Range-Close universe (web/data/rangeclose_universe.json). AQI calculations.</div>
<h3>Tripwires</h3>
<table><tr><th style="width:28%">Event</th><th style="width:36%">What it means</th><th>What we do</th></tr>
<tr><td>QQQ closes below {raw0:.2f} (price) or about {tr_line:.2f} (total return)</td><td>The round trip is complete; this becomes QQQ's third case.</td><td>Nothing directional. The condition fails the house test, so there is no size and no structure.</td></tr>
<tr><td>Implied volatility test run (realized moves after a round trip against implied volatility at the signal)</td><td>Shows whether the magnitude finding beats the price of options.</td><td>If realized beats implied by a margin that passes the payoff route, refer it to the Query Machine option mode for a defined-risk structure. If it does not, close the file.</td></tr>
<tr><td>The 2026 cohort's +63 read, Dec 2026 to Feb 2027</td><td>The first out-of-sample check of the post-2020 null.</td><td>Treat 2026 as one more year (one observation, duplicates removed). Re-open only if the year-level test then clears the house bar.</td></tr>
</table>
""")

html = f"<!doctype html><html lang=en><head><meta charset=utf-8><title>The YTD Round Trip</title><style>{CSS}</style></head><body>{P1}{P2}{PT1}{PT2}{P3}{P3A}{P3B}{P4}{P5}{P6}{P7}</body></html>"
import re as _re, itertools as _it
_pc, _sc, _xc = _it.count(1), _it.count(1), _it.count(1)          # sequential page / section / exhibit numbers in reading order
html = _re.sub(r"(<div class=foot><span>[^<]*</span><span>)\d+(</span>)", lambda m: m.group(1) + str(next(_pc)) + m.group(2), html)
html = _re.sub(r"<h2>\d+ ·", lambda m: f"<h2>{next(_sc)} ·", html)
html = _re.sub(r"Exhibit \d+ ·", lambda m: f"Exhibit {next(_xc)} ·", html)
out_h = BASE / f"reports/{CODE}_YTD_RoundTrip.html"; out_p = out_h.with_suffix(".pdf")
out_h.write_text(html, encoding="utf-8")
with tempfile.TemporaryDirectory() as prof:
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--no-pdf-header-footer", "--virtual-time-budget=4000",
                    f"--print-to-pdf={out_p}", out_h.resolve().as_uri()], check=True, capture_output=True, timeout=120)
print("saved", out_h, out_p)
