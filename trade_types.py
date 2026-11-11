"""
trade_types.py - the TRADE-TYPE ENGINE: every idea from every testing vehicle funnels in; out comes the highest-expectancy TRADE TYPE
(Brad, 2026-09-22: "a bucket that all the ideas funnel into from each of our testing vehicles ... puts out the highest probability TRADE
TYPE. It can be anything - long stock, short stock, long straddles, short straddles, iron condors, verticals, long calls, short calls,
call spreads, put spreads, long stock short calls and short stock short puts").

FUNNEL      testing15.json "cands" = every idea that cleared the Testing-15 bar (all 10 buckets pooled, measured base, edge >= +5, n >= 15).
            Single stocks / ETFs get the full structure menu; ratio and futures ideas are pair/outright only (no single-name options).
SCENARIOS   there is NO option price history, so structures cannot be backtested directly. Instead each idea gets a distribution of prices
            at the option's expiry: the stock's OWN empirical return distribution over that many sessions (last 3 years, overlapping
            windows), shifted by the signal's measured EXCESS median over the stock's own base (price space). Shape from the stock,
            location from the signal.
PRICING     TODAY'S real chain (Yahoo): buys at mid + 25% of the spread, sells at mid - 25%. Stale quotes (no bid/ask) are flagged.
STRUCTURES  long/short stock; long call / long put; bull call spread / bear put spread (WIDE 8-16%, Brad's preference); bull put / bear call
            credit spreads; short put / short call; long / short straddle; iron condor; covered call (long stock + short call);
            covered put (short stock + short put). Strikes are set from the scenario quantiles (not fixed deltas).
SCORE       held to expiry, every structure's P&L is computed in every scenario ->  POP, EV, EV / risk capital, 5th-percentile loss, and the
            EMPIRICAL KELLY growth rate g* = max_f mean(log(1 + f * R)). Ranked by g* - probability of profit ALONE is a trap (selling far
            out-of-the-money options always "wins" most of the time until it doesn't); POP is shown beside it. Undefined-risk structures
            are flagged and carry a 20%-of-spot risk capital.
SIZE        quarter of g*'s Kelly fraction of risk capital, capped at 0.75% of NAV at risk for option structures (Brad's STORM preference)
            and 7.5% notional for stock. STAGED for review - nothing is placed. Written as % of NAV + risk per contract, never dollars
            or a contract count: best_trades.json is public and either one gives the live NLV back (2026-11-11). At booking:
            contracts = floor(risk_pct_nav / 100 x NLV / risk_per_contract).
Writes web/data/best_trades.json + web/best_trades.html (TESTING nav). Nightly after testing15.py.
"""
import json, re, sys, math, warnings
from pathlib import Path
from datetime import datetime, date
import numpy as np, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
warnings.filterwarnings("ignore"); sys.stdout.reconfigure(encoding="ascii", errors="replace")
D = Path(__file__).parent; WEB = D / "web"; sys.path.insert(0, str(D))
try:
    from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer, _fmt_stamp
except Exception:
    _build_research_nav_html = lambda *a, **k: ""; _aq_chrome_header = lambda *a, **k: ""; _aq_chrome_footer = lambda *a, **k: ""; _fmt_stamp = lambda: datetime.now().strftime("%b %d, %Y")
OPT_RISK_CAP, STK_CAP, SLIP = 0.0075, 0.075, 0.25   # no NAV here: this engine's output is public
WMIN, WMAX, WING = 0.08, 0.16, 0.08

def horizon(dur):
    s = str(dur or "").lower(); m = re.search(r"(\d+)", s); k = int(m.group(1)) if m else None
    if "month" in s: return 21 * (k or 1)
    if "week" in s or "wk" in s: return 5 * (k or 1)
    if "session" in s or re.search(r"\d+\s*d\b", s): return k or 21
    return 21

T15 = json.loads((WEB / "data" / "testing15.json").read_text(encoding="utf-8"))
CANDS = T15.get("cands") or T15.get("picks", [])
single = lambda s: "/" not in s and " VS " not in s and "=F" not in s and not s.startswith("^")
today = date.today()

def chain_for(tk, h):
    t = yf.Ticker(tk); exps = list(t.options or [])
    if not exps: return None
    best = None
    for e in exps:
        cd = (date.fromisoformat(e) - today).days; sess = round(cd * 252 / 365)
        if sess < max(3, 0.7 * h): continue
        if best is None or abs(sess - h) < abs(best[1] - h): best = (e, sess)
    if not best: return None
    oc = t.option_chain(best[0])
    return best[0], best[1], oc.calls, oc.puts

MAX_SPREAD = 0.35
def px_of(row, side):
    """LIVE two-sided quotes only - no last-trade fallback (2026-09-22 pre-market: every bid/ask was 0 and stale last trades produced a
    'free' SCHD put spread). A leg with no bid, no ask, or a spread wider than 35% of mid is unusable."""
    b, a = float(row.get("bid") or 0), float(row.get("ask") or 0)
    if b <= 0 or a <= 0 or a < b: return None, True
    mid = (a + b) / 2; sp = a - b
    if sp > MAX_SPREAD * mid and sp > 0.05: return None, True
    return (mid + SLIP * sp if side == "buy" else mid - SLIP * sp), False

def pick(df, target):
    df = df[(df["strike"] > 0)]
    if not len(df): return None
    return df.iloc[(df["strike"] - target).abs().argsort().iloc[0]]

def kelly_g(R):
    R = np.asarray(R, dtype=float)
    lo = R.min()
    fmax = 1.0 if lo >= -1 else min(1.0, 0.99 / -lo)
    best = (0.0, 0.0)
    for f in np.linspace(0, fmax, 101)[1:]:
        g = float(np.mean(np.log1p(f * R)))
        if g > best[1]: best = (float(f), g)
    return best

BULLISH = {"Long stock", "Long call", "Bull call spread", "Bull put spread", "Short put", "Covered call"}
BEARISH = {"Short stock", "Long put", "Bear put spread", "Bear call spread", "Short call", "Covered put"}
# neutral (allowed either way): Long/Short straddle, Iron condor

def evaluate(tk, idea):
    h = horizon(idea.get("dur")); sgn = 1 if idea["dir"] == "long" else -1
    hist = yf.download(tk, period="3y", auto_adjust=True, progress=False)["Close"]
    hist = (hist.iloc[:, 0] if hasattr(hist, "columns") else hist).dropna()
    if len(hist) < 300: return None
    S0 = float(hist.iloc[-1])
    ch = chain_for(tk, h)
    if not ch: return None
    exp, n_exp, calls, puts = ch
    near = pd.concat([calls, puts]); near = near[(near["strike"] > S0 * 0.8) & (near["strike"] < S0 * 1.2)]
    live = float(((near["bid"] > 0) & (near["ask"] > 0)).mean()) if len(near) else 0.0
    if live < 0.3: return {"tk": tk, "no_quotes": True, "live": round(live * 100)}      # chain not live (pre-market / illiquid) - no option read
    v = hist.values
    emp = v[n_exp:] / v[:-n_exp] - 1                               # the stock's own n_exp-session returns
    emp = emp - np.median(emp)                                     # SHAPE only (vol, skew, tails): the trailing trend is NOT an edge - MU's 3y run
                                                                   # put a +11% median into a 17-session scenario and priced an ATM call at +178% EV
    base_h = float(np.median(v[h:] / v[:-h] - 1))
    shrink = idea["n"] / (idea["n"] + 20)                         # the same sample shrink the rankings use: a thin edge can't be levered into a fake certainty
    excess = (sgn * idea["med"] / 100 - base_h) * shrink          # the signal's excess median over its own base (price space), shrunk
    if sgn * excess <= 0:                                          # the signal's own median does not beat the base IN ITS DIRECTION:
        return {"tk": tk, "contra": True, "excess": round(excess * 100, 2)}   # no directional edge to express - never flip it (JEPQ long -> short stock, 2026-09-25)
    ST = S0 * (1 + emp + excess)
    q = lambda p: float(np.percentile(ST, p))
    W = min(max(abs(q(75) - S0) / S0, WMIN), WMAX)
    atm_c, atm_p = pick(calls, S0), pick(puts, S0)
    S = []                                                         # (name, legs, pnl_fn, risk, defined, notes)
    def opt(df, k, side):
        r = pick(df, k)
        if r is None: return None
        p, stale = px_of(r, side); return (float(r["strike"]), p, stale) if p is not None else None
    def add(name, legs, pnl, risk, defined, kind):
        if any(l is None for l in legs): return
        S.append({"name": name, "legs": legs, "pnl": pnl, "risk": risk, "defined": defined, "kind": kind})
    cT = lambda K: np.maximum(ST - K, 0); pT = lambda K: np.maximum(K - ST, 0)
    add("Long stock", [("stock", S0, "buy")], ST - S0, S0, True, "stock")
    add("Short stock", [("stock", S0, "sell")], S0 - ST, S0, False, "stock")
    c0 = opt(calls, S0, "buy"); p0 = opt(puts, S0, "buy")
    if c0: add("Long call (ATM)", [("C", c0[0], c0[1], "buy")], cT(c0[0]) - c0[1], c0[1], True, "long vol")
    if p0: add("Long put (ATM)", [("P", p0[0], p0[1], "buy")], pT(p0[0]) - p0[1], p0[1], True, "long vol")
    cH = opt(calls, S0 * (1 + W), "sell"); pL = opt(puts, S0 * (1 - W), "sell")
    if c0 and cH and cH[0] > c0[0]:
        d = c0[1] - cH[1]
        if 0 < d < (cH[0] - c0[0]): add(f"Bull call spread ({W*100:.0f}% wide)", [("C", c0[0], c0[1], "buy"), ("C", cH[0], cH[1], "sell")], cT(c0[0]) - cT(cH[0]) - d, max(d, 0.01), True, "vertical")
    if p0 and pL and pL[0] < p0[0]:
        d = p0[1] - pL[1]
        if 0 < d < (p0[0] - pL[0]): add(f"Bear put spread ({W*100:.0f}% wide)", [("P", p0[0], p0[1], "buy"), ("P", pL[0], pL[1], "sell")], pT(p0[0]) - pT(pL[0]) - d, max(d, 0.01), True, "vertical")
    ps = opt(puts, min(q(30), S0 * 0.99), "sell"); pw = opt(puts, min(q(30), S0 * 0.99) * (1 - WING), "buy")
    if ps and pw and pw[0] < ps[0]:
        cr = ps[1] - pw[1]; wd = ps[0] - pw[0]
        if 0 < cr < wd: add("Bull put spread (credit)", [("P", ps[0], ps[1], "sell"), ("P", pw[0], pw[1], "buy")], cr - pT(ps[0]) + pT(pw[0]), max(wd - cr, 0.01), True, "credit")
    cs = opt(calls, max(q(70), S0 * 1.01), "sell"); cw = opt(calls, max(q(70), S0 * 1.01) * (1 + WING), "buy")
    if cs and cw and cw[0] > cs[0]:
        cr = cs[1] - cw[1]; wd = cw[0] - cs[0]
        if 0 < cr < wd: add("Bear call spread (credit)", [("C", cs[0], cs[1], "sell"), ("C", cw[0], cw[1], "buy")], cr - cT(cs[0]) + cT(cw[0]), max(wd - cr, 0.01), True, "credit")
    # NO NAKED SHORT OPTIONS (house rule; Brad 2026-10-18 "fix trade_types"): the naked short put / short call / short straddle the engine used to rank
    # (and the board showed as 'best' - BSX, APO, IDXX ... on Oct 17) are not built at all; their defined-risk versions above/below are.
    if c0 and p0:
        add("Long straddle (ATM)", [("C", c0[0], c0[1], "buy"), ("P", p0[0], p0[1], "buy")], cT(c0[0]) + pT(p0[0]) - c0[1] - p0[1], c0[1] + p0[1], True, "long vol")
    cs0 = opt(calls, S0, "sell"); ps0 = opt(puts, S0, "sell")
    fcw = opt(calls, S0 * (1 + W), "buy"); fpw = opt(puts, S0 * (1 - W), "buy")       # iron fly = the short straddle with bought wings W away
    if cs0 and ps0 and fcw and fpw and fpw[0] < ps0[0] and fcw[0] > cs0[0]:
        cr = cs0[1] + ps0[1] - fcw[1] - fpw[1]; wd = max(fcw[0] - cs0[0], ps0[0] - fpw[0])
        if 0 < cr < wd: add(f"Iron fly ({W*100:.0f}% wings)", [("P", fpw[0], fpw[1], "buy"), ("P", ps0[0], ps0[1], "sell"), ("C", cs0[0], cs0[1], "sell"), ("C", fcw[0], fcw[1], "buy")],
            cr - cT(cs0[0]) - pT(ps0[0]) + cT(fcw[0]) + pT(fpw[0]), max(wd - cr, 0.01), True, "short vol")
    ips = opt(puts, min(q(20), S0 * 0.98), "sell"); ipw = opt(puts, min(q(20), S0 * 0.98) * (1 - WING), "buy")
    ics = opt(calls, max(q(80), S0 * 1.02), "sell"); icw = opt(calls, max(q(80), S0 * 1.02) * (1 + WING), "buy")
    if ips and ipw and ics and icw and ipw[0] < ips[0] < ics[0] < icw[0]:
        cr = ips[1] - ipw[1] + ics[1] - icw[1]; wd = max(ips[0] - ipw[0], icw[0] - ics[0])
        if 0 < cr < wd: add("Iron condor", [("P", ipw[0], ipw[1], "buy"), ("P", ips[0], ips[1], "sell"), ("C", ics[0], ics[1], "sell"), ("C", icw[0], icw[1], "buy")],
            cr - pT(ips[0]) + pT(ipw[0]) - cT(ics[0]) + cT(icw[0]), max(wd - cr, 0.01), True, "short vol")
    if cs: add("Covered call (long stock + short call)", [("stock", S0, "buy"), ("C", cs[0], cs[1], "sell")], (ST - S0) + cs[1] - cT(cs[0]), S0 - cs[1], True, "income")
    if ps: add("Covered put (short stock + short put)", [("stock", S0, "sell"), ("P", ps[0], ps[1], "sell")], (S0 - ST) + ps[1] - pT(ps[0]), S0 - ps[1], False, "income")
    # DIRECTION (Brad 2026-09-25): a structure may express the idea or be direction-neutral, never bet against it
    against = BEARISH if sgn > 0 else BULLISH
    S = [s_ for s_ in S if s_["name"].split(" (")[0] not in against]
    S = [s_ for s_ in S if s_["defined"] or s_["kind"] in ("stock", "income")]   # belt and braces: no undefined-risk OPTION structure is ever ranked
    out = []
    for s_ in S:
        pnl = np.asarray(s_["pnl"], dtype=float); risk = float(s_["risk"])
        if not np.isfinite(pnl).all() or risk <= 0: continue
        R = pnl / risk; f, g = kelly_g(R)
        stale = any(len(l) == 4 and False for l in s_["legs"])
        out.append({"name": s_["name"], "kind": s_["kind"], "defined": s_["defined"], "legs": [list(l) for l in s_["legs"]],
                    "pop": round(float((pnl > 0).mean() * 100), 1), "ev": round(float(pnl.mean()), 2), "ev_pct": round(float(pnl.mean() / risk * 100), 1),
                    "p5": round(float(np.percentile(R, 5) * 100), 1), "risk": round(risk, 2), "kelly": round(f, 2), "g": round(g * 100, 3)})
    out.sort(key=lambda r: -r["g"])
    return {"tk": tk, "S0": round(S0, 2), "exp": exp, "n_exp": n_exp, "h": h, "excess": round(excess * 100, 2), "shrink": round(shrink, 2), "live": round(live * 100), "W": round(W * 100),
            "q": {p: round(q(p), 2) for p in (10, 25, 50, 75, 90)}, "structures": out}

results, skipped = [], []
for c in CANDS:
    tk = c["sym"]
    if not single(tk): skipped.append({"sym": tk, "why": "ratio / futures - pair or outright only"}); continue
    try:
        r = evaluate(tk, c)
    except Exception as e:
        r = None; print(f"  {tk}: {str(e)[:70]}")
    if r and r.get("contra"): skipped.append({"sym": tk, "why": f"signal median does not beat the stock's own base in the idea's direction (excess {r['excess']:+.2f}%) - no directional edge to express"}); continue
    if r and r.get("no_quotes"): skipped.append({"sym": tk, "why": f"option chain not live ({r['live']}% of near strikes quoted) - run in market hours"}); continue
    if not r or not r["structures"]: skipped.append({"sym": tk, "why": "no usable option chain"}); continue
    b = r["structures"][0]
    if b["g"] <= 0: b = None
    size = None
    if b:
        q4 = b["kelly"] / 4
        if b["kind"] == "stock" or b["name"].startswith("Covered"):
            size = {"pct_nav": round(min(q4, STK_CAP) * 100, 2)}
        else:
            size = {"risk_pct_nav": round(min(q4, OPT_RISK_CAP) * 100, 3), "risk_per_contract": round(b["risk"] * 100, 2)}
    results.append({**r, "idea": {k: c[k] for k in ("sym", "dir", "win", "base", "edge", "med", "n", "k", "buckets", "anchor", "dur", "lead")}, "best": b, "size": size})
    print(f"  {tk:5} {c['dir']:5} edge {c['edge']:+5.1f} | exp {r['exp']} ({r['n_exp']}s) | best: " + (f"{b['name']} POP {b['pop']}% EV/risk {b['ev_pct']:+.1f}% g {b['g']:+.3f}" if b else "none positive"))
board = sorted([x for x in results if x["best"]], key=lambda x: -x["best"]["g"])
_dead = sum(1 for x in skipped if x["why"].startswith("option chain not live"))
# a THIN board is as bad as none (2026-09-23 09:45: 20 of 23 single names had dead chains 15 min after the open, the board fell to 3
# names and the day's tranche plan came out EMPTY). If most single names could not be priced, keep the last good board.
if _dead and _dead >= max(1, len(results)):
    print(f"trade-type engine: option chains not live for {_dead} names vs {len(results)} priced - kept the last good board, nothing overwritten"); sys.exit(2)
(WEB / "data" / "best_trades.json").write_text(json.dumps({"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "funnel": len(CANDS), "evaluated": len(results),
    "board": board, "skipped": skipped}, separators=(",", ":"), default=float), encoding="utf-8")
print(f"trade-type engine: {len(CANDS)} funnel ideas -> {len(results)} evaluated -> {len(board)} with a positive-growth structure | skipped {len(skipped)}")

# ══════════════ page ══════════════
def _q(x, p): return x["q"].get(p, x["q"].get(str(p), float("nan")))   # int keys in memory, str keys after a JSON round-trip
def legs_txt(b, exp):
    out = []
    for l in b["legs"]:
        if l[0] == "stock": out.append(("buy" if l[2] == "buy" else "short") + f" stock @ {l[1]:,.2f}")
        else: out.append(("buy" if l[3] == "buy" else "sell") + f" {exp[5:]} {l[1]:g}{l[0]} @ {l[2]:.2f}")
    return " &middot; ".join(out)
KCOL = {"stock": "#2C5468", "vertical": "#1B7A43", "credit": "#0E6B7A", "short vol": "#B4711E", "long vol": "#7B4FA6", "income": "#8A5A00"}
rows_html, detail = "", ""
for i, x in enumerate(board, 1):
    b, it = x["best"], x["idea"]; sz = x.get("size") or {}
    if "pct_nav" in sz: szt = f'{sz["pct_nav"]:g}% NAV notional'
    elif sz: szt = f'risk {sz["risk_pct_nav"]:g}% NAV<br><span class=dim>${sz["risk_per_contract"]:,.0f} risk per contract</span>'
    else: szt = "&mdash;"
    und = "" if b["defined"] else " <span class=und>undefined risk</span>"
    rows_html += (f'<tr class="clk" onclick="tt(&#39;{x["tk"]}&#39;)"><td class="rk">{i}</td><td class="l"><b>{x["tk"]}</b> <span class="{it["dir"]}">{it["dir"]}</span><br><span class=dim>{it["anchor"]} &middot; edge {it["edge"]:+.0f} &middot; {it["dur"]}</span></td>'
                  f'<td class="l"><span class="kt" style="--c:{KCOL.get(b["kind"], "#63727E")}">{b["kind"]}</span> <b>{b["name"]}</b>{und}<br><span class=dim>{legs_txt(b, x["exp"])}</span></td>'
                  f'<td><b>{b["pop"]:.0f}%</b></td><td class="{"up" if b["ev"] > 0 else "dn"}">{b["ev_pct"]:+.1f}%</td><td>{b["p5"]:+.0f}%</td><td><b>{b["g"]:.2f}</b></td><td>{szt}</td></tr>')
    alt = ""
    for s_ in x["structures"]:
        u2 = "" if s_["defined"] else " <span class=und>undefined</span>"
        alt += (f'<tr><td class="l">{s_["name"]}{u2}</td><td>{s_["pop"]:.0f}%</td><td class="{"up" if s_["ev"] > 0 else "dn"}">{s_["ev_pct"]:+.1f}%</td>'
                f'<td>{s_["p5"]:+.0f}%</td><td>{s_["g"]:.2f}</td><td class="l dim">{legs_txt(s_, x["exp"])}</td></tr>')
    detail += (f'<div class="det" id="d_{x["tk"]}" hidden><h3>{x["tk"]} &mdash; every structure, ranked</h3><div class="sm">Spot {x["S0"]:,.2f} &middot; expiry {x["exp"]} ({x["n_exp"]} sessions) &middot; signal excess {x["excess"]:+.2f}% (after a {x["shrink"]:.2f} sample shrink) &middot; '
               f'scenario price at expiry p10 {_q(x, 10):,.2f} / p50 {_q(x, 50):,.2f} / p90 {_q(x, 90):,.2f} &middot; {x["live"]}% of near strikes live-quoted</div>'
               f'<div class="tw"><table><thead><tr><th class="l">Structure</th><th>POP</th><th>EV / risk</th><th>5th pct</th><th>Kelly growth</th><th class="l">Legs</th></tr></thead><tbody>{alt}</tbody></table></div></div>')
skip_html = "".join(f'<li><b>{s_["sym"]}</b> &mdash; {s_["why"]}</li>' for s_ in skipped)
CSS = """<style>
:root{--acc:#2C5468;--ink:#14212B;--mut:#63727E;--line:#DCE4E8;--bg:#EEF2F4;--up:#1B7A43;--dn:#C0392B}
body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums}
.wrap{max-width:1280px;margin:0 auto;padding:18px 20px 60px}.intro{background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px 22px;margin:14px 0;border-top:3px solid var(--acc)}
.intro h1{font-size:20px;margin:0 0 6px}.intro p{font-size:13px;line-height:1.65;color:#33424E;margin:6px 0 0;max-width:1000px}
.tw{overflow-x:auto;background:#fff;border:1px solid var(--line);border-radius:12px}table{width:100%;border-collapse:collapse;font-size:12.5px}
th{font-size:10px;color:var(--mut);text-transform:uppercase;letter-spacing:.04em;padding:9px 8px;border-bottom:1px solid var(--line);text-align:center;white-space:nowrap}
td{padding:8px 8px;border-bottom:1px solid #F0F3F5;text-align:center;vertical-align:top}td.l,th.l{text-align:left}td.rk{font-weight:800;color:var(--acc)}
.dim{color:var(--mut);font-size:11px}.sm{font-size:12px;color:var(--mut);margin:4px 2px 8px;line-height:1.5}td.up{color:var(--up)}td.dn{color:var(--dn)}
.long{color:var(--up);font-weight:800;font-size:10.5px;text-transform:uppercase}.short{color:var(--dn);font-weight:800;font-size:10.5px;text-transform:uppercase}
.kt{font-size:9px;font-weight:800;text-transform:uppercase;letter-spacing:.04em;color:var(--c);border:1px solid var(--c);border-radius:8px;padding:1px 6px}
.und{font-size:9px;font-weight:800;color:#fff;background:var(--dn);border-radius:8px;padding:1px 6px}tr.clk{cursor:pointer}tr.clk:hover td{background:#F1F6F8}
.det{margin-top:16px}.det h3{font-size:15px;margin:0 2px 2px}.note{font-size:11.5px;color:var(--mut);margin-top:14px;line-height:1.6;max-width:1050px}.note li{margin:2px 0}
</style>"""
EMPTY = '<tr><td colspan=8 class=dim style="padding:18px">No idea has a positive-growth structure on live quotes.</td></tr>'
html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Best Trades · Trade-Type Engine</title>{CSS}</head><body>
{_aq_chrome_header("Best Trades", f"The trade-type engine - every testing idea, the best structure for it - {_fmt_stamp()}")}
{_build_research_nav_html("TESTING", "🎛 Best Trades")}
<div class="wrap">
 <div class="intro"><h1>Best Trades &mdash; the highest-expectancy trade type for every idea</h1>
  <p>Every idea that clears the Testing-15 bar ({len(CANDS)} in the funnel, from all ten testing buckets) comes in. For each single stock or ETF, the engine builds a distribution of prices at the nearest option expiry &mdash; the stock's own return distribution over that many sessions (its shape only - the trailing trend is removed, because past drift is not an edge), centred on the signal's measured excess over its base (shrunk for sample size) &mdash; then prices every structure off <b>today's live option chain</b> and scores it across every scenario.</p>
  <p>Ranked by <b>Kelly growth</b> &mdash; risk-adjusted expectancy &mdash; not by probability of profit alone: selling far out-of-the-money options always "wins" most of the time until the tail arrives. Probability of profit (POP), expected value on risk capital and the 5th-percentile outcome sit beside it. Naked short options are never built (house rule) - short premium is always a defined-risk spread, iron condor or iron fly. Sizes are a quarter of Kelly, capped at 0.75% of NAV at risk for options and 7.5% notional for stock. <b>Staged for review &mdash; nothing is placed.</b> Click a row for every structure the engine tried.</p></div>
 <div class="tw"><table><thead><tr><th>#</th><th class="l">Idea</th><th class="l">Best structure</th><th>POP</th><th>EV / risk</th><th>5th pct</th><th>Kelly growth</th><th>Suggested size</th></tr></thead><tbody>{rows_html or EMPTY}</tbody></table></div>
 {detail}
 <div class="note"><b>Not evaluated ({len(skipped)}):</b><ul>{skip_html}</ul>
 Assumptions: held to expiry; buys at mid + 25% of the spread, sells at mid &minus; 25%; live two-sided quotes only, legs wider than 35% of mid rejected; undefined-risk structures carry a 20%-of-spot risk capital. The scenario distribution is a model &mdash; there is no option price history to backtest structures directly. Educational research, not advice.</div>
</div>
<script>function tt(k){{document.querySelectorAll('.det').forEach(d=>d.hidden=d.id!=='d_'+k);var e=document.getElementById('d_'+k);if(e)e.scrollIntoView({{behavior:'smooth',block:'start'}});}}</script>
{_aq_chrome_footer(f"Best Trades · {_fmt_stamp()} · {len(board)} trades · {len(CANDS)} ideas in the funnel")}
</body></html>"""
(WEB / "best_trades.html").write_text(html, encoding="utf-8")
print(f"Saved: web/best_trades.html ({len(html):,} bytes)")
