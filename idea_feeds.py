"""idea_feeds.py - ONE registry of every idea feed and how to read it into a standard idea (Brad 2026-10-10).

Each feed's own JSON shape is mapped onto:
    {protocol, feed, sym, dir ("long"/"short"), horizon (sessions), win, base, n, med, px, signal, extra}
where win / med are FAVOURABLE to the idea's direction (a short's win = chance price FELL), so every feed means the same thing.
Used by idea_ledger.py (the nightly ledger) and integrity_check.py (feed contract checks), so the checks test exactly what
the ledger reads. A new feed = one FEEDS entry. A feed changing its field names fails the contract check the same night.

Conventions found on 2026-10-10 (documented because two of them trip the Testing Hub):
  - cand_*.json (scanners) and storm_book.json carry PRICE-direction stats (w21 = chance price rose): a short's favourable win is
    100 - w21 and its median is -m21 (zone_engine.raw_to_fav).  testing_hub.py's Range-Close bucket does NOT mirror shorts.
  - gap_regime.json standouts: "dir" is the GAP's direction (up/down), NOT the trade's. Every standout is a LONG idea - down-gaps test the
    bounce, up-gaps test continuation, in both lenses (gap_regime.py). (Corrected 2026-10-10: an earlier version here mapped dir to short.)
  - reversal_band.json: ideas = each group's `today` detections; direction = what the name's own stats favour (cont_dn >= 50 -> short,
    win cont_dn; else long, win win_up - the bearish reversal usually failed).
"""
import json, re
from pathlib import Path

DATA = Path(__file__).parent / "web" / "data"


def _load(name, default=None):
    try: return json.loads((DATA / name).read_text(encoding="utf-8"))
    except Exception: return default


def _num(v):
    try:
        v = float(v)
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def _dir(v):
    t = str(v or "").lower()
    return "short" if t.startswith(("short", "sell", "fade", "down", "bear")) else "long"


def _hz(dur, default=21):
    s = str(dur or "").lower()
    m = re.search(r"(\d+)\s*(d\b|day|session)", s)
    if m: return int(m.group(1))
    m = re.search(r"(\d+)\s*week", s)
    if m: return 5 * int(m.group(1))
    if "month" in s: return 21
    if "week" in s: return 5
    return default


def _fav(win, med, d):
    """price-direction (chance up, median %) -> favourable to direction d."""
    win, med = _num(win), _num(med)
    if d == "long": return win, med
    return (None if win is None else 100 - win), (None if med is None else -med)


# ── adapters: raw json -> list of standard ideas ──────────────────────────────────────────────────────────────────
def a_dt(j, protocol, weekly=False):
    out = []
    for r in (j or {}).get("ideas", []):
        h = 5 * int(r.get("h") or 4) if weekly else int(r.get("h") or _hz(r.get("dur")))
        out.append(dict(sym=r.get("t"), dir=_dir(r.get("dir")), horizon=h, win=_num(r.get("favw")), base=_num(r.get("base_favw")),
                        n=_num(r.get("n")), med=_num(r.get("favm")), px=_num(r.get("px")), signal=str(r.get("lead") or ""),
                        extra={"dur": r.get("dur"), "edge": r.get("edge"), "struct": r.get("struct")}))
    return out


def a_wks(j):
    out = []
    for grp in ("commodities", "ratios"):
        for r in (j or {}).get(grp, []):
            out.append(dict(sym=r.get("t"), dir=_dir(r.get("dir")), horizon=5 * int(r.get("h") or 4), win=_num(r.get("favw")),
                            base=_num(r.get("base_favw")), n=_num(r.get("n")), med=_num(r.get("favm")), px=_num(r.get("px")),
                            signal=str(r.get("lead") or ""), extra={"group": grp, "struct": r.get("struct")}))
    return out


def theme_rows(j):
    """names that passed the house test on theme_reversals.json (a pass held to WATCH by earnings or size still passed)."""
    return [dict(r, group=g["key"]) for g in (j or {}).get("groups", []) for r in g.get("rows", []) if r.get("passed")]


def a_theme(j):
    return [dict(sym=r["t"], dir=r["side"], horizon=r["h"], win=r["win"], base=r["base"], n=r["n"], med=r["med"], px=_num(r.get("px")),
                 signal=f"Completed reversal from the {'low' if r['side'] == 'long' else 'high'} ({r['group']})",
                 extra={"group": r["group"], "status": r.get("status"), "why": r.get("why"), "edge": r.get("edge"), "p": r.get("p"), "neff": r.get("neff"),
                        "size": r.get("size"), "regime": r.get("regime")}) for r in theme_rows(j)]


def a_cand(j):
    out = []
    for r in j or []:
        d = _dir(r.get("trade")); w21, m21 = _fav(r.get("w21"), r.get("m21"), d); w5, m5 = _fav(r.get("w5"), r.get("m5"), d)
        out.append(dict(sym=r.get("inst"), dir=d, horizon=21, win=w21, base=None, n=_num(r.get("n")), med=m21, px=_num(r.get("px")),
                        signal=str(r.get("signal") or ""), extra={"w5": w5, "m5": m5, "fresh": r.get("fresh"), "cls": r.get("cls"), "source": r.get("source")}))
    return out


def a_slab(j):
    return [dict(sym=r.get("t"), dir=_dir(r.get("dir")), horizon=int(r.get("h") or 5), win=_num(r.get("win")), base=_num(r.get("base")),
                 n=_num(r.get("n")), med=_num(r.get("med")), px=None, signal=f"{r.get('verdict', '')} {r.get('leg')}d-{r.get('side')} stretch",
                 extra={"oos_win": r.get("oos_win"), "oos_base": r.get("oos_base"), "q": r.get("q")}) for r in (j or {}).get("trades", [])]


def a_gap(j):
    h = int((j or {}).get("fwd_sessions") or 10)
    return [dict(sym=r.get("tk"), dir="long", horizon=h, win=_num(r.get("win")), base=None, n=_num(r.get("n")),
                 med=_num(r.get("med")), px=None, signal=f"{'LIVE ' if r.get('live') else ''}gap {r.get('thr')}% · {r.get('glabel', '')}",
                 extra={"lens": r.get("lens"), "group": r.get("group"), "gap_dir": r.get("dir"), "live": r.get("live")}) for r in (j or {}).get("standouts", [])]


def a_rev(j):
    """Reversal Band ideas = each group's detections on the latest session (group["today"]), with that name's regime stats from
    group["names"]. The names table alone is a STATISTICS table, not signals (the hub used to treat it as ideas - and then dropped them all)."""
    h = int((j or {}).get("fwd") or 30); out = []
    for gk, g in ((j or {}).get("groups") or {}).items():
        stats = {str(r.get("tk") or r.get("name")): r for r in (g.get("names") or [])}
        for t in g.get("today") or []:
            tk = str(t.get("tk") or t.get("name")); r = stats.get(tk, {})
            med, dn, up = _num(r.get("med")), _num(r.get("cont_dn")), _num(r.get("win_up"))
            # EVIDENCE-FAVOURED direction (Brad 2026-10-10): the pattern is bearish, but when this name's own history shows the reversal
            # usually FAILED (cont_dn < 50) the idea is LONG with win = win_up; otherwise SHORT with win = cont_dn. Unscored -> short.
            fade = dn is not None and dn < 50
            d = "long" if fade else "short"
            out.append(dict(sym=tk, dir=d, horizon=h, win=(up if fade else dn), base=None, n=_num(r.get("n")),
                            med=None if med is None else (med if fade else -med), px=None,
                            signal=f"reversal band · {g.get('label', gk)} · {t.get('kind', '')} {t.get('dayret', '')}% · "
                                   + ("bearish reversal usually FAILED here -> long" if fade else "bearish reversal usually continued -> short"),
                            extra={"group": gk, "kind": t.get("kind"), "dayret": t.get("dayret"), "cont_dn": dn, "win_up": up}))
    return out


def a_t15(j):
    return [dict(sym=r.get("sym"), dir=_dir(r.get("dir")), horizon=_hz(r.get("dur")), win=_num(r.get("win")), base=_num(r.get("base")),
                 n=_num(r.get("n")), med=_num(r.get("med")), px=None, signal=str(r.get("lead") or ""),
                 extra={"rank": r.get("rank"), "buckets": r.get("buckets")}) for r in (j or {}).get("picks", [])]


def a_bt(j):
    out = []
    for r in (j or {}).get("board", []):
        i = r.get("idea") or {}; b = r.get("best") or {}
        out.append(dict(sym=r.get("tk"), dir=_dir(i.get("dir")), horizon=int(r.get("h") or _hz(i.get("dur"))), win=_num(i.get("win")),
                        base=_num(i.get("base")), n=_num(i.get("n")), med=_num(i.get("med")), px=_num(r.get("S0")), signal=str(i.get("lead") or ""),
                        extra={"structure": b.get("name"), "pop": b.get("pop"), "ev_pct": b.get("ev_pct"), "exp": r.get("exp")}))
    return out


def a_rr(j):
    h = int((j or {}).get("horizon") or 21); out = []
    for r in (j or {}).get("candidates", []):
        pair = str(r.get("pair") or ""); a = pair.split("/")[0] if "/" in pair else ""
        out.append(dict(sym=pair, dir="long" if r.get("long") == a else "short", horizon=h, win=_num(r.get("win")), base=_num(r.get("base")),
                        n=_num(r.get("n")), med=_num(r.get("med")), px=None, signal=f"{r.get('call')} · {r.get('state')} z {r.get('zc')}",
                        extra={"window": r.get("window"), "admissible": r.get("admissible"), "blend": r.get("blend")}))
    return out


def a_sbook(j):
    out = []
    for r in (j or {}).get("book", []):
        d = _dir(r.get("trade")); w, m = _fav(r.get("w21"), r.get("m21"), d)
        out.append(dict(sym=r.get("ticker") or r.get("inst"), dir=d, horizon=21, win=w, base=None, n=_num(r.get("n")), med=m,
                        px=_num(r.get("px") or r.get("entry")), signal=f"STORM Book #{r.get('rank')}", extra={"wt": r.get("wt"), "stop": r.get("stop")}))
    return out


def a_candidates(j, tier):
    """the Daily Candidates brief's own picks (candidates.py) - logged so the brief earns its own track record."""
    out = []
    for r in (j or {}).get("candidates", []):
        if r.get("tier") != tier: continue
        h = r.get("horizon") or 21; t = (r.get("retest") or {}).get("h", {}); full = (t.get(str(h)) or t.get(h) or {}).get("full") or {}
        out.append(dict(sym=r.get("sym"), dir=r.get("dir"), horizon=int(h), win=_num(full.get("win")), base=_num(full.get("base")),
                        n=_num(full.get("n")), med=_num(full.get("med")), px=_num((r.get("card") or {}).get("px")),
                        signal=f"{tier} · {r.get('tef', '')} · " + "; ".join(r.get("why") or [])[:120],
                        extra={"tier": tier, "blend": r.get("blend"), "families": r.get("families"), "gate": ((j or {}).get("data_gate") or {}).get("status")}))
    return out


# ── the registry. need = source fields every row must carry; asof = where the feed stamps its date; expect = feed usually has ideas
FEEDS = [
    dict(key="dt", protocol="Daily Testing", file="dt_ideas.json", read=lambda j: a_dt(j, "dt"), rows=lambda j: (j or {}).get("ideas", []),
         need=["t", "dir", "favw", "favm", "n"], asof=lambda j: (j or {}).get("asof"), expect=True),
    dict(key="dtc", protocol="Daily Testing", file="dt_ideas_commodities.json", read=lambda j: a_dt(j, "dtc"), rows=lambda j: (j or {}).get("ideas", []),
         need=["t", "dir", "favw", "favm", "n"], asof=lambda j: (j or {}).get("asof"), expect=True),
    dict(key="wk", protocol="Weekly Ideas", file="dt_ideas_weekly.json", read=lambda j: a_dt(j, "wk", weekly=True), rows=lambda j: (j or {}).get("ideas", []),
         need=["t", "dir", "favw", "favm", "n"], asof=lambda j: (j or {}).get("asof"), expect=True),
    dict(key="wks", protocol="Weekly Spreads", file="dt_ideas_weekly_spreads.json", read=a_wks,
         rows=lambda j: ((j or {}).get("commodities") or []) + ((j or {}).get("ratios") or []), need=["t", "dir", "favw", "favm", "n"],
         asof=lambda j: (j or {}).get("asof"), expect=True),
    dict(key="t5", protocol="Top-5 Days (semis & memory)", file="dt_ideas_top5.json", read=lambda j: a_dt(j, "t5"), rows=lambda j: (j or {}).get("ideas", []),
         need=["t", "dir", "favw", "favm", "n"], asof=lambda j: (j or {}).get("asof"), expect=False),
    dict(key="slab", protocol="MA Stretch Lab", file="stretch_lab.json", read=a_slab, rows=lambda j: (j or {}).get("trades", []),
         need=["t", "dir", "win", "base", "med", "n", "h"], asof=lambda j: (j or {}).get("asof"), expect=False),
    dict(key="gap", protocol="Gap-Open Regime", file="gap_regime.json", read=a_gap, rows=lambda j: (j or {}).get("standouts", []),
         need=["tk", "dir", "win", "med", "n"], asof=lambda j: (j or {}).get("asof"), expect=True,
         live=lambda i: bool((i.get("extra") or {}).get("live"))),          # standouts are a NAME LIST; a signal = a standout gapping today
    dict(key="rev", protocol="Reversal Band", file="reversal_band.json", read=a_rev,
         rows=lambda j: [t for g in ((j or {}).get("groups") or {}).values() for t in (g.get("today") or [])], need=["tk", "kind"],
         stats=lambda j: [r for g in ((j or {}).get("groups") or {}).values() for r in (g.get("names") or [])],
         stats_need=["tk", "n", "cont_dn", "med"],                 # the per-name table the detections are scored from (the 'win_abs' bug lived here)
         asof=lambda j: (j or {}).get("asof"), expect=False),       # detections are occasional
    dict(key="t15", protocol="Testing 15", file="testing15.json", read=a_t15, rows=lambda j: (j or {}).get("picks", []),
         need=["sym", "dir", "win", "med", "n"], asof=lambda j: (j or {}).get("asof") or (j or {}).get("generated"), expect=True),
    dict(key="bt", protocol="Best Trades (trade-type engine)", file="best_trades.json", read=a_bt, rows=lambda j: (j or {}).get("board", []),
         need=["tk", "idea", "h"], asof=lambda j: str((j or {}).get("generated") or "")[:10] or None, expect=True),
    dict(key="rr", protocol="Fade vs Momentum", file="ratio_regime.json", read=a_rr, rows=lambda j: (j or {}).get("candidates", []),
         need=["pair", "long", "short", "win", "base", "n"], asof=lambda j: (j or {}).get("asof"), expect=False),
    dict(key="sbook", protocol="STORM Book", file="storm_book.json", read=a_sbook, rows=lambda j: (j or {}).get("book", []),
         need=["inst", "trade", "w21", "m21", "n"], asof=lambda j: (j or {}).get("asof"), expect=True),
]
for _tier in ("trade", "watch"):                     # the brief itself (candidates/latest.json, outside web/ - desk research)
    FEEDS.append(dict(key=f"dc_{_tier}", protocol=f"Daily Candidates · {_tier}", file="../../candidates/latest.json",
                      read=(lambda t: lambda j: a_candidates(j, t))(_tier),
                      rows=(lambda t: lambda j: [r for r in (j or {}).get("candidates", []) if r.get("tier") == t])(_tier),
                      need=["sym", "dir", "tier", "horizon", "retest"], asof=lambda j: (j or {}).get("asof"), expect=False))
for _k, _p, _expect in (("portal", "Trigger Portal", True), ("movers", "Large Movers", True), ("hilo", "High/Low Breaks", False),
                        ("touch", "65d Touch & Go", False), ("outrev", "Outside Reversals", True), ("rangeclose", "Range-Close / Completed Reversals", True)):
    # cand_soybean left 2026-10-11: soybean_storm.py archived (no longer rebuilt)
    FEEDS.append(dict(key=f"cand_{_k}", protocol=_p, file=f"cand_{_k}.json", read=a_cand, rows=lambda j: j or [],
                      need=["inst", "trade", "w21", "m21", "n"], asof=lambda j: None, expect=_expect))


# LEDGER ONLY (Brad 2026-11-08: 'yes add them to the idea ledger only'): logged and scored, but read_all() leaves them out unless the caller asks,
# so they never reach the candidates funnel behind the Flash Report.
def _dropped(j):
    """the shadow copies of Daily Testing (dt_shadow_*.py): leave out what the live page still runs (long after a 21d / 200d stretched low), so only what was dropped is scored"""
    return [r for r in (j or {}).get("ideas", []) if not (str(r.get("dir")).lower() == "long" and any(x in str(r.get("lead")) for x in ("21d stretched low", "200d stretched low")))]


def a_dropped(j): return a_dt({"ideas": _dropped(j)}, "dt_shadow")


def a_board(j):
    return [dict(sym=r.get("t"), dir=_dir(r.get("dir")), horizon=int(r.get("h")), win=_num(r.get("win")), base=_num(r.get("base")), n=_num(r.get("n")), med=_num(r.get("med")),
                 px=_num(r.get("px")), signal=str(r.get("signal") or ""), extra={}) for r in (j or {}).get("ideas", [])]


def a_unusual(j):
    """Unusual Moves screen (Brad 2026-11-13): every 10%-tail daily move, logged in the move's OWN direction (continuation), horizon 5 - a screen has
    no thesis, so its forward record reads continuation vs fade straight off the hit rate. win / base / med from the instrument's own record after
    its past tails on the same side, made favourable to that direction."""
    out = []
    for r in (j or {}).get("rows", []):
        up = r.get("side") == "up"; o = ((r.get("own") or {}).get("5") or (r.get("own") or {}).get(5)) or {}
        fav = lambda v: None if v is None else (v if up else 100 - v)
        out.append(dict(sym=r.get("t"), dir="long" if up else "short", horizon=5, win=fav(_num(o.get("up"))), base=fav(_num(o.get("bup"))), n=_num(o.get("n")),
                        med=None if o.get("med") is None else (_num(o.get("med")) if up else -_num(o.get("med"))), px=_num(r.get("px")),
                        signal=f"Unusual {r.get('side')} {(r.get('lens_label') or 'daily move').lower()} ({r.get('tier')} tail, rank {r.get('pct')}, {r.get('cluster')})",
                        extra={"lens": r.get("lens", "day"), "tier": r.get("tier"), "pct": r.get("pct"), "volx": r.get("volx"), "move": r.get("move"), "unit": r.get("unit"), "cluster": r.get("cluster"), "earnings": r.get("earnings")}))
    return out


def a_weekly_unusual(j):
    """weekly_strategy.py (Brad 2026-11-15, ledger only): weekly unusual-move triggers that pass the house test; win / base / med already favourable"""
    return [dict(sym=r.get("t"), dir=_dir(r.get("dir")), horizon=int(r.get("h")), win=_num(r.get("win")), base=_num(r.get("base")), n=_num(r.get("n")), med=_num(r.get("med")),
                 px=_num(r.get("px")), signal=str(r.get("signal") or ""), extra={k: r.get(k) for k in ("weeks", "lens", "side", "tier", "cluster", "tef", "fade", "edge", "p")})
            for r in (j or {}).get("ideas", [])]


def a_commodity_accel(j):
    """commodity_accel_feed.py (Brad 2026-11-29, ledger only): commodity-ETF acceleration both ways - long breakouts 21 sessions, breakdowns as
    'X vs DBC' short 63 sessions; a FORWARD test (research_ride/prereg_commodity_accel_forward_2026-11-29.json); evidence = in-sample cells"""
    return [dict(sym=r.get("t"), dir=_dir(r.get("dir")), horizon=int(r.get("h") or 21), win=_num(r.get("win")), base=_num(r.get("base")), n=_num(r.get("n")),
                 med=_num(r.get("med")), px=_num(r.get("px")), signal=str(r.get("signal") or ""), extra={k: r.get(k) for k in ("etf", "date", "r63", "acc")})
            for r in (j or {}).get("ideas", [])]


def a_accel_fade(j):
    """accel_fade_feed.py (Brad 2026-11-29, ledger only): fade accelerating breakouts, 'X vs RSP' short for 63 sessions - a FORWARD test
    (research_ride/prereg_accel_fade_forward_2026-11-29.json); win / base / n / med are the in-sample reversed cell, already favourable"""
    return [dict(sym=r.get("t"), dir=_dir(r.get("dir")), horizon=int(r.get("h") or 63), win=_num(r.get("win")), base=_num(r.get("base")), n=_num(r.get("n")),
                 med=_num(r.get("med")), px=_num(r.get("px")), signal=str(r.get("signal") or ""), extra={k: r.get(k) for k in ("name", "date", "r63", "acc")})
            for r in (j or {}).get("ideas", [])]


def a_rs_turn(j):
    """rs_turn_feed.py (Brad 2026-11-28, ledger only): Compass stretch-then-turn fade, 'FUND vs PROXY' short for 63 sessions - a FORWARD test
    (research_rs/prereg_rs_turn_forward_2026-11-28.json); win / base / n / med are the in-sample cell that suggested it, already favourable"""
    return [dict(sym=r.get("t"), dir=_dir(r.get("dir")), horizon=int(r.get("h") or 63), win=_num(r.get("win")), base=_num(r.get("base")), n=_num(r.get("n")),
                 med=_num(r.get("med")), px=_num(r.get("px")), signal=str(r.get("signal") or ""), extra={k: r.get(k) for k in ("fund", "proxy", "date", "rsi21", "peak_pct_10d")})
            for r in (j or {}).get("ideas", [])]


def a_payoff_route(j):
    """payoff_route.py (Brad 2026-11-29, ledger only): ideas that FAILED the odds test but pass a size-of-move test (median or win size vs
    era-matched random dates); win / base / med are time-weighted and already favourable"""
    return [dict(sym=r.get("t"), dir=_dir(r.get("dir")), horizon=int(r.get("h") or 10), win=_num(r.get("win")), base=_num(r.get("base")), n=_num(r.get("n")),
                 med=_num(r.get("med")), px=_num(r.get("px")), signal=f"{r.get('signal') or ''} - second route: {' + '.join(r.get('routes') or [])}",
                 extra={"routes": r.get("routes"), "read": r.get("read"), "test": r.get("test")})
            for r in (j or {}).get("ideas", [])]


_DT_NEED = ["t", "dir", "favw", "favm", "n"]
_ASOF = lambda j: (j or {}).get("asof")
LEDGER_ONLY = [dict(key="unusual", protocol="Unusual Moves (screen)", file="unusual_moves.json", read=a_unusual, rows=lambda j: (j or {}).get("rows", []),
                    need=["t", "side", "tier", "pct", "px"], asof=lambda j: (j or {}).get("asof"), expect=False),
               dict(key="weekly_unusual", protocol="Weekly Unusual Moves (strategy)", file="weekly_unusual.json", read=a_weekly_unusual, rows=lambda j: (j or {}).get("ideas", []),
                    need=["t", "dir", "h", "win", "base", "n", "med", "px"], asof=_ASOF, expect=False),
               dict(key="commodity_accel", protocol="Commodity acceleration, both ways (forward test)", file="commodity_accel.json", read=a_commodity_accel, rows=lambda j: (j or {}).get("ideas", []),
                    need=["t", "dir", "h", "win", "base", "n", "med"], asof=_ASOF, expect=False),
               dict(key="accel_fade", protocol="Fade accelerating breakouts (forward test)", file="accel_fade.json", read=a_accel_fade, rows=lambda j: (j or {}).get("ideas", []),
                    need=["t", "dir", "h", "win", "base", "n", "med"], asof=_ASOF, expect=False),
               dict(key="rs_turn", protocol="Compass stretch roll-over (forward test)", file="rs_turn.json", read=a_rs_turn, rows=lambda j: (j or {}).get("ideas", []),
                    need=["t", "dir", "h", "win", "base", "n", "med"], asof=_ASOF, expect=False),
               dict(key="theme_rev", protocol="Theme Reversals (energy regime + SMH)", file="theme_reversals.json", read=a_theme, rows=theme_rows,
                    need=["t", "side", "h", "win", "base", "n", "med", "px"], asof=lambda j: (j or {}).get("asof"), expect=False),
               # Brad 2026-11-09: the board's passes and everything Daily Testing dropped keep a forward record; none of it reaches Flash's trade lists or the funnel
               dict(key="board", protocol="Signal Board (MA stretch + ratio moves)", file="signal_board.json", read=a_board, rows=lambda j: (j or {}).get("ideas", []),
                    need=["t", "dir", "h", "win", "base", "n", "med"], asof=_ASOF, expect=False),
               dict(key="dts_stretch", protocol="Daily Testing, dropped: moves + stretch", file="dt_shadow_stretch.json", read=a_dropped, rows=_dropped, need=_DT_NEED, asof=_ASOF, expect=False),
               dict(key="dts_stretch_c", protocol="Daily Testing, dropped: moves + stretch", file="dt_shadow_stretch_commodities.json", read=a_dropped, rows=_dropped, need=_DT_NEED, asof=_ASOF, expect=False),
               dict(key="dts_setups", protocol="Daily Testing, dropped: candle setups", file="dt_shadow_setups.json", read=a_dropped, rows=_dropped, need=_DT_NEED, asof=_ASOF, expect=False),
               dict(key="dts_setups_c", protocol="Daily Testing, dropped: candle setups", file="dt_shadow_setups_commodities.json", read=a_dropped, rows=_dropped, need=_DT_NEED, asof=_ASOF, expect=False)]
# Brad 2026-11-29 ('build option 2 with 1, ledger only first'): the size-of-move SECOND ROUTE - failed the odds test, passed median / win size vs random dates
_PR_NEED = ["t", "dir", "h", "win", "base", "n", "med", "routes"]
LEDGER_ONLY += [dict(key=f"pr_{k}", protocol=f"Second route (size of move): {lab}", file=f"payoff_route_{k}.json", read=a_payoff_route,
                     rows=lambda j: (j or {}).get("ideas", []), need=_PR_NEED, asof=_ASOF, expect=False)
                for k, lab in (("dt", "Daily Testing"), ("dt_c", "Daily Testing - commodities"), ("wk", "Weekly Ideas"), ("rc", "Range-Close"), ("wks_c", "Weekly Spreads - commodities"), ("wks_r", "Weekly Spreads - ratios"))]


def mtime_date(name):
    """fallback date for a feed with no stamp of its own (cand_*): the file's save date, rolled back off a weekend to the session whose
    close produced it (2026-10-10: a Saturday rebuild of Friday's close was being logged as a new 'Oct 10' feed date)."""
    from datetime import datetime, timedelta
    p = DATA / name
    if not p.exists(): return None
    t = datetime.fromtimestamp(p.stat().st_mtime); d = t.date()
    # before the 09:30 open a rebuild can only hold the PREVIOUS session (2026-10-26: the 07:22 morning refresh of Friday's close was
    # dated Monday, so the funnel pooled that one file as 'today's' feed date and the watch list emptied); intraday runs keep today
    if t.hour * 60 + t.minute < 9 * 60 + 30: d -= timedelta(days=1)
    while d.weekday() >= 5: d -= timedelta(days=1)
    return d.isoformat()


def _iso(v):
    """a feed's date stamp -> YYYY-MM-DD ('2026-10-09 18:55', 'October 9, 2026', {'dt': ...}); None if unreadable."""
    if isinstance(v, dict): v = v.get("dt") or v.get("date")
    s = str(v or "").strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", s): return s[:10]
    if not s: return None
    try:
        from datetime import datetime
        return datetime.strptime(re.sub(r"\s+", " ", s.split("·")[0].split(" at ")[0]).strip(), "%B %d, %Y").strftime("%Y-%m-%d")
    except Exception:
        return None


_PAIR_NAMES = None
def _pair_names():
    """pairs.csv display name -> 'A/B' (Outside Reversals names its ratio ideas 'Copper miners vs Gold')."""
    global _PAIR_NAMES
    if _PAIR_NAMES is None:
        import csv
        _PAIR_NAMES = {}
        try:
            with open(Path(__file__).parent / "pairs.csv", encoding="utf-8") as fh:
                for row in csv.reader(fh):
                    if len(row) >= 3 and row[0] and row[1] and not row[0].lstrip().startswith("#"): _PAIR_NAMES[row[2].strip().lower()] = f"{row[0].strip()}/{row[1].strip()}"
        except Exception:
            pass
    return _PAIR_NAMES


def price_sym(sym):
    """the Yahoo symbol to price an idea with. 'ZS (Soybeans)' -> 'ZS=F'; 'SLV vs SIL' -> 'SLV/SIL'; a pairs.csv display name
    ('Copper miners vs Gold') -> its tickers; ratios stay 'A/B'. Synthetic baskets (AIWIN, AIRISK) are not on Yahoo and stay unpriced."""
    s = str(sym or "").strip()
    named = _pair_names().get(s.split(" (")[0].strip().lower())
    if named: return named
    if " (" in s:
        root = s.split(" (")[0].strip()
        return root + "=F" if re.fullmatch(r"[A-Z]{1,3}", root) else root
    m = re.fullmatch(r"([A-Z^][A-Z0-9.=^-]*)\s+vs\.?\s+([A-Z^][A-Z0-9.=^-]*)", s)
    if m: return f"{m.group(1)}/{m.group(2)}"
    return s


def hub_ideas(key):
    """a feed's ideas in the Testing Hub / Testing 15 bucket shape - so the hub, Testing 15, the ledger and the checks share ONE reader."""
    f = next(x for x in FEEDS if x["key"] == key)
    out = []
    for i in f["read"](_load(f["file"])):
        if not i.get("sym"): continue
        out.append({"sym": i["sym"], "dir": i["dir"], "win": i.get("win"), "base": i.get("base"), "med": i.get("med"), "n": i.get("n"),
                    "lead": i.get("signal", ""), "dur": f"{i.get('horizon')} sessions", "live": bool((i.get("extra") or {}).get("live"))})
    return out


def read_all(live_only=True, ledger=False):
    """[(feed, asof, [standard ideas])] for every registered feed; a feed that fails to read yields an empty list (the checks report it).
    live_only: apply a feed's `live` filter (gap standouts -> only those gapping today) - the ledger logs signals, not name lists."""
    out = []
    for f in FEEDS + (LEDGER_ONLY if ledger else []):
        j = _load(f["file"])
        try:
            ideas = [dict(i, protocol=f["protocol"], feed=f["key"]) for i in f["read"](j) if i.get("sym")
                     and (not live_only or "live" not in f or f["live"](i))]
        except Exception:
            ideas = []
        a = None
        try: a = _iso(f["asof"](j))
        except Exception: pass
        out.append((f, a or mtime_date(f["file"]), ideas))
    return out
