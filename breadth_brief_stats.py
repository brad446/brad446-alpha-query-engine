"""
breadth_brief_stats.py - does WEIGHTED breadth (and the cap-minus-equal spread) sort SPY's forward returns better than
TRADITIONAL equal-weight breadth? The evidence base for the breadth research brief (Brad 2026-09-25).

For each reading (equal-weight = traditional, cap-weighted, spread) at 21/50/200-day MAs and for 252-day new highs/lows:
  quintile table   - SPY forward 21d / 63d win rate + median by the reading's quintile (all days)
  sorting power    - Q-range (best minus worst quintile win rate) and Spearman rank-corr with the forward return,
                     the latter on NON-OVERLAPPING samples (every h-th day, averaged over all h offsets) so it is not inflated
  today's cell     - forward outcomes when the reading sat in today's quintile, with the number of independent episodes
and the joint condition that describes today (equal-weight weak AND spread wide) against equal-weight weak alone.

  python breadth_brief_stats.py      -> data/breadth_brief_stats.json (+ printed summary)
"""
import json
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import spearmanr

D = Path(__file__).parent
ma = pd.read_parquet(D / "data/breadth_ma.parquet")
nh = pd.read_parquet(D / "data/breadth_nhnl.parquet")
df = ma.join(nh[[c for c in nh.columns if c not in ("SPY", "RSP")]], how="left")
H = (21, 63)
fwd = {h: df["SPY"].shift(-h) / df["SPY"] - 1 for h in H}

READ = {  # label -> (column, family, kind)
    "Equal-wt % > 21d": ("U21", "21d", "traditional"), "Cap-wt % > 21d": ("W21", "21d", "weighted"), "Spread 21d": ("S21", "21d", "spread"),
    "Equal-wt % > 50d": ("U50", "50d", "traditional"), "Cap-wt % > 50d": ("W50", "50d", "weighted"), "Spread 50d": ("S50", "50d", "spread"),
    "Equal-wt % > 200d": ("U200", "200d", "traditional"), "Cap-wt % > 200d": ("W200", "200d", "weighted"), "Spread 200d": ("S200", "200d", "spread"),
    "Equal-wt net NH-NL": ("UNET", "NH-NL", "traditional"), "Cap-wt net NH-NL": ("WNET", "NH-NL", "weighted"), "Spread net NH-NL": ("SNET", "NH-NL", "spread"),
    "Equal-wt new lows": ("UNL", "NL", "traditional"), "Cap-wt new lows": ("WNL", "NL", "weighted"), "Spread new lows": ("SNL", "NL", "spread"),
}


def episodes(mask, gap=30):
    n, last = 0, None
    for t in mask[mask].index:
        if last is None or (t - last).days > gap: n += 1
        last = t
    return n


def nonoverlap_rho(x, y, h):
    """Spearman rank-corr on every h-th observation, averaged over the h possible starting offsets."""
    z = pd.concat([x, y], axis=1).dropna()
    rs = []
    for o in range(h):
        s = z.iloc[o::h]
        if len(s) > 15: rs.append(spearmanr(s.iloc[:, 0], s.iloc[:, 1]).statistic)
    return float(np.mean(rs)), int(len(z) / h)


out = {"asof": str(df.index[-1].date()), "start": str(df.index[0].date()), "days": int(len(df)), "base": {}, "readings": {}}
for h in H:
    f = fwd[h].dropna(); out["base"][h] = dict(win=float((f > 0).mean() * 100), med=float(f.median() * 100))

for lbl, (col, fam, kind) in READ.items():
    s = df[col]
    if s.dropna().empty: continue
    q = pd.qcut(s.rank(method="first"), 5, labels=False)          # 0 = lowest fifth of the reading's own history
    today_q = int(q.dropna().iloc[-1])
    rec = dict(col=col, family=fam, kind=kind, today=float(s.dropna().iloc[-1]), today_q=today_q + 1, quint={}, sort={})
    for h in H:
        f = fwd[h]
        rows = []
        for k in range(5):
            m = (q == k) & f.notna()
            rows.append(dict(q=k + 1, lo=float(s[q == k].min()), hi=float(s[q == k].max()), n=int(m.sum()), ep=episodes(q == k),
                             win=float((f[m] > 0).mean() * 100), med=float(f[m].median() * 100)))
        rec["quint"][h] = rows
        wins = [r["win"] for r in rows]
        rho, n_ind = nonoverlap_rho(s, f, h)
        rec["sort"][h] = dict(q_range=float(max(wins) - min(wins)), rho=rho, n_ind=n_ind,
                              top_minus_bottom=float(rows[4]["win"] - rows[0]["win"]))
    out["readings"][lbl] = rec

# TODAY'S JOINT STATE vs the traditional read alone: equal-weight 50d breadth in its bottom two fifths, and the 50d spread
# in its top fifth (both are true today) - does knowing the spread change the odds?
def cond(mask):
    r = {}
    for h in H:
        f = fwd[h][mask].dropna()
        r[h] = dict(n=int(len(f)), ep=episodes(mask & fwd[h].notna()), win=float((f > 0).mean() * 100) if len(f) else None,
                    med=float(f.median() * 100) if len(f) else None)
    return r
qU = pd.qcut(df["U50"].rank(method="first"), 5, labels=False); qS = pd.qcut(df["S50"].rank(method="first"), 5, labels=False)
out["joint"] = {
    "EW 50d weak (bottom 2/5)": cond(qU <= 1),
    "EW 50d weak + spread 50d wide (top 1/5)": cond((qU <= 1) & (qS == 4)),
    "EW 50d weak + spread 50d NOT wide": cond((qU <= 1) & (qS < 4)),
}
out["today_state"] = dict(U50_q=int(qU.iloc[-1]) + 1, S50_q=int(qS.iloc[-1]) + 1)
json.dump(out, open(D / "data/breadth_brief_stats.json", "w"), indent=1, default=float)

print(f"sample {out['start']}..{out['asof']} ({out['days']} days)  base SPY 21d win {out['base'][21]['win']:.0f}%  63d win {out['base'][63]['win']:.0f}%")
print(f"{'reading':22} {'today':>7} {'q':>2} | {'21d Qrange':>10} {'rho21':>6} | {'63d Qrange':>10} {'rho63':>6} (n_ind63) | today-q 21d win/ep  63d win/ep")
for lbl, r in out["readings"].items():
    s21, s63 = r["sort"][21], r["sort"][63]; t21 = r["quint"][21][r["today_q"] - 1]; t63 = r["quint"][63][r["today_q"] - 1]
    print(f"{lbl:22} {r['today']:7.1f} {r['today_q']:>2} | {s21['q_range']:10.0f} {s21['rho']:+6.2f} | {s63['q_range']:10.0f} {s63['rho']:+6.2f} ({s63['n_ind']:>3})  "
          f"| {t21['win']:4.0f}%/{t21['ep']:<3} {t63['win']:4.0f}%/{t63['ep']}")
print("joint (today: EW50 q%d, spread50 q%d):" % (out["today_state"]["U50_q"], out["today_state"]["S50_q"]))
for k, v in out["joint"].items():
    print(f"  {k:42} " + "  ".join(f"{h}d n{v[h]['n']} ep{v[h]['ep']} win {v[h]['win']:.0f}% med {v[h]['med']:+.2f}%" for h in H))
