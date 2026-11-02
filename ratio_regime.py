"""
ratio_regime.py - let the DATA dictate fade vs momentum for every ratio spread, regime by regime (Brad 2026-10-04: "let the data dictate
if its a fade or a momentum trade... create stop points: Nov 21, April 23, Oct 30 23, Trump election 24, Tariff 25 (April), March 1 26").

  EVENT     a ratio in pairs.csv STRETCHED: the Spread Lab z-score zc (pairs_study.metrics: mean over the 21/65/200d MAs of the distance-to-MA
            z-scored on a trailing 756-day window - rebuilt here causally, day by day) at >= +1 (rich) or <= -1 (cheap). In-state days are
            de-overlapped to one event per 21 sessions (the pair time rung).
  OUTCOME   the ratio's move over the next 21 sessions. MOMENTUM = it kept going in the stretch's direction (rich -> up, cheap -> down);
            FADE = it reversed. Only events whose 21-session window has fully elapsed are counted.
  WINDOWS   'stop points' = regime starts, each window runs from its start to today: all history (2019+, the z needs ~3y), Nov-21, Apr-23,
            Oct-30-23, Trump election (2024-11-05), Tariffs (2025-04-02), War (2026-03-01). Each window's BASE = the share of ALL days in that
            window whose 21-session move went the same way - so a window's own drift is never mistaken for an edge.
  VERDICT   for today's stretch side (rich or cheap), on events of the SAME side: the most recent window with >= 10 events is the regime
            window. MOMENTUM or FADE when that window's edge over its base is >= 5 points with p < 0.10 (binomial) and the median signed move
            agrees; else NO EDGE. Sign flips across windows are reported, not hidden. Sizing: house Kelly + adapted Brier on the regime
            window -> Blend (both must see an edge).
  OUT       web/data/ratio_regime.json   (python ratio_regime.py; reads web/data/pair_universe.json written by pairs_study.py)
"""
import json, math, re, sys
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import binomtest

D = Path(__file__).resolve().parent; sys.path.insert(0, str(D))
import zone_engine as Z
import tw_model as TWM                                      # house desk size (Brier only since 2026-11-02)

MAS, ZLOOK, H, MIN_N, EDGE_PTS, P_MAX = [21, 65, 200], 756, 21, 10, 5.0, 0.10
WINDOWS = [("All (2019+)", None), ("Nov-21", "2021-11-01"), ("Apr-23", "2023-04-01"), ("Oct-30-23", "2023-10-30"),
           ("Election-24", "2024-11-05"), ("Tariffs-25", "2025-04-02"), ("War-26", "2026-03-01")]


def load_pairs():
    out = []
    for line in (D / "pairs.csv").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        p = [x.strip() for x in line.split(",")]
        if len(p) >= 2 and p[0] and p[1]:
            out.append((p[0], p[1], p[2] if len(p) > 2 else f"{p[0]}/{p[1]}", p[3] if len(p) > 3 else ""))
    return out


def zc_series(r: pd.Series) -> pd.Series:
    zs = []
    for m in MAS:
        dist = r / r.rolling(m).mean() - 1
        mu, sd = dist.rolling(ZLOOK, min_periods=252).mean(), dist.rolling(ZLOOK, min_periods=252).std()
        zs.append((dist - mu) / sd)
    return pd.concat(zs, axis=1).mean(axis=1, skipna=False)


def window_stats(r, zc, fwd, side, start):
    """events of `side` (+1 rich / -1 cheap) in the window -> momentum hit rate vs the window's own base."""
    idx = r.index; m = pd.Series(True, index=idx) if start is None else pd.Series(idx >= pd.Timestamp(start), index=idx)
    state = (zc >= 1) if side > 0 else (zc <= -1)
    ev, last = [], -10**9
    for i, (flag, ok) in enumerate(zip(state.values, m.values)):
        if flag and ok and i - last > H and not np.isnan(fwd.iloc[i]):
            ev.append(i); last = i
    allf = fwd[m & fwd.notna() & zc.notna()]
    if len(allf) < 40:
        return None
    mom_base = ((allf * side) > 0).mean() * 100               # share of all window days whose 21d move went the stretch's way
    if not ev:
        return {"n": 0, "mom_base": round(mom_base, 1)}
    sm = fwd.iloc[ev] * side                                   # signed move: + = momentum, - = fade
    k = int((sm > 0).sum()); n = len(ev); mw = k / n * 100
    p_m = binomtest(k, n, mom_base / 100).pvalue
    return {"n": n, "mom_win": round(mw, 1), "mom_base": round(mom_base, 1), "fade_win": round(100 - mw, 1), "fade_base": round(100 - mom_base, 1),
            "med_signed": round(float(sm.median()) * 100, 2), "p": round(p_m, 3), "first": str(idx[ev[0]].date()), "last": str(idx[ev[-1]].date())}


def size(win, base, n, med):
    kq, _ = Z.kelly_q(win, n, med)
    e = (win - base) / 100 * n / (n + 25); b = min(med, 8) / 3
    bq = 0.0 if (e <= 0 or b <= 0) else min(max(Z.BRIER_C * e * b, Z.BMIN), Z.BMAX)
    return round(kq * 100, 2), round(bq * 100, 2), round(TWM.blend_size(win, base, n, max(med, 0))["blend"] * 100, 2)   # desk size = house Brier band, no floor (2026-11-02)      # third = the desk size: BRIER ONLY (Brad 2026-11-02, 'switch to Brier'): the desk size = the house band on Brier alone; Kelly is shown for reference only


RECENT = ["Oct-30-23", "Election-24", "Tariffs-25", "War-26"]
ALIAS = {"^GSPC": "SPY", "^NDX": "QQQ", "^RUT": "IWM", "^RUI": "IWB", "XLG": "SPY"}


def fam_call(pooled, fam):
    """the family's direction = its most recent regime window that is not 'mixed'."""
    P = pooled.get(fam, {})
    for name, _ in reversed(WINDOWS):
        v = P.get(name)
        if v and v["regime"] != "mixed":
            return v["regime"], name, v["edge"], v["n"]
    return "mixed", None, None, None


def candidates(out):
    """stretched today + the family has a direction + the ratio's OWN recent windows (n>=5) agree (majority >= 5 pts, none >= 5 against);
    inverse pairs / index twins collapsed. Sized on the ratio's strongest agreeing window (house Kelly + adapted Brier -> Blend)."""
    seen, cands, rej = set(), [], []
    for x in sorted([r for r in out["rows"] if r["state"] != "neutral"], key=lambda r: -abs(r["zc"])):
        a, b = x["pair"].split("/")
        key = frozenset((ALIAS.get(a, a), ALIAS.get(b, b)))
        if key in seen:
            rej.append({"pair": x["pair"], "why": "duplicate of a stronger-stretched twin"})
            continue
        seen.add(key)
        fc, fw, fe, fn = fam_call(out["pooled"], x["group"])
        src = x["group"]
        if fc == "mixed":
            fc, fw, fe, fn = fam_call(out["pooled"], "ALL")
            src = "ALL"
        if fc == "mixed":
            rej.append({"pair": x["pair"], "why": "no family direction"})
            continue
        want = -1 if fc == "FADE" else 1
        ws = x["windows"][x["state"]]
        rec = {w: ws[w] for w in RECENT if ws.get(w) and ws[w].get("n", 0) >= 5}
        signs = {w: round(float(v["mom_win"] - v["mom_base"]), 1) for w, v in rec.items()}
        agree = [w for w, e in signs.items() if e * want >= EDGE_PTS]
        against = [w for w, e in signs.items() if e * want <= -EDGE_PTS]
        if not rec or len(agree) < max(1, (len(rec) + 1) // 2) or against:
            rej.append({"pair": x["pair"], "why": f"own recent record does not agree with {src} {fc}", "signs": signs})
            continue
        best = max(agree, key=lambda w: rec[w]["n"])
        v = rec[best]
        if fc == "FADE":
            win, base, med = v["fade_win"], v["fade_base"], -v["med_signed"]
        else:
            win, base, med = v["mom_win"], v["mom_base"], v["med_signed"]
        k, br, bl = size(win, base, v["n"], max(med, 0.0001))
        side = 1 if x["state"] == "rich" else -1
        long_leg = a if (side > 0) == (fc == "MOMENTUM") else b
        short_leg = b if long_leg == a else a
        cands.append({"pair": x["pair"], "label": x["label"], "group": x["group"], "zc": x["zc"], "state": x["state"], "call": fc,
                      "family": f"{src} {fc} ({fw} {fe:+.1f}, pooled n{fn})", "long": long_leg, "short": short_leg, "window": best,
                      "n": v["n"], "win": win, "base": base, "med": round(med, 2), "p": v["p"], "signs": signs,
                      "kelly": k, "brier": br, "blend": bl, "admissible": v["n"] >= MIN_N})
    cands.sort(key=lambda c: (-c["blend"], -c["admissible"], -(c["win"] - c["base"])))
    return cands, rej


def held_pairs():
    """open ratio pairs on the desk (<stem>_dNN_<leg> ids) - markers only, no P&L (research page)."""
    import re
    try:
        pos = json.loads((D / "web/data/option_positions.json").read_text(encoding="utf-8"))
    except Exception:
        return []
    st = {}
    for p in pos:
        m = re.match(r"([a-z]+_d\d\d)_[a-z]+$", p.get("id", ""))
        if m and not p.get("closed"):
            st.setdefault(m.group(1), []).append(p)
    out = []
    for legs in st.values():
        L = [l for l in legs if l.get("side") == "Long"]
        S = [l for l in legs if l.get("side") == "Short"]
        if len(L) == 1 and len(S) == 1:
            out.append({"long": L[0]["ticker"], "short": S[0]["ticker"]})
    return out


def render(out, ZC=None, DATES=None, ST=None):
    """web/ratio_regime.html - research site, TESTING > Fade vs Momentum."""
    try:
        from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer, _fmt_stamp
    except Exception:
        _build_research_nav_html = lambda *a, **k: ""
        _aq_chrome_header = lambda *a, **k: ""
        _aq_chrome_footer = lambda *a, **k: ""
        _fmt_stamp = lambda: pd.Timestamp.now().strftime("%b %d, %Y")
    W = [w for w, _ in WINDOWS]

    def cell(v):
        if not v:
            return '<td class="na">-</td>'
        e = v["edge"]
        a = min(abs(e) / 20, 1)
        bg = f"rgba(176,58,46,{0.10 + 0.55 * a:.2f})" if e < 0 else f"rgba(27,122,110,{0.10 + 0.55 * a:.2f})"
        tag = {"FADE": "FADE", "MOMENTUM": "MOM"}.get(v["regime"], "")
        tip = f'momentum win {v["mom_win"]}% vs base {v["mom_base"]}%, p {v["p"]}'
        return f'<td style="background:{bg}" title="{tip}"><b>{e:+.1f}</b>{(" " + tag) if tag else ""}<span>n{v["n"]}</span></td>'

    fams = ["ALL"] + sorted(k for k in out["pooled"] if k != "ALL")
    pid = lambda f: "pc_" + re.sub(r"[^A-Za-z0-9]", "_", f)
    regime = "".join(f'<tr><th>{"All ratios" if f == "ALL" else f}</th>' + "".join(cell(out["pooled"][f].get(w)) for w in W)
                     + f'<td id="{pid(f)}" class="yours">-</td></tr>' for f in fams)
    nz = lambda t: ALIAS.get(t, t)                                    # index twins (^GSPC = SPY, ^NDX = QQQ, ...)
    held = {(nz(h["long"]), nz(h["short"])) for h in out.get("held", [])}

    def heldmark(a, b):
        a, b = nz(a), nz(b)
        if (a, b) in held:
            return '<span class="held">HELD same way</span>'
        if (b, a) in held:
            return '<span class="held warn">HELD opposite way</span>'
        return ""

    def sg(d):
        return " ".join(f'<span class="sg {"f" if e < 0 else "m"}">{w.split("-")[0]} {e:+.0f}</span>' for w, e in d.items()) or "-"

    crow = ""
    for c in out["candidates"]:
        hm = heldmark(c["long"], c["short"])
        thin = "" if c["admissible"] else ' <span class="warnx">(below 10: thin)</span>'
        crow += (f'<tr class="{"" if c["admissible"] else "thin"}"><td><b>{c["pair"]}</b><div class="sm">{c["label"]}</div>{hm}</td>'
                 f'<td>{c["state"]} {c["zc"]:+.2f}</td><td><span class="call {c["call"][0]}">{c["call"]}</span></td>'
                 f'<td><b>long {c["long"]} / short {c["short"]}</b></td><td>{c["window"]} &middot; n{c["n"]}{thin}</td>'
                 f'<td>{c["win"]:.0f}% vs {c["base"]:.0f}% <span class="sm">(+{c["win"] - c["base"]:.0f})</span></td><td>{c["med"]:+.2f}%</td>'
                 f'<td>{c["p"]}</td><td>{c["kelly"]:.1f} / {c["brier"]:.1f} / <b>{c["blend"]:.1f}%</b></td>'
                 f'<td class="sm">{sg(c["signs"])}</td><td class="sm">{c["family"]}</td></tr>')
    srows = ""
    rej = {r["pair"]: r for r in out["filtered"]}
    cset = {c["pair"] for c in out["candidates"]}
    for x in sorted([r for r in out["rows"] if r["state"] != "neutral"], key=lambda r: -abs(r["zc"])):
        v = x["verdict"]
        ws = x["windows"][x["state"]]
        cells = ""
        for w in W:
            d = ws.get(w)
            if d and d.get("n", 0) >= 5:
                val = float(d["mom_win"] - d["mom_base"])
                cells += f'<td class="{"f" if val < 0 else "m"}">{val:+.0f}<span>n{d["n"]}</span></td>'
            else:
                cells += '<td class="na">-</td>'
        why = rej.get(x["pair"], {}).get("why", "candidate" if x["pair"] in cset else "")
        srows += (f'<tr><td><b>{x["pair"]}</b>{heldmark(*x["pair"].split("/"))}</td><td class="sm">{x["group"]}</td>'
                  f'<td>{x["state"]} {x["zc"]:+.2f}</td>{cells}<td>{v["call"]}</td><td class="sm">{why}</td></tr>')
    import re as _re
    meta = [{"pair": x["pair"], "label": x["label"], "group": x["group"], "zc": x["zc"], "state": x["state"],
             "held": heldmark(*x["pair"].split("/"))} for x in out["rows"]]
    rrdata = {"H": H, "min_n": MIN_N, "edge": EDGE_PTS, "pmax": P_MAX, "default_start": "2023-10-30", "dates": DATES or [],
              "zc": ZC or {}, "st": ST or {}, "meta": meta}
    JS = open(Path(__file__).resolve().parent / "ratio_regime_explorer.js", encoding="utf-8").read().replace("__RRDATA__", json.dumps(rrdata, separators=(",", ":")))
    btns = "".join(f'<button class="stbtn" data-d="{d or "2019-01-01"}" onclick="setStart(&#39;{d or "2019-01-01"}&#39;)">{w}<span>{d or "2019"}</span></button>' for w, d in WINDOWS)
    QUERY = f"""<h2 id="ask">Ask the data</h2>
<div class="qwrap"><div class="qrow"><input id="qbox" type="text" placeholder="e.g. what happens when SPY/XLU trades above 1.85 on the z score over 21 days" onkeydown="if(event.key==='Enter')runQuery()" aria-label="Ask a question about a ratio">
<button class="pdfb" onclick="runQuery()">Run</button></div>
<div class="qex">Try: <a href="#" onclick="qTry('what happens when SPY/XLU trades above 1.85 on the z score');return false">SPY/XLU above 1.85 z</a>
<a href="#" onclick="qTry('GLD/QQQ below -1.5 z score over 10 days since 2023');return false">GLD/QQQ below -1.5 z, 10 days, since 2023</a>
<a href="#" onclick="qTry('SPY/RSP crosses above 1.5 z score since the election');return false">SPY/RSP crosses above 1.5 z since the election</a></div>
<div class="qctl">Adjust: horizon <input id="qH" type="number" min="1" max="63" value="{H}" onchange="runQuery()"> sessions &middot; from <input id="qS" type="date" min="2019-01-01" onchange="runQuery()">
&middot; events <select id="qM" onchange="runQuery()"><option value="stint">every stint (one per horizon)</option><option value="cross">first day of each cross</option></select></div>
<div id="qrb" class="qrb"></div>
<div class="note">Plain English in, an exact test out: the box only translates your words (any ratio in the Spread Lab universe; z-score or ratio level; above / below / crosses; a horizon; a start) and shows what it will run - every number is computed from the data. Results open in the pop-out with the chart, spaghetti, every event and the PDF button.</div></div>
"""
    EXPLORER = f"""<h2 id="explore">3 &middot; Explorer: pick any starting point, click any ratio to pop out its chart, spaghetti and every event</h2>
<div class="stbar">{btns}<label class="cust">custom start <input type="date" id="cust" min="2019-01-01" onchange="if(this.value)setStart(this.value)"></label>
<label class="cust"><input type="checkbox" onchange="SHOWALL=this.checked;run()"> show unstretched ratios too</label><span class="sm" id="xstat"></span></div>
<div class="note" style="margin-top:4px">From <b id="stLbl">-</b>: events, win vs base, median and verdict are recomputed in your browser for every ratio, on TODAY's stretch side, with the house rules (n &ge; {MIN_N}, {EDGE_PTS:.0f}+ pts, p &lt; {P_MAX}). The regime map's last column follows the same start. <span id="xcount"></span></div>
<div class="tw"><table><thead><tr><th>Ratio</th><th>Family</th><th>Today</th><th>Side tested</th><th>Events</th><th>Momentum win vs base</th><th>Edge (pts)</th><th>Median signed</th><th>p</th><th>Verdict</th></tr></thead><tbody id="xtb"><tr><td colspan="10">loading...</td></tr></tbody></table></div>
<div id="pop" class="pop" hidden onclick="if(event.target===this)closePop()"><div class="popbox" role="dialog" aria-modal="true" aria-labelledby="detH">
<div class="pophead"><h2 id="detH"></h2><div class="popbtns"><button class="pdfb" id="pdfBtn" onclick="downloadPdf()">&#11015; Download PDF</button><button class="popx" onclick="closePop()" aria-label="Close">&times;</button></div></div>
<div class="kpis" id="detK"></div>
<h3 class="ph">Ratio since the start, every event marked</h3><div id="detC"></div>
<h3 class="ph">Spaghetti: the ratio's path after each event (% from the event close)</h3>
<div class="sm" id="spagCap" style="margin:-4px 0 6px">One thin line per event in your window - green = it kept going (momentum), red = it snapped back (fade). Thick line = median of the events; dashed = any day in the same window (the base). Rich and cheap events are split because 'up' means opposite things for them.</div>
<div id="detS"></div>
<h3 class="ph">Every event and its outcome</h3>
<div class="tw"><table><thead><tr><th>Event date</th><th id="thS">Stretch</th><th>zc</th><th>Ratio</th><th>+5</th><th>+10</th><th id="thH">+{H}</th><th id="thBW">Best / worst inside {H}</th><th>Outcome</th></tr></thead><tbody id="detT"></tbody></table></div>
<div class="note">Outcomes are ratio moves from the event close. Best / worst are measured in the stretch's direction (momentum). Markers on the ratio chart: triangle-down = rich, triangle-up = cheap. Close with &times;, Esc or a click outside.</div>
</div></div>"""
    CSS = """<style>:root{--acc:#1B7A6E;--line:#E2E8EC;--mut:#5F6E78;--ink:#14212B}
body{margin:0;background:#F6F8F9;color:var(--ink);font:14px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
.wrap{max-width:1400px;margin:0 auto;padding:18px 16px 30px}h1{font-size:22px;margin:6px 0;text-wrap:balance}h2{font-size:16px;margin:26px 0 6px}
.intro p{max-width:1000px;color:#2B3A44;margin:6px 0}.tw{overflow-x:auto;background:#fff;border:1px solid var(--line);border-radius:12px}
table{border-collapse:collapse;width:100%;font-size:12.5px;font-variant-numeric:tabular-nums}
th,td{padding:7px 9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
thead th{background:#EEF3F5;font-size:11.5px;color:var(--mut);text-transform:uppercase;letter-spacing:.3px;white-space:nowrap}
td span{display:block;font-size:10.5px;color:var(--mut)}.na{color:#B9C3C9}.sm{font-size:11.5px;color:var(--mut)}
td.f{color:#9C2F23;font-weight:600}td.m{color:#0F6B5F;font-weight:600}
.call{display:inline-block;padding:2px 8px;border-radius:999px;font-weight:700;font-size:11px}.call.F{background:#F8E4E1;color:#9C2F23}.call.M{background:#DDF1EE;color:#0F6B5F}
.sg{display:inline-block;margin:1px 4px 1px 0;padding:1px 5px;border-radius:5px;font-size:10.5px}.sg.f{background:#F8E4E1;color:#9C2F23}.sg.m{background:#DDF1EE;color:#0F6B5F}
.held{display:inline-block;margin-top:3px;padding:1px 6px;border-radius:5px;background:#E6EEF8;color:#24476E;font-size:10.5px;font-weight:700}
.held.warn{background:#FCEBD4;color:#8A4B06}tr.thin td{opacity:.72}.warnx{display:inline;color:#8A4B06;font-size:11px}
.note{font-size:11.5px;color:var(--mut);margin-top:10px;line-height:1.6;max-width:1000px}
.kpis{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0}.kpi{background:#fff;border:1px solid var(--line);border-radius:10px;padding:10px 14px;min-width:150px}
.kpi b{display:block;font-size:20px}.kpi span{font-size:11.5px;color:var(--mut)}
.stbar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:8px 0}.stbtn{border:1px solid var(--line);background:#fff;border-radius:8px;padding:5px 10px;font:600 12px system-ui;cursor:pointer;color:var(--ink)}
.stbtn span{display:block;font-weight:400;font-size:10.5px;color:var(--mut)}.stbtn.on{background:var(--acc);color:#fff;border-color:var(--acc)}.stbtn.on span{color:#DDF1EE}
.stbtn:focus-visible,.clk:focus-visible{outline:2px solid #E8A838;outline-offset:2px}.cust{font-size:12px;color:var(--mut);display:flex;gap:6px;align-items:center;margin-left:6px}
tr.clk{cursor:pointer}tr.clk:hover td{background:#F2F7F8}tr.sel td{background:#E6F2F0}.call.X{background:#EEF2F4;color:#5F6E78}
.pop{position:fixed;inset:0;background:rgba(20,33,43,.55);z-index:1000;display:flex;align-items:flex-start;justify-content:center;padding:3vh 2vw;overflow-y:auto}
.pop[hidden]{display:none}.popbox{background:#fff;border-radius:14px;width:min(1280px,100%);padding:14px 18px 18px;box-shadow:0 20px 60px rgba(0,0,0,.35)}
.pophead{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;position:sticky;top:-14px;background:#fff;padding-top:6px;z-index:2}
.pophead h2{margin:2px 0 4px}.popx{border:0;background:#EEF2F4;border-radius:8px;font-size:22px;line-height:1;width:36px;height:36px;cursor:pointer;color:var(--ink)}
.popx:hover{background:#DDE5E9}.popbtns{display:flex;gap:8px;align-items:center;flex-shrink:0}
.pdfb{border:1px solid var(--acc);background:var(--acc);color:#fff;border-radius:8px;padding:8px 12px;font:600 12.5px system-ui;cursor:pointer;white-space:nowrap}
.pdfb:hover{background:#15635A}.pdfb:disabled{opacity:.6;cursor:wait}.pdfb:focus-visible{outline:2px solid #E8A838;outline-offset:2px}.popx:focus-visible{outline:2px solid #E8A838}.ph{font-size:14px;margin:14px 0 4px;color:#2B3A44}
.popbox .kpi{min-width:280px}.popbox .kpi b{font-size:15px}body.noscroll{overflow:hidden}
td.yours{border-left:2px solid #E8A838}
.qwrap{background:#fff;border:1px solid var(--line);border-radius:12px;padding:12px 14px}.qrow{display:flex;gap:8px}
#qbox{flex:1;font:14px system-ui;padding:10px 12px;border:1px solid #C9D3D8;border-radius:8px}#qbox:focus-visible{outline:2px solid #E8A838}
.qex{font-size:12px;color:var(--mut);margin:8px 0 4px}.qex a{color:var(--acc);margin-right:12px}.qctl{font-size:12px;color:var(--mut);margin:6px 0}
.qctl input,.qctl select{font:12px system-ui;padding:3px 6px;border:1px solid #C9D3D8;border-radius:6px}.qctl input[type=number]{width:56px}
.qrb{margin-top:8px;font-size:13px}.qerr{color:#9C2F23;font-weight:600}
@media (prefers-reduced-motion:reduce){*{scroll-behavior:auto!important}}
</style>"""
    allp = out["pooled"].get("ALL", {})
    latest = next((w for w in reversed(W) if allp.get(w)), None)
    lv = allp.get(latest, {})
    nst = sum(1 for r in out["rows"] if r["state"] != "neutral")
    nadm = sum(1 for c in out["candidates"] if c["admissible"])
    nbl = sum(1 for c in out["candidates"] if c["blend"] > 0 and c["admissible"])
    wins = " &middot; ".join(f"{w} ({d or 'from 2019'})" for w, d in WINDOWS)
    head = _aq_chrome_header("Fade vs Momentum - ratio regimes", f"Let the data decide, regime by regime - {_fmt_stamp()}")
    nav = _build_research_nav_html("TESTING", "🔀 Fade vs Momentum")
    foot = _aq_chrome_footer(f"Fade vs Momentum &middot; {_fmt_stamp()} &middot; {len(out['rows'])} ratios &middot; asof {out['asof']}")
    no_c = '<tr><td colspan="11">No candidates today.</td></tr>'
    html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Fade vs Momentum</title>{CSS}</head><body>
{head}
{nav}
<div class="wrap"><div class="intro"><h1>Fade or momentum? The data decides, regime by regime</h1>
<p>Every ratio in the Spread Lab universe ({len(out["rows"])} with enough history). When a ratio is <b>stretched</b> (Spread Lab z-score at +1 or beyond = rich, -1 or below = cheap), did it <b>keep going</b> (momentum) or <b>snap back</b> (fade) over the next {H} sessions? Each regime window is judged against its <b>own base</b> - all days in that window - so a window's drift is never mistaken for an edge. Windows: {wins}.</p>
<p><b>How to read it:</b> negative = stretches faded more often than normal; positive = momentum. A per-ratio call needs at least {MIN_N} episodes, {EDGE_PTS:.0f}+ points over base and p &lt; {P_MAX}. With one episode per {H} sessions a short window (the war) cannot reach {MIN_N} for a single ratio - the family pool is the regime read.</p></div>
<div class="kpis"><div class="kpi"><b>{lv.get("regime", "-")}</b><span>all ratios, {latest}: {lv.get("edge", 0):+.1f} pts (n{lv.get("n", 0)})</span></div>
<div class="kpi"><b>{nst}</b><span>ratios stretched today</span></div>
<div class="kpi"><b>{len(out["candidates"])}</b><span>regime-consistent candidates ({nadm} with n &ge; {MIN_N})</span></div>
<div class="kpi"><b>{nbl}</b><span>admissible with a positive Brier size</span></div></div>
<h2>1 &middot; Regime map: momentum edge vs base, by family and window</h2>
<div class="tw"><table><thead><tr><th>Family</th>{"".join(f"<th>{w}</th>" for w in W)}<th>Your start</th></tr></thead><tbody>{regime}</tbody></table></div>
<div class="note">Pooled across every stretch event of every ratio in the family (both sides). Pooled episodes are NOT independent - near-duplicate ratios stretch on the same days - so read the n and the p-values as optimistic: a direction, not a sized edge.</div>
<h2>2 &middot; Today's candidates: stretched, the family has a direction, and the ratio's own record agrees</h2>
<div class="tw"><table><thead><tr><th>Ratio</th><th>Stretch</th><th>Call</th><th>Trade</th><th>Evidence window</th><th>Win vs base</th><th>Median</th><th>p</th><th>Kelly / Brier / Blend</th><th>Own record, recent windows</th><th>Family</th></tr></thead><tbody>{crow or no_c}</tbody></table></div>
<div class="note">Inverse pairs and index twins are collapsed to one line. Faded rows have fewer than {MIN_N} episodes - below the house minimum. Blend = house Kelly + adapted Brier on the evidence window (both must see an edge); small median ratio moves usually size to 0 even with high win rates. HELD markers flag desk ratio pairs held the same or the opposite way.</div>
{QUERY}
{EXPLORER}
<h2>4 &middot; Every stretched ratio: momentum edge by window (today's stretch side)</h2>
<div class="tw"><table><thead><tr><th>Ratio</th><th>Family</th><th>Stretch</th>{"".join(f"<th>{w}</th>" for w in W)}<th>Verdict</th><th>Candidate filter</th></tr></thead><tbody>{srows}</tbody></table></div>
<div class="note">Data: Spread Lab daily closes (Yahoo, from 2018) through {out["asof"]}. Only events whose {H}-session window has fully elapsed are counted. Educational research, not advice.</div>
</div>
{foot}
{JS}
</body></html>"""
    (D / "web" / "ratio_regime.html").write_text(html, encoding="utf-8")
    print(f"Saved: web/ratio_regime.html ({len(html):,} bytes) - {len(out['candidates'])} candidates, {nadm} admissible")


def main():
    u = json.loads((D / "web/data/pair_universe.json").read_text(encoding="utf-8"))
    dates = pd.to_datetime(u["dates"]); px = {k: pd.Series(v, index=dates, dtype="float64") for k, v in u["px"].items()}
    rows = []; ZC = {}; ST = {}
    for a, b, label, group in load_pairs():
        if a not in px or b not in px:
            continue
        r = (px[a] / px[b]).replace([np.inf, -np.inf], np.nan).dropna()
        if len(r) < ZLOOK + 300:
            continue
        zc = zc_series(r); fwd = r.shift(-H) / r - 1
        _zr = zc.reindex(dates).values
        ZC[f"{a}/{b}"] = [None if (v is None or not np.isfinite(v)) else round(float(v), 2) for v in _zr]                 # display only
        ST[f"{a}/{b}"] = "".join("-" if not np.isfinite(v) else ("R" if v >= 1 else ("C" if v <= -1 else ".")) for v in _zr)  # exact state
        zl = zc.dropna()
        if zl.empty:
            continue
        z_now = float(zl.iloc[-1]); side = 1 if z_now >= 1 else (-1 if z_now <= -1 else 0)
        row = {"pair": f"{a}/{b}", "label": label, "group": group, "asof": str(r.index[-1].date()), "zc": round(z_now, 2),
               "state": {1: "rich", -1: "cheap", 0: "neutral"}[side], "windows": {}}
        for s in (1, -1):
            row["windows"]["rich" if s > 0 else "cheap"] = {name: window_stats(r, zc, fwd, s, st) for name, st in WINDOWS}
        verdict = {"call": "NEUTRAL (|zc| < 1)"} if side == 0 else None
        if side != 0:
            ws = row["windows"]["rich" if side > 0 else "cheap"]
            reg = next(((nm, ws[nm]) for nm, _ in reversed(WINDOWS) if ws.get(nm) and ws[nm].get("n", 0) >= MIN_N), None)
            if reg is None:
                verdict = {"call": "NO EDGE (too few episodes in every window)"}
            else:
                nm, w = reg; edge_m = w["mom_win"] - w["mom_base"]
                call = "NO EDGE"
                if edge_m >= EDGE_PTS and w["p"] < P_MAX and w["med_signed"] > 0:
                    call = "MOMENTUM"
                elif -edge_m >= EDGE_PTS and w["p"] < P_MAX and w["med_signed"] < 0:
                    call = "FADE"
                signs = {k: (round(float(v["mom_win"] - v["mom_base"]), 1) if v and v.get("n", 0) >= MIN_N else None) for k, v in ws.items()}
                flips = sorted({("M" if x > 0 else "F") for x in signs.values() if x is not None and abs(x) >= EDGE_PTS})
                verdict = {"call": call, "regime_window": nm, "edge_pts": round(edge_m if call != "FADE" else -edge_m, 1), "p": w["p"], "n": w["n"],
                           "edge_by_window": signs, "consistent": len(flips) <= 1}
                if call in ("MOMENTUM", "FADE"):
                    win = w["mom_win"] if call == "MOMENTUM" else w["fade_win"]; base = w["mom_base"] if call == "MOMENTUM" else w["fade_base"]
                    med = abs(w["med_signed"]); k, br, bl = size(win, base, w["n"], med)
                    long_leg = (a if (side > 0) == (call == "MOMENTUM") else b); short_leg = b if long_leg == a else a
                    verdict.update(trade=f"long {long_leg} / short {short_leg}", win=win, base=base, med=med, kelly=k, brier=br, blend=bl)
        row["verdict"] = verdict
        rows.append(row)
    # POOLED by family x window: across every stretch event of every ratio in the family (both sides), did stretches keep going or snap
    # back, vs the families' own base? Answers 'is this a fade market or a momentum market' with enough episodes to mean something.
    pooled = {}
    for fam in sorted({x["group"] for x in rows} | {"ALL"}):
        fr = [x for x in rows if fam == "ALL" or x["group"] == fam]
        pooled[fam] = {}
        for name, _ in WINDOWS:
            n = k = 0; base_sum = 0.0
            for x in fr:
                for sd in ("rich", "cheap"):
                    w = x["windows"][sd].get(name)
                    if w and w.get("n"):
                        n += w["n"]; k += round(w["mom_win"] / 100 * w["n"]); base_sum += w["mom_base"] / 100 * w["n"]
            if n:
                pb = base_sum / n; p = binomtest(k, n, pb).pvalue
                pooled[fam][name] = {"n": n, "mom_win": round(k / n * 100, 1), "mom_base": round(pb * 100, 1), "edge": round(k / n * 100 - pb * 100, 1),
                                     "p": round(p, 4), "regime": ("MOMENTUM" if k / n > pb and p < P_MAX and k / n * 100 - pb * 100 >= 3 else
                                                                   "FADE" if k / n < pb and p < P_MAX and pb * 100 - k / n * 100 >= 3 else "mixed")}
    out = {"generated": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), "asof": u.get("asof"), "horizon": H, "windows": WINDOWS, "pooled": pooled,
           "rule": {"min_n": MIN_N, "edge_pts": EDGE_PTS, "p_max": P_MAX}, "rows": rows}
    out["candidates"], out["filtered"] = candidates(out)
    out["held"] = held_pairs()
    (D / "web/data/ratio_regime.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    render(out, ZC, u["dates"], ST)
    st = [x for x in rows if x["state"] != "neutral"]
    calls = [x for x in st if x["verdict"]["call"] in ("MOMENTUM", "FADE")]
    print("POOLED (all stretch events, both sides) - momentum win vs base, by family and window:")
    for fam, ws in pooled.items():
        print(f"  {fam[:18]:18} " + " | ".join(f"{nm} {v['regime'][:4]} {v['edge']:+.1f} n{v['n']}" for nm, v in ws.items()))
    print(f"ratio_regime: {len(rows)} ratios | {len(st)} stretched today | {len(calls)} with a data-dictated call (asof {u.get('asof')})")
    for x in sorted(st, key=lambda x: -abs(x["zc"])):
        v = x["verdict"]
        print(f"  {x['pair']:12} {x['state']:5} zc {x['zc']:+.2f} -> {v['call']:9} " + (
            f"[{v['regime_window']} n{v['n']} edge {v['edge_pts']:+.1f} p {v['p']}] by window {v['edge_by_window']}" +
            (f" | {v['trade']} win {v['win']} vs {v['base']} med {v['med']:+.2f}% K {v['kelly']} B {v['brier']} BLEND {v['blend']}%" if v.get("trade") else "")
            if v.get("regime_window") else ""))


if __name__ == "__main__":
    main()
