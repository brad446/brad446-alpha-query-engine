"""
macro_view.py - the MACRO tab body for the AQI terminal (aqi_trading.py writes web_trading/macro.html with it).
Reads web/data/macro_dials.json (macro_dials.py, refreshed every P&L pass). Uses the terminal's own dial / table CSS.
FX dials read the DOLLAR in every pair: right = dollar strong. Rates dials: right = yields / curve high vs the 200d.
"""
import json, math, html
from pathlib import Path
E = html.escape
DATA = Path(__file__).parent / "web/data/macro_dials.json"
RULE_TXT = {"R1_trend_breakout": "trend breakout", "R4_turn_up": "turn up", "R5_new_65d_extreme": "new 65d extreme", "R7_state_match": "state match",
            "X1_rates_up": "rates-up regime", "E1_stretch_high": "stretched at a new high", "E2_stretch": "stretched", "E3_surge": "5d surge"}
PAIR_TXT = {"DXY": "Dollar index", "UUP": "Dollar ETF", "EURUSD": "Euro", "USDJPY": "Yen", "GBPUSD": "Sterling", "AUDUSD": "Aussie", "NZDUSD": "Kiwi",
            "USDCAD": "Loonie", "USDCHF": "Swiss franc", "USDSEK": "Krona", "USDNOK": "Krone", "USDCNY": "Yuan", "USDMXN": "Peso", "USDZAR": "Rand",
            "USDBRL": "Real", "USDKRW": "Won", "AUDJPY": "Aussie / yen", "CHFJPY": "Franc / yen"}

def gauge(value, vmin, vmax, color):
    W, H, cx, cy, r, sw = 170, 100, 85, 90, 66, 12
    aof = lambda v: 180 - 180 * max(0.0, min(1.0, (v - vmin) / (vmax - vmin)))
    poly = lambda a0, a1, n=44: " ".join(f"{cx + r * math.cos(math.radians(a)):.1f},{cy - r * math.sin(math.radians(a)):.1f}"
                                        for a in (a0 + (a1 - a0) * i / n for i in range(n + 1)))
    av = aof(value); a0 = aof(0)
    nx, ny = cx + (r - 2) * math.cos(math.radians(av)), cy - (r - 2) * math.sin(math.radians(av))
    return (f'<svg viewBox="0 0 {W} {H}" class="gsvg" xmlns="http://www.w3.org/2000/svg">'
            f'<polyline points="{poly(180, 0)}" fill="none" stroke="#1c2430" stroke-width="{sw}" stroke-linecap="round"/>'
            f'<polyline points="{poly(a0, av)}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round"/>'
            f'<line x1="{cx}" y1="{cy}" x2="{nx:.1f}" y2="{ny:.1f}" stroke="#e8eef5" stroke-width="2.4"/>'
            f'<circle cx="{cx}" cy="{cy}" r="4.5" fill="#e8eef5"/></svg>')

def zcol(z):
    a = abs(z or 0)
    return "#f85149" if a >= 2.5 else ("#e3b341" if a >= 1.5 else "#7aa2c8")

def sg(v, d=2, u=""):
    return "—" if v is None else f"{'+' if v > 0 else ''}{v:.{d}f}{u}"

def chips(x):
    out = []
    for e in x.get("ext", []): out.append(f'<div class="mchip warn">{E(e)}</div>')
    for s in x.get("strength", []):
        out.append(f'<div class="mchip">USD strength · {RULE_TXT.get(s["rule"], s["rule"])}: {s["win"]:.0f}% vs {s["base"]:.0f}% (n{s["n"]}) · Brier size {s["blend"]:.1f}%</div>')
    for f in x.get("fade", []):
        good = (f["win"] or 0) > (f["base"] or 0)
        out.append(f'<div class="mchip {"good" if good else "bad"}">Fade test · {RULE_TXT.get(f["rule"], f["rule"])}: {f["win"]:.0f}% vs {f["base"]:.0f}% 10d'
                   f'{" · " + format(f["win21"], ".0f") + "% vs " + format(f["base21"], ".0f") + "% 21d" if f.get("win21") is not None else ""} (n{f["n"]}) · Brier size {f["blend"]:.1f}%</div>')
    return "".join(out)

def fx_card(x):
    usd_up = x["chg1d_pct"] * x["sign"] > 0
    v = f'{x["price"]:.4f}' if x["price"] < 20 else f'{x["price"]:.2f}'
    day = f'<span class="{"up" if usd_up else "dn"}" style="font-size:12px"> {sg(x["chg1d_pct"], 2, "%")}</span>'
    sub = (f'USD {sg(x["z200"], 1, "σ")} vs 200d · 21d USD {sg(x["usd_ret21"], 1, "%")}'
           + (f' ({x["pct21"]}th pct)' if x.get("pct21") is not None else ""))
    return (f'<div class="dial mdial"><div class="dl">{E(PAIR_TXT.get(x["name"], x["name"]))} · {E(x["name"])}</div>{gauge(x["z200"], -3, 3, zcol(x["z200"]))}'
            f'<div class="dv" style="font-size:19px">{v}{day}</div><div class="ds">{sub}</div>{chips(x)}</div>')

def rate_card(r):
    lvl = f'{r["level"]:.2f}<span class="u">%</span>' if r["kind"] == "yield" else f'{r["level"]*100:.0f}<span class="u"> bp</span>'
    sub = f'{sg(r["chg1d_bp"], 1, "bp")} today · 5d {sg(r["chg5_bp"], 0, "bp")} · 21d {sg(r["chg21_bp"], 0, "bp")}' + (f' ({r["pct21"]}th pct)' if r.get("pct21") is not None else "")
    ext = "".join(f'<div class="mchip warn">{E(e)}</div>' for e in r.get("ext", []))
    return (f'<div class="dial mdial"><div class="dl">{E(r["name"])}{" curve" if r["kind"] == "curve" else ""}</div>{gauge(r["z200"], -4, 4, zcol(r["z200"]))}'
            f'<div class="dv" style="font-size:19px">{lvl}</div><div class="ds">{sub} · {sg(r["z200"], 1, "σ")} vs 200d</div>{ext}</div>')

def body():
    if not DATA.exists():
        return '<div class="sec"><h2>Macro</h2><div class="d">No macro_dials.json yet - run macro_dials.py.</div></div>'
    d = json.loads(DATA.read_text(encoding="utf-8"))
    css = ('<style>.mgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(205px,1fr));gap:10px;margin-top:10px}'
           '.mdial .ds{min-height:26px}.mchip{font-size:10.5px;line-height:1.35;color:#c9d3df;background:#0c1219;border:1px solid #1c2430;border-radius:7px;'
           'padding:4px 7px;margin-top:5px;text-align:left}.mchip.warn{color:#e3b341;border-color:#e3b34155}.mchip.good{color:#3fb950;border-color:#3fb95055}'
           '.mchip.bad{color:#f0883e;border-color:#f0883e55}</style>')
    grp = lambda g: [x for x in d["fx"] if x["group"] == g]
    usd_n = sum(1 for x in d["fx"] if x["group"] in ("g10", "em") and x["z200"] >= 1.5)
    tot = sum(1 for x in d["fx"] if x["group"] in ("g10", "em"))
    blends = [s["blend"] for x in d["fx"] for s in x["strength"]] + [f["blend"] for x in d["fx"] for f in x["fade"]]
    head = (f'<div class="sec"><h2>Macro dials <span class="dim" style="font-size:12px;font-weight:600">· refreshed {E(d["generated"])} (every P&amp;L pass)</span></h2>'
            f'<div class="d">FX dials read the <b>dollar</b> in every pair (right = dollar strong), as its distance from the 200-day average in standard deviations; '
            f'the dollar is 1.5σ+ strong against <b>{usd_n} of {tot}</b> currencies. Each card shows what our dollar-strength study and the dollar-exhaustion fade test '
            f'say today, win rate vs that pair\'s own base, with the house Brier size (Brier only since 2026-11-02).'
            + (' <b>The Blend is 0 on every FX idea firing today</b> (the medians are too small for Kelly) - nothing here is tradeable without a deliberate override.' if blends and max(blends) == 0 else "")
            + '</div></div>')
    out = [css, head]
    for g, t in (("index", "Dollar"), ("g10", "G10 vs the dollar"), ("em", "Emerging markets vs the dollar"), ("cross", "Crosses")):
        cards = grp(g)
        if cards: out.append(f'<div class="kz" style="margin-top:18px">{t}</div><div class="mgrid">{"".join(fx_card(x) for x in cards)}</div>')
    if d.get("rates"):
        out.append('<div class="kz" style="margin-top:22px">US rates · live (CBOE yield indexes)</div>'
                   f'<div class="mgrid">{"".join(rate_card(r) for r in d["rates"])}</div>')
    if d.get("global"):
        rows = ""
        for r in d["global"]:
            lvl = r["level"]; unit = r.get("unit") or ""
            lv = f'{lvl/100:.2f}%' if (r["kind"] == "outright" and unit == "bp") else f'{lvl:.0f} {E(unit)}'
            rows += (f'<tr><td class="lng" style="text-align:left">{E(r["name"])}</td><td>{lv}</td><td class="{"up" if (r.get("ch21") or 0) > 0 else "dn"}">{sg(r.get("ch21"), 0, " bp")}</td>'
                     f'<td>{"" if r.get("pct21") is None else format(r["pct21"], ".0f") + "th"}</td><td class="tag">{E(", ".join(r.get("ext") or []))}</td>'
                     f'<td class="fl">{E("; ".join(r.get("passing") or []))}</td><td class="dim">{E(str(r.get("asof") or ""))}</td></tr>')
        out.append('<div class="kz" style="margin-top:22px">Global rates &amp; curves · nightly study (US spliced with IBKR futures)</div>'
                   '<div class="tw"><table><thead><tr><th style="text-align:left">Instrument</th><th>Level</th><th>21d</th><th>21d pct (2y)</th><th>Extreme</th>'
                   f'<th style="text-align:left">Study ideas passing today</th><th>As of</th></tr></thead><tbody>{rows}</tbody></table></div>')
    src = d.get("sources", {})
    out.append(f'<div class="dnote">Sources: FX closes Yahoo (despiked, today\'s live bar included); US yields CBOE ^IRX/^FVX/^TNX/^TYX; strength ideas '
               f'{E(str(src.get("fx_ideas") or "-"))}; fade test {E(str(src.get("fx_exhaustion") or "-"))}; global rates study {E(str(src.get("global_rates") or "-"))}. '
               f'Research readings, not signals: FX edges here are small (medians 0.1-0.4% over 10 sessions) and correlated across pairs.</div>')
    return "".join(out)
