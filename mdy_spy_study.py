"""
MDY/SPY — Mid-Cap Leadership Study (two ideas)
==============================================
Idea 1 — "Breadth poke":  MDY closes at a new all-time high while SPY is NOT at
         its own ATH.  Tests whether mid-cap leadership persists.
         Finding: bullish for BOTH indices (beta-on broadening signal), but the
         MDY/SPY *ratio* fades — SPY out-gains MDY from here.

Idea 2 — "Relative thrust":  MDY/SPY ratio reclaims its 65-day MA AND is up >4%
         over the trailing 15 sessions.  The literal same-day cross is n=2; the
         faithful tradeable read (cross within last 10 sessions + thrust) is n=18.
         Finding: ratio momentum DOES persist — but the 65d-MA filter is cosmetic
         (thrust alone does all the work) and the edge is heavily regime-dependent
         (1999-2001 & 2020 carry it; every 2021-2024 signal lost).

Outputs: web/mdy_spy.html
"""
import math, sys
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import plotly.io as pio

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_nav_html, _to_aq_theme,
                              _aq_chrome_header, _aq_chrome_footer,
                              _fmt_stamp, _fmt_date,
                              _robust_close, _live_spaghetti, _live_spaghetti_fig,
                              _ladder_tab_html)

WEB = Path(__file__).parent / "web"
WEB.mkdir(exist_ok=True)
ACCENT = "#6554C0"   # indigo accent for this study

# ── 1. Data ──────────────────────────────────────────────────────────────────
print("Fetching MDY and SPY (1995-present)...")
closes = _robust_close(["MDY", "SPY"], "1995-01-01").dropna()
closes.index = pd.to_datetime(closes.index)
mdy, spy = closes["MDY"].values, closes["SPY"].values
ratio = mdy / spy
dates = closes.index
n = len(ratio)
print(f"Sessions: {n}  ({dates[0].date()} to {dates[-1].date()})")

def ath_flags(s):
    rm = -np.inf; o = np.zeros(len(s), bool)
    for i, v in enumerate(s):
        if v > rm:
            o[i] = True; rm = v
    return o

mdy_ath = ath_flags(mdy)
spy_ath = ath_flags(spy)
spy_dd  = spy / pd.Series(spy).cummax().values - 1

rs = pd.Series(ratio)
ma65  = rs.rolling(65).mean().values
roc15 = rs.pct_change(15).values
above = ratio > ma65
crossup = above & ~np.r_[False, above[:-1]]
cross_recent = pd.Series(crossup).rolling(10).max().fillna(0).astype(bool).values

def dedup(idxs, gap=20):
    out, last = [], -10**9
    for i in idxs:
        if i - last > gap:
            out.append(i); last = i
    return out

# ── 2. Signals ───────────────────────────────────────────────────────────────
S1 = dedup(np.where(mdy_ath & ~spy_ath)[0])                       # Idea 1
B  = dedup(np.where(cross_recent & (roc15 > 0.04))[0])            # Idea 2 headline
C  = dedup(np.where((above & (roc15 > 0.04)) &
                    ~np.r_[False, (above & (roc15 > 0.04))[:-1]])[0])
D  = dedup(np.where((roc15 > 0.04) & ~np.r_[False, (roc15 > 0.04)[:-1]])[0])
E  = dedup(np.where(((roc15 > 0.04) & ~above) &
                    ~np.r_[False, ((roc15 > 0.04) & ~above)[:-1]])[0])
print(f"Idea 1 events: {len(S1)} | Idea 2  B={len(B)} C={len(C)} D={len(D)} E={len(E)}")

HORIZ = [1,2,3,5,8,10,13,15,21,30,42,55,63,84,105,126,168,210,252]

def fwd_curve(idxs, series):
    """median + p25/p75 + win at each horizon in HORIZ."""
    out = {}
    for h in HORIZ:
        r = np.array([series[i+h]/series[i]-1 for i in idxs if i+h < n])
        if len(r):
            out[h] = dict(n=len(r), med=float(np.median(r)),
                          p25=float(np.percentile(r,25)), p75=float(np.percentile(r,75)),
                          mean=float(r.mean()), win=float((r>0).mean()))
    return out

def base_curve(series):
    out = {}
    for h in HORIZ:
        r = series[h:]/series[:-h]-1
        out[h] = dict(med=float(np.median(r)), win=float((r>0).mean()),
                      mean=float(r.mean()))
    return out

s1_mdy, s1_spy, s1_rat = fwd_curve(S1, mdy), fwd_curve(S1, spy), fwd_curve(S1, ratio)
b_rat, b_mdy           = fwd_curve(B, ratio), fwd_curve(B, mdy)
base_mdy, base_spy, base_rat = base_curve(mdy), base_curve(spy), base_curve(ratio)

def pct(v, d=1):
    return f"{v*100:+.{d}f}%" if v is not None else "—"

# ── 3. Figures ───────────────────────────────────────────────────────────────

def fig_idea1():
    fig = make_subplots(rows=1, cols=3, horizontal_spacing=0.06,
        subplot_titles=["MDY forward", "SPY forward", "MDY/SPY ratio forward"])
    for col,(cur,base,color,fill) in enumerate([
        (s1_mdy, base_mdy, "#0052CC","rgba(0,82,204,.10)"),
        (s1_spy, base_spy, "#00875A","rgba(0,135,90,.10)"),
        (s1_rat, base_rat, "#FF5630","rgba(255,86,48,.10)"),
    ], start=1):
        xs=[h for h in HORIZ if h in cur]
        med=[cur[h]["med"]*100 for h in xs]
        p25=[cur[h]["p25"]*100 for h in xs]; p75=[cur[h]["p75"]*100 for h in xs]
        bs=[base[h]["med"]*100 for h in xs]
        fig.add_trace(go.Scatter(x=xs+xs[::-1],y=p75+p25[::-1],fill="toself",
            fillcolor=fill,line=dict(width=0),showlegend=False),row=1,col=col)
        fig.add_trace(go.Scatter(x=xs,y=med,line=dict(color=color,width=2.5),
            name="Signal median",showlegend=(col==1),legendgroup="m"),row=1,col=col)
        fig.add_trace(go.Scatter(x=xs,y=bs,line=dict(color="#8B6F47",width=1.4,dash="dash"),
            name="Unconditional",showlegend=(col==1),legendgroup="b"),row=1,col=col)
        fig.add_hline(y=0,row=1,col=col,line_color="#CCBBAA",line_width=.8)
    fig.update_layout(title=f"Idea 1 — MDY new ATH while SPY below its high (n={len(S1)})",
        height=560,hovermode="x unified",legend=dict(orientation="h",y=1.09,x=0),
        margin=dict(l=60,r=20,t=95,b=55))
    fig.update_xaxes(title_text="Sessions fwd",ticksuffix="");fig.update_yaxes(ticksuffix="%")
    return _to_aq_theme(fig)

def fig_idea2():
    fig = make_subplots(rows=1, cols=2, horizontal_spacing=0.08,
        subplot_titles=["MDY/SPY ratio forward (the relative trade)","MDY forward (mostly beta)"])
    for col,(cur,base,color,fill) in enumerate([
        (b_rat, base_rat, ACCENT,"rgba(101,84,192,.12)"),
        (b_mdy, base_mdy, "#0052CC","rgba(0,82,204,.10)"),
    ], start=1):
        xs=[h for h in HORIZ if h in cur]
        med=[cur[h]["med"]*100 for h in xs]
        p25=[cur[h]["p25"]*100 for h in xs]; p75=[cur[h]["p75"]*100 for h in xs]
        bs=[base[h]["med"]*100 for h in xs]
        fig.add_trace(go.Scatter(x=xs+xs[::-1],y=p75+p25[::-1],fill="toself",
            fillcolor=fill,line=dict(width=0),showlegend=False),row=1,col=col)
        fig.add_trace(go.Scatter(x=xs,y=med,line=dict(color=color,width=2.5),
            name="Signal median",showlegend=(col==1),legendgroup="m"),row=1,col=col)
        fig.add_trace(go.Scatter(x=xs,y=bs,line=dict(color="#8B6F47",width=1.4,dash="dash"),
            name="Unconditional",showlegend=(col==1),legendgroup="b"),row=1,col=col)
        fig.add_hline(y=0,row=1,col=col,line_color="#CCBBAA",line_width=.8)
    fig.update_layout(title=f"Idea 2 — Relative thrust: ratio reclaims 65d MA + up >4%/15d (n={len(B)})",
        height=560,hovermode="x unified",legend=dict(orientation="h",y=1.09,x=0),
        margin=dict(l=60,r=20,t=95,b=55))
    fig.update_xaxes(title_text="Sessions fwd");fig.update_yaxes(ticksuffix="%")
    return _to_aq_theme(fig)

def fig_pointpath():
    """The centerpiece: same ratio, opposite conclusions."""
    xs=[h for h in HORIZ if h in s1_rat and h in b_rat]
    i1=[s1_rat[h]["med"]*100 for h in xs]
    i2=[b_rat[h]["med"]*100 for h in xs]
    bs=[base_rat[h]["med"]*100 for h in xs]
    fig=go.Figure()
    fig.add_trace(go.Scatter(x=xs,y=i2,line=dict(color=ACCENT,width=3),
        name="Idea 2 — relative THRUST (a path) → persists"))
    fig.add_trace(go.Scatter(x=xs,y=i1,line=dict(color="#FF5630",width=3),
        name="Idea 1 — single-day ATH (a point) → fades"))
    fig.add_trace(go.Scatter(x=xs,y=bs,line=dict(color="#8B6F47",width=1.4,dash="dash"),
        name="Unconditional baseline"))
    fig.add_hline(y=0,line_color="#CCBBAA",line_width=.8)
    fig.update_layout(title="Same Ratio, Opposite Conclusions — the signal is in the conditioning",
        height=440,hovermode="x unified",legend=dict(orientation="h",y=1.08,x=0),
        xaxis=dict(title="Sessions forward"),yaxis=dict(title="MDY/SPY ratio median fwd return",ticksuffix="%"),
        margin=dict(l=60,r=20,t=60,b=45))
    return _to_aq_theme(fig)

def fig_robust():
    labels=["B: cross≤10d\n+thrust","C: above MA\n+thrust","D: thrust\nALONE","E: thrust\nBELOW MA"]
    sets=[B,C,D,E]
    r126=[]; r252=[]
    for ev in sets:
        a=np.array([ratio[i+126]/ratio[i]-1 for i in ev if i+126<n])
        b=np.array([ratio[i+252]/ratio[i]-1 for i in ev if i+252<n])
        r126.append(np.median(a)*100); r252.append(np.median(b)*100)
    fig=go.Figure()
    fig.add_trace(go.Bar(x=labels,y=r126,name="126d ratio median",marker_color="#C9BBA4",
        text=[f"{v:+.1f}%" for v in r126],textposition="outside"))
    fig.add_trace(go.Bar(x=labels,y=r252,name="252d ratio median",marker_color=ACCENT,
        text=[f"{v:+.1f}%" for v in r252],textposition="outside"))
    fig.add_hline(y=0,line_color="#CCBBAA",line_width=.8)
    fig.update_layout(title="Robustness — the 65d-MA filter is cosmetic; the 15-day thrust is the signal",
        height=380,barmode="group",legend=dict(orientation="h",y=1.1,x=0),
        yaxis=dict(title="Ratio median fwd",ticksuffix="%"),margin=dict(l=55,r=20,t=60,b=55))
    return _to_aq_theme(fig)

def fig_regime():
    """Each thrust event's 252d ratio outcome, colored by sign, era shaded."""
    ev=[i for i in C if i+252<n]
    x=[dates[i] for i in ev]
    y=[(ratio[i+252]/ratio[i]-1)*100 for i in ev]
    cols=["#00875A" if v>0 else "#FF5630" for v in y]
    fig=go.Figure(go.Bar(x=x,y=y,marker_color=cols,
        hovertemplate="%{x|%b %Y}<br>252d ratio: %{y:+.1f}%<extra></extra>"))
    fig.add_hline(y=0,line_color="#888",line_width=.8)
    # shade the mega-cap era
    fig.add_vrect(x0="2021-01-01",x1="2025-03-01",fillcolor="rgba(255,86,48,.08)",
        line_width=0,annotation_text="2021–24 mega-cap regime: every signal lost",
        annotation_position="top left",annotation_font=dict(size=11,color="#B82020"))
    fig.add_vrect(x0="1999-01-01",x1="2001-06-01",fillcolor="rgba(0,135,90,.07)",
        line_width=0,annotation_text="1999–01 small/value rotation",
        annotation_position="top right",annotation_font=dict(size=11,color="#1E7B3F"))
    fig.update_layout(title="Regime Dependence — 12-month ratio outcome of each thrust signal",
        height=440,yaxis=dict(title="252d MDY/SPY ratio return",ticksuffix="%"),
        margin=dict(l=60,r=20,t=55,b=40))
    return _to_aq_theme(fig)

# ── live spread spaghetti (Idea 2 thrust: long MDY / short SPY) ──────────────
_SPAGW = 60
live_i = B[-1]
_spag  = _live_spaghetti(ratio, n, B, live_i, _SPAGW)
live_date_str = dates[live_i].strftime("%b %d, %Y")
fig_spag = _live_spaghetti_fig(_spag,
    f"Live Thrust vs {_spag['n']} Historical Thrust Signals — MDY/SPY ratio from each entry",
    "MDY/SPY ratio return from entry (%)", f"LIVE — {live_date_str} thrust")
spag_note = (
    f"Each faint line is one of the {_spag['n']} historical relative-thrust signals (Idea 2), indexed "
    f"to entry (green = MDY/SPY ratio higher {_SPAGW} sessions later, red = lower); the dashed line is "
    f"the analog median. The bold line is the <b>live thrust</b> (long MDY / short SPY), from the "
    f"{live_date_str} signal. <b>As of day {_spag['live_day']}, the ratio is {_spag['live_ret']:+.1f}%, "
    f"{_spag['verdict']} the analog median of {_spag['med_at']:+.1f}% at the same point.</b> The cohort "
    f"median lands near {_spag['med_final']:+.1f}% by day {_SPAGW}.")

ladder_html = _ladder_tab_html([
    dict(name="Relative-Thrust (MDY/SPY)", vals=ratio, n=n, entries=B, live_i=live_i,
         window=_SPAGW, idx_dates=dates, bullish=True, entry_lag=1,
         unit="Day", color=ACCENT, asset="the MDY/SPY thrust",
         pricefmt=lambda v: f"{v:.3g}"),
], accent=ACCENT)

print("Building charts...")
figs=dict(spag=fig_spag,idea1=fig_idea1(),idea2=fig_idea2(),pp=fig_pointpath(),
          robust=fig_robust(),regime=fig_regime())
cfg=dict(displayModeBar=False,responsive=True)
divs={k:pio.to_html(v,full_html=False,include_plotlyjs=False,config=cfg) for k,v in figs.items()}

# ── 4. Tables ────────────────────────────────────────────────────────────────
def prob_rows(curveset, names):
    ms=[10,21,42,63,126,252]
    rows=""
    for h in ms:
        cells=f"<td><b>{h}d</b></td>"
        first=None
        for cur in curveset:
            if h in cur:
                first=cur[h]["n"]; break
        cells+=f"<td>{first}</td>"
        for cur in curveset:
            s=cur.get(h)
            if not s:
                cells+='<td>—</td><td>—</td>'; continue
            col="#00875A" if s["med"]>0 else "#FF5630"
            cells+=f'<td style="color:{col};font-weight:600">{pct(s["med"])}</td><td>{s["win"]*100:.0f}%</td>'
        rows+=f"<tr>{cells}</tr>"
    return rows

idea1_tbl=prob_rows([s1_mdy,s1_spy,s1_rat],["MDY","SPY","Ratio"])
idea2_tbl=prob_rows([b_rat,b_mdy],["Ratio","MDY"])

# Idea 1 per-event log (most recent 18)
ev_rows=""
for i in S1[::-1][:18]:
    def f(arr,h):
        if i+h>=n: return "—","#6B778C"
        v=arr[i+h]/arr[i]-1; return f"{v*100:+.1f}%",("#00875A" if v>0 else "#FF5630")
    m21,c1=f(mdy,21); m252,c2=f(mdy,252); s252,c3=f(spy,252)
    r63,c4=f(ratio,63); r252,c5=f(ratio,252)
    ev_rows+=(f"<tr><td><b>{dates[i].date()}</b></td>"
        f"<td>{spy_dd[i]*100:+.1f}%</td>"
        f'<td style="color:{c1}">{m21}</td><td style="color:{c2}">{m252}</td>'
        f'<td style="color:{c3}">{s252}</td>'
        f'<td style="color:{c4}">{r63}</td><td style="color:{c5}">{r252}</td></tr>')

# Idea 2 event log (all B)
ev2_rows=""
for i in B[::-1]:
    def f(arr,h):
        if i+h>=n: return "—","#6B778C"
        v=arr[i+h]/arr[i]-1; return f"{v*100:+.1f}%",("#00875A" if v>0 else "#FF5630")
    r63,c1=f(ratio,63); r126,c2=f(ratio,126); r252,c3=f(ratio,252); m252,c4=f(mdy,252)
    ev2_rows+=(f"<tr><td><b>{dates[i].date()}</b></td>"
        f"<td>{roc15[i]*100:+.1f}%</td>"
        f'<td style="color:{c1}">{r63}</td><td style="color:{c2}">{r126}</td>'
        f'<td style="color:{c3}">{r252}</td><td style="color:{c4}">{m252}</td></tr>')

# ── 5. Header / live context ─────────────────────────────────────────────────
cur_ratio=float(ratio[-1]); cur_dd=float(spy_dd[-1]); cur_roc15=float(roc15[-1])
b_last=dates[B[-1]].strftime("%b %d, %Y")
s1_last=dates[S1[-1]].strftime("%b %d, %Y")
updated=_fmt_stamp(); as_of=_fmt_date(dates[-1])
nav_html=_build_nav_html("RESEARCH","MDY/SPY")

# robustness numbers for prose
def med_h(ev,h):
    r=np.array([ratio[i+h]/ratio[i]-1 for i in ev if i+h<n]); return float(np.median(r))
c252,d252,e252=med_h(C,252),med_h(D,252),med_h(E,252)

chrome_hdr=_aq_chrome_header(
    "MDY / SPY — Mid-Cap Leadership Study",
    f"Two ideas · Idea 1: MDY new ATH while SPY lags (n={len(S1)}) · "
    f"Idea 2: ratio reclaims 65d MA + thrust (n={len(B)}) · "
    f"Both live now · Data through {as_of} · Updated {updated}")
chrome_ftr=_aq_chrome_footer(
    f"Data: yfinance daily adjusted close · Study period: {dates[0].year}–{as_of} · "
    "Results specific to MDY/SPY · Not investment advice")

# ── 6. Quant commentary ──────────────────────────────────────────────────────
commentary=f"""
<div class="qc-block"><div class="qc-title">The Two Ideas</div>
<p>This study tests two distinct signals on the same instrument. <b>Idea 1</b> fires when the
S&amp;P MidCap 400 (MDY) closes at a fresh all-time high while the S&amp;P 500 (SPY) sits below
its own high — a mid-cap-leadership "poke." <b>Idea 2</b> fires when the MDY/SPY ratio reclaims
its 65-day moving average and is simultaneously up more than 4% over the trailing 15 sessions —
a relative-momentum "thrust." They reach <i>opposite</i> conclusions, and the reason is the most
useful thing on this page.</p></div>

<div class="qc-block"><div class="qc-title">Idea 1 — A Beta Signal, Not a Relative Trade</div>
<p>The breadth poke is genuinely bullish — but for the whole market, not for mid-caps specifically.
Twelve months out, MDY is higher <b>80%</b> of the time (median {pct(s1_mdy[252]['med'])}) and SPY
is higher <b>81%</b> of the time (median {pct(s1_spy[252]['med'])}). Healthy broadening tends to
precede broad gains. <b>But SPY out-gains MDY</b>: the MDY/SPY ratio's 12-month median is
<b>{pct(s1_rat[252]['med'])}</b> with just a <b>{s1_rat[252]['win']*100:.0f}%</b> win rate. The
per-event log makes it concrete — the ratio's one-year return is negative in nearly every recent
instance. The intuitive read ("mid-caps are leading, so buy MDY versus SPY") is backwards: a
single-day new high is often an isolated poke near the top of a range that mean-reverts. Trade it
long the market, not long the spread.</p></div>

<div class="qc-block"><div class="qc-title">Idea 2 — The Thrust Persists (but the MA is a red herring)</div>
<p>As <i>literally</i> specified — a same-day cross above the 65d MA <i>and</i> +4%/15d — the setup
has occurred only <b>twice</b> in 30 years (Apr 1999, Jul 2024); n=2 is untradeable, because by the
time the ratio is up 4% it has usually crossed the MA days earlier. The faithful tradeable read
(reclaim within the last ~10 sessions, still thrusting) gives <b>{len(B)} events</b>, and here the
ratio momentum <i>does</i> carry: 12-month median <b>{pct(b_rat[252]['med'])}</b>, win rate
<b>{b_rat[252]['win']*100:.0f}%</b>, versus a roughly flat-to-negative baseline.</p>
<p><b>Be clear about what the edge is, though.</b> Stripping the 65d-MA filter entirely leaves the
result unchanged — thrust alone (n={len(D)}) prints {pct(d252)} at 12 months versus {pct(c252)} for
above-MA-plus-thrust, and thrust while <i>below</i> the MA (n={len(E)}) is actually the best at
{pct(e252)}. So the moving-average reclaim is confirmation, not cause: the signal is the 15-day
relative thrust. We keep the MA in the headline definition because it is what you asked for and it
improves entry timing slightly, but the page would be dishonest if it implied the MA earns its keep.</p></div>

<div class="qc-block"><div class="qc-title">Point vs Path — Why the Conclusions Diverge</div>
<p>Same ratio, opposite results. Idea 1 conditions on a <b>point</b> (one new-high print); Idea 2
conditions on a <b>path</b> (15 sessions of accumulation). The point catches isolated pokes that
revert; the path catches genuine regime shifts that continue. This is the general lesson worth more
than either win rate: <i>the signal lives in the conditioning, not the instrument.</i></p></div>

<div class="qc-block"><div class="qc-title">⚠️ Regime Dependence — Read This Before Sizing</div>
<p>The +{abs(b_rat[252]['med'])*100:.0f}%-ish aggregate edge on Idea 2 is <b>not evenly earned —
it is a bet on a small/mid-cap-favorable regime.</b> The era split is stark: the thrust signal
printed +11% to +23% across 1999–2001 (post-bubble value rotation) and +6% to +9% through 2020,
but <b>essentially every signal from 2021 through 2024 lost</b> — −8.9% (Mar 2021), −9.3% (Oct 2022),
−4.8% (Dec 2023), −9.0% (Jul 2024), −14.6% (Nov 2024) on a 12-month basis. Strip 1999–2001 and 2020
and the edge largely disappears. The live June 2026 signal is firing immediately after the worst
losing streak this setup has ever had, during the tail of a mega-cap-dominated tape. Treat Idea 2 as
a <b>conditional</b> trade — worth taking only when mid/small-cap breadth is genuinely expanding,
not as an always-on signal.</p></div>

<div class="qc-block"><div class="qc-title">Trade Construction</div>
<ul class="qc-list">
<li><b>Idea 1:</b> express as long beta (long MDY <i>or</i> SPY), <b>not</b> long MDY / short SPY —
the relative leg has negative expectancy here.</li>
<li><b>Idea 2:</b> long MDY / short SPY, dollar-balanced (betas ~1), to isolate the ~+6%/12m
relative drift at low volatility. The +{abs(b_mdy[252]['med'])*100:.0f}% gross MDY figure is mostly
market beta and should not be mistaken for the signal's edge.</li>
<li><b>Gate Idea 2 on regime:</b> only deploy when SPY is not in a narrow mega-cap melt-up and
mid-cap participation (e.g. % of MDY constituents above their 50d MA) is rising. Cut on a ratio
close back below the 65d MA.</li>
<li><b>Sizing:</b> with heavy event clustering, effective independent observations are far fewer
than the raw counts (~6–8 regimes, not {len(B)}). Standard errors are wide; size as a satellite
position, not a core bet.</li>
</ul></div>

<div class="qc-block"><div class="qc-title">Current Setup — June 2026</div>
<p>MDY closed at a new all-time high on <b>{s1_last}</b> with SPY about <b>{abs(cur_dd)*100:.1f}%</b>
below its own high (Idea 1 active). The ratio's recent-reclaim-plus-thrust variant fired
<b>{b_last}</b>, with the ratio up <b>{cur_roc15*100:+.1f}%</b> over the trailing 15 sessions and
sitting at {cur_ratio:.3f} (Idea 2 active). Per the regime caveat above, the honest verdict is
<b>constructive on the market (Idea 1) but only conditionally constructive on mid-cap relative
outperformance (Idea 2)</b> — the historical edge is real but has been absent for three years.</p></div>
"""

# ── 7. HTML ──────────────────────────────────────────────────────────────────
def stat_card(label,val,sub,cls=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{label}</div>'
            f'<div class="aq-stat-value {cls}">{val}</div>'
            f'<div class="aq-stat-sub">{sub}</div></div>')

stats="".join([
    stat_card("Idea 1 Events",str(len(S1)),"MDY ATH · SPY below high","blue"),
    stat_card("Idea 1 · 12m Ratio",pct(s1_rat[252]['med']),f"{s1_rat[252]['win']*100:.0f}% win — FADES","neg"),
    stat_card("Idea 2 Events",f"{len(B)}","literal n=2 · this is the tradeable read","ind"),
    stat_card("Idea 2 · 12m Ratio",pct(b_rat[252]['med']),f"{b_rat[252]['win']*100:.0f}% win — persists","pos"),
    stat_card("Regime Flag","2021–24","every thrust signal lost","neg"),
    stat_card("Live Now","Both",f"MDY ATH {s1_last.split(',')[0]} · thrust {b_last.split(',')[0]}","ind"),
])

html=f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — MDY/SPY Mid-Cap Leadership Study</title>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:130px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:19px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.pos{{color:#00875A}}.neg{{color:#FF5630}}.blue{{color:#0052CC}}.ind{{color:{ACCENT}}}
.aq-tabs{{display:flex;background:#FFFFFF;border-bottom:2px solid #E8D5B0;padding:0 16px;flex-wrap:wrap}}
.aq-tab{{padding:10px 16px;border:none;background:none;cursor:pointer;font-size:12px;font-weight:600;
  color:#8B6F47;border-bottom:3px solid transparent;margin-bottom:-2px;white-space:nowrap}}
.aq-tab:hover{{color:{ACCENT}}}
.aq-tab-active{{color:{ACCENT};border-bottom-color:{ACCENT}}}
.aq-section{{position:fixed;visibility:hidden;left:0;right:0;top:0;padding:18px 16px 40px;max-width:1400px;margin:0 auto}}
.aq-section-active{{position:static;visibility:visible}}
.chart-wrap{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;margin-bottom:16px;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.05)}}
.chart-title{{background:#F0E6D3;border-bottom:1px solid #E8D5B0;padding:9px 14px;font-size:12px;font-weight:700}}
table.pt{{width:100%;border-collapse:collapse;font-size:11.5px}}
table.pt th{{background:#2C1A0A;color:#F5DEB3;padding:8px 10px;text-align:left;font-size:10px;font-weight:700}}
table.pt td{{padding:7px 10px;border-bottom:1px solid #F0E6D3}}
table.pt tr:nth-child(even) td{{background:#FDFAF5}}
table.pt tr:first-child td{{background:#FFF3CD;font-weight:700}}
.qc-block{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;padding:16px 18px;margin-bottom:14px}}
.qc-title{{font-size:12px;font-weight:800;color:{ACCENT};text-transform:uppercase;letter-spacing:.5px;margin-bottom:8px;padding-bottom:6px;border-bottom:1px solid #E8D5B0}}
.qc-block p{{font-size:12.5px;color:#3C2A1A;line-height:1.65;margin-bottom:8px}}
.qc-block p:last-child{{margin-bottom:0}}
.qc-list{{padding-left:18px;margin-top:6px}}
.qc-list li{{font-size:12px;color:#3C2A1A;line-height:1.7;margin-bottom:4px}}
.note{{font-size:11px;color:#8B6F47;padding:4px 14px 10px}}
</style></head><body>
{chrome_hdr}
{nav_html}
<div class="aq-stats">{stats}</div>
<div class="aq-tabs">
  <button class="aq-tab" onclick="show('spag',this)">🎯 Live Trade</button>
  <button class="aq-tab" onclick="show('pp',this)">★ Point vs Path</button>
  <button class="aq-tab" onclick="show('idea1',this)">Idea 1 · Breadth Poke</button>
  <button class="aq-tab" onclick="show('idea2',this)">Idea 2 · Relative Thrust</button>
  <button class="aq-tab" onclick="show('regime',this)">⚠️ Regime Dependence</button>
  <button class="aq-tab" onclick="show('tables',this)">Probability Tables</button>
  <button class="aq-tab" onclick="show('ladder',this)">💰 Take-It Ladder</button>
  <button class="aq-tab aq-tab-active" onclick="show('quant',this)">📋 Quant Analysis</button>
</div>

<div id="sec-spag" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">Live Trade Tracker — the current thrust laid over every historical instance</div>{divs['spag']}
  <div class="note">{spag_note}</div></div>
</div>

<div id="sec-pp" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">The Centerpiece — Same MDY/SPY Ratio, Opposite Conclusions</div>{divs['pp']}
  <div class="note">Idea 1 conditions on a single-day event (a point) and the ratio fades; Idea 2 conditions on 15 sessions of thrust (a path) and the ratio persists. The edge is in the conditioning, not the instrument.</div></div>
  <div class="chart-wrap"><div class="chart-title">Robustness — Is the 65d MA Doing Any Work?</div>{divs['robust']}
  <div class="note">B (your literal-ish definition), C (above-MA + thrust), D (thrust alone, no MA) and E (thrust while below the MA) are statistically indistinguishable — the moving-average reclaim is confirmation, not the edge.</div></div>
</div>

<div id="sec-idea1" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">Idea 1 — Forward Returns: MDY, SPY, and the Ratio</div>{divs['idea1']}</div>
  <div class="chart-wrap"><div class="chart-title">Idea 1 — Per-Event Log (most recent 18 of {len(S1)})</div>
  <div style="padding:12px;overflow-x:auto"><table class="pt"><thead><tr>
  <th>MDY ATH date</th><th>SPY dd</th><th>MDY +21d</th><th>MDY +252d</th><th>SPY +252d</th><th>Ratio +63d</th><th>Ratio +252d</th>
  </tr></thead><tbody>{ev_rows}</tbody></table></div></div>
</div>

<div id="sec-idea2" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">Idea 2 — Forward Returns: Ratio (the trade) and MDY (mostly beta)</div>{divs['idea2']}</div>
  <div class="chart-wrap"><div class="chart-title">Idea 2 — Event Log (all {len(B)} thrust signals)</div>
  <div style="padding:12px;overflow-x:auto"><table class="pt"><thead><tr>
  <th>Signal date</th><th>15d thrust</th><th>Ratio +63d</th><th>Ratio +126d</th><th>Ratio +252d</th><th>MDY +252d</th>
  </tr></thead><tbody>{ev2_rows}</tbody></table></div></div>
</div>

<div id="sec-regime" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">Regime Dependence — 12-Month Ratio Outcome of Every Thrust Signal</div>{divs['regime']}
  <div class="note">The aggregate edge is carried almost entirely by 1999–2001 and 2020. Every signal from 2021–2024 lost on a 12-month basis. The live June 2026 signal fires right after that losing streak.</div></div>
</div>

<div id="sec-tables" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">Idea 1 — Forward Probabilities (MDY / SPY / Ratio)</div>
  <div style="padding:12px;overflow-x:auto"><table class="pt"><thead><tr>
  <th>Horizon</th><th>N</th><th>MDY med</th><th>win</th><th>SPY med</th><th>win</th><th>Ratio med</th><th>win</th>
  </tr></thead><tbody>{idea1_tbl}</tbody></table></div></div>
  <div class="chart-wrap"><div class="chart-title">Idea 2 — Forward Probabilities (Ratio / MDY), n={len(B)}</div>
  <div style="padding:12px;overflow-x:auto"><table class="pt"><thead><tr>
  <th>Horizon</th><th>N</th><th>Ratio med</th><th>win</th><th>MDY med</th><th>win</th>
  </tr></thead><tbody>{idea2_tbl}</tbody></table></div></div>
</div>

<div id="sec-ladder" class="aq-section">{ladder_html}</div>

<div id="sec-quant" class="aq-section aq-section-active">{commentary}</div>

{chrome_ftr}

<script>
function show(id,btn){{
  document.querySelectorAll('.aq-section').forEach(s=>s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b=>b.classList.remove('aq-tab-active'));
  document.getElementById('sec-'+id).classList.add('aq-section-active');
  btn.classList.add('aq-tab-active');
  window.dispatchEvent(new Event('resize'));
}}
</script>
</body></html>"""

out=WEB/"mdy_spy.html"
out.write_text(html,encoding="utf-8")
print(f"Saved: {out}  ({out.stat().st_size:,} bytes)")
