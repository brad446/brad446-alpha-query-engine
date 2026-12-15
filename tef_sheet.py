"""tef_sheet.py - ONE daily TEF trade sheet with the 20/30/30/20 ladder (Brad 2026-12-15: "I think we have been creating too many outputs.
Can we go back to the original, which we produced trades via the 20/30/30/20 rules?" ... "Go with one sheet").

    python tef_sheet.py          morning sheet on the prior close -> tef/sheet.json, tef/<date>.{json,csv,md,html}, tef/email.json
    python tef_sheet.py --close  CLOSE sheet (Brad 2026-12-15: 'sends the update at 3:31 est each day' to trade at the close): Flash ideas
                                 re-priced on the latest 1-minute price, Unusual Moves read from the --live run (backtest/strategy_dash_live),
                                 every ladder rebuilt off that price -> tef/<date>_close.*, tef/sheet.json, tef/email.json. Run by tef_close.ps1.

This is the June-October way of working (the TEF model book): every trade on one list, each with its size and the full house exit ladder.
No new study and no new signal. It reads the two daily idea sources that already exist and already carry the ladder:
  - Flash primary ideas, TRADE tier only (candidates/primary_ideas.json), sized on live account value by morning_desk.build_trade
  - Unusual Moves Strategy, TEF gate PASS only (backtest/strategy_dash/{trades,ladder,summary}.json, from unusual_strategy.py)
Rules applied here, and only here:
  - a trade goes on the sheet only with the whole ladder: four takes (sell 20%, 30%, 30%, 20%), L1 (sells 20%), L2 (sells the rest) and an exit date
    (stocks: +4/8/12/16%, -3% / -6% from the reference price; spreads and futures: the same shape on their own geometry, as ladder.py and
    unusual_strategy.py already set it). If no rung has fired by the exit date, close the balance.
  - same name, same side from both sources = one trade, both sources named (the Flash size is used: it is sized on live account value).
  - same name, opposite sides = neither trades (house rule for a conflicting read).
  - TEF single-trade loss cap 2% of NAV (TEF term sheet, June 2026): a trade whose loss at both stops is above it stays on the sheet, flagged.
Not on the sheet: the Weekly model (ledger-only), intraday reads, watch-tier ideas, screens and research pages. Nothing is transmitted.
"""
import csv
import html
import io
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import morning_desk as MD  # noqa: E402  build_trade + strategy_cards: the ladder already used on the Morning Desk

TEF_LOSS_CAP = 0.02     # TEF term sheet (June 2026): max single-trade loss 2% of NAV
FLASH, UNUSUAL = "Flash primary ideas", "Unusual Moves Strategy"
CSV_COLS = ["Symbol", "Side", "Action", "Source", "Signal", "Win %", "Base %", "Episodes", "p", "Size % NAV", "Ref price", "Ladder basis",
            "Take 1 (sell 20%)", "Qty 1", "Take 2 (sell 30%)", "Qty 2", "Take 3 (sell 30%)", "Qty 3", "Take 4 (sell 20%)", "Qty 4",
            "L1 stop (sell 20%)", "L1 qty", "L2 stop (sell rest)", "L2 qty", "Exit date", "Loss at both stops $", "Loss % NAV", "Over 2% cap", "Note"]
LADDER_KEYS = ("t1", "t2", "t3", "t4", "l1", "l2")


def _load(p, default=None):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception: return default


def _has_ladder(t):
    return all(t.get(k) is not None for k in LADDER_KEYS) and bool(t.get("exit_date"))


def build(root=HERE, today=None, close=False, prices=None):
    """Return the sheet as a dict. Reads only files under root. close=True: the 3:31 sheet; prices = {sym: {"last", "at"}} (morning_desk.intraday)."""
    root = Path(root)
    today = today or date.today().isoformat()
    MD.ROOT = root                                                   # build_trade / strategy_cards read their inputs from MD.ROOT
    nav = float((_load(root / "live/account.json", {}) or {}).get("nlv") or 0)
    P = _load(root / "candidates/primary_ideas.json", {}) or {}
    cands, off = [], []

    prices = prices or {}
    if nav > 0:
        for r in [x for x in P.get("ideas", []) if x.get("tier") == "trade"]:
            if close:                                                # the close sheet: size and ladder off the latest price, not the prior close
                q = prices.get(r["sym"])
                if not q:
                    off.append({"sym": r["sym"], "why": "No intraday price in the last 20 minutes, so it cannot be priced for the close."})
                    continue
                r = {**r, "px": q["last"], "asof": f"{today} {q.get('at', '')}".strip()}
            row, _, _ = MD.build_trade(r, nav)
            row["source"] = FLASH
            cands.append(row)
    strat, S = MD.strategy_cards("strategy_dash_live" if close else "strategy_dash", UNUSUAL, "hold_sessions")
    if close and not str(S.get("asof") or "").startswith(today):     # an old intraday run is not today's close read
        strat = []
    if close:                                                        # futures are priced from IBKR only (Brad 2026-12-15): unusual_moves --live
        fs = (_load(root / "backtest/live/unusual_moves.json", {}) or {}).get("fut_src") or {}   # records which futures IBKR priced today
        keep = []
        for t in strat:
            miss = [l for l in t["sym"].split("/") if l.endswith("=F") and fs.get(l) != "IBKR"]
            if miss:
                off.append({"sym": t["sym"], "why": "No IBKR price today for " + ", ".join(miss) + " (TWS down or no bar). Futures are priced from IBKR only, so it cannot be priced for the close."})
            else:
                keep.append(t)
        strat = keep
    cands += strat

    by_sym = {}
    for t in cands:
        by_sym.setdefault(t["sym"], []).append(t)
    trades = []
    for sym, rows in by_sym.items():
        sides = {r["side"] for r in rows}
        if len(sides) > 1:
            off.append({"sym": sym, "why": "The sources read it both ways (" + "; ".join(f"{r['source']}: {r['side']}" for r in rows) + "). A conflicting read trades neither."})
            continue
        laddered = [r for r in rows if _has_ladder(r)]
        if not laddered:
            off.append({"sym": sym, "why": "No full 20/30/30/20 ladder: " + (rows[0].get("note") or "levels missing.")})
            continue
        t = dict(next((r for r in laddered if r["source"] == FLASH), laddered[0]))
        if len(rows) > 1:
            t["source"] = " + ".join(sorted({r["source"] for r in rows}))
        loss = t.get("loss_usd")
        t["loss_pct_nav"] = round(loss / nav * 100, 2) if (loss is not None and nav) else None
        t["over_cap"] = bool(loss is not None and nav and loss > TEF_LOSS_CAP * nav)
        trades.append(t)
    trades.sort(key=lambda t: (t["over_cap"], -(t.get("edge") or 0)))

    risk = sum(t.get("loss_usd") or 0 for t in trades)
    status = {"date": today, "mode": "close" if close else "morning", "built_at": datetime.now().strftime("%Y-%m-%d %H:%M"), "trades_n": len(trades), "off_n": len(off),
              "nav_ok": nav > 0, "flash_asof": P.get("asof"), "unusual_asof": S.get("asof"),
              "risk_usd": round(risk), "risk_pct_nav": round(risk / nav * 100, 2) if nav else None,
              "over_cap_n": sum(t["over_cap"] for t in trades)}
    prev_bd = _prev_bday(today)
    need = ((FLASH, P.get("asof"), prev_bd), (UNUSUAL, S.get("asof"), today if close else prev_bd))
    stale = [f"{name} dated {d or 'missing'}" for name, d, want in need if str(d or "")[:10] < want]
    status["stale"] = stale
    warn = []
    if nav <= 0: warn.append("The account value is missing, so Flash ideas are not sized and are left off.")
    if stale: warn.append("Stale input: " + "; ".join(stale) + f" (expected {prev_bd} or later). The morning build may not have finished.")
    if warn: status["warning"] = " ".join(warn)
    return {"status": status, "trades": trades, "off_sheet": off,
            "rules": "Takes sell 20%, 30%, 30% and 20%. L1 sells 20%. L2 sells the rest. If no rung has fired by the exit date, close the balance."}


def _prev_bday(today):
    d = date.fromisoformat(today) - timedelta(days=1)
    while d.weekday() >= 5: d -= timedelta(days=1)
    return d.isoformat()


def _html(sheet):
    """The email body (Brad 2026-12-15: 'Email it to me'). One table row per trade, the ladder in one line each."""
    s, e = sheet["status"], lambda v: html.escape("" if v is None else str(v))
    head = ["Trade", "Source", "Size", "Takes (sell 20/30/30/20%)", "L1 (20%) / L2 (rest)", "Exit", "Loss at both stops"]
    th = "".join(f"<th style='border:1px solid #999;padding:4px;background:#eee'>{h}</th>" for h in head)
    rows = []
    for t in sheet["trades"]:
        red = " style='background:#fde2e2'" if t["over_cap"] else ""
        cells = [f"<b>{e(t['sym'])} {e(t['side'])}</b><br>{e(t.get('action'))}", e(t["source"]), f"{e(t.get('size_pct'))}% NAV",
                 f"{e(t['t1'])} / {e(t['t2'])} / {e(t['t3'])} / {e(t['t4'])}", f"{e(t['l1'])} / {e(t['l2'])}", e(t["exit_date"]),
                 (f"${t['loss_usd']:,} ({e(t.get('loss_pct_nav'))}%)" if t.get("loss_usd") is not None else "") + (" OVER 2% CAP" if t["over_cap"] else "")]
        rows.append(f"<tr{red}>" + "".join(f"<td style='border:1px solid #999;padding:4px;vertical-align:top'>{c}</td>" for c in cells) + "</tr>")
    out = [f"<h2>TEF {'CLOSE ' if s.get('mode') == 'close' else ''}trade sheet {e(s['date'])}</h2>"]
    if s.get("warning"): out.append(f"<p style='color:#b00'><b>{e(s['warning'])}</b></p>")
    out.append(f"<p>{s['trades_n']} trades. Loss if every trade hits both stops: ${s['risk_usd']:,}" + (f" ({s['risk_pct_nav']}% of NAV)" if s["risk_pct_nav"] is not None else "") + f".<br>{e(sheet['rules'])}</p>")
    out.append(f"<table style='border-collapse:collapse;font-family:Arial;font-size:13px'><tr>{th}</tr>{''.join(rows)}</table>" if rows else "<p>No trades today.</p>")
    if sheet["off_sheet"]:
        out.append("<p><b>Not on the sheet</b></p><ul>" + "".join(f"<li>{e(o['sym'])}: {e(o['why'])}</li>" for o in sheet["off_sheet"]) + "</ul>")
    if s.get("mode") == "close": out.append("<p>Priced on intraday prices for entry at the close: futures from IBKR, stocks and ETFs from IBKR or Yahoo (delayed). Re-check the price before the order.</p>")
    out.append("<p style='color:#666'>Research levels, not orders. Nothing is transmitted. Full columns in the attached CSV.</p>")
    return "".join(out)


def _csv_row(t):
    g = t.get
    return [g("sym"), g("side"), g("action"), g("source"), g("signal"), g("win"), g("base"), g("n"), g("p"), g("size_pct"), g("ref_px"), g("basis"),
            g("t1"), g("q1"), g("t2"), g("q2"), g("t3"), g("q3"), g("t4"), g("q4"), g("l1"), g("l1_qty"), g("l2"), g("l2_qty"),
            g("exit_date"), g("loss_usd"), g("loss_pct_nav"), "YES" if g("over_cap") else "", g("note")]


def _md(sheet):
    s = sheet["status"]
    out = [f"# TEF trade sheet {s['date']}", "",
           f"{s['trades_n']} trades. Loss if every trade hits both stops: ${s['risk_usd']:,}" + (f" ({s['risk_pct_nav']}% of NAV)." if s["risk_pct_nav"] is not None else "."),
           sheet["rules"], ""]
    if s.get("warning"): out += [f"**{s['warning']}**", ""]
    for t in sheet["trades"]:
        cap = " **OVER THE 2% CAP**" if t["over_cap"] else ""
        out += [f"## {t['sym']} {t['side']}{cap}", f"{t.get('action') or ''} | {t['source']} | {t.get('size_pct')}% NAV | exit {t['exit_date']}",
                f"Takes: {t['t1']} / {t['t2']} / {t['t3']} / {t['t4']} (sell 20/30/30/20%)  Stops: L1 {t['l1']} (20%), L2 {t['l2']} (rest)",
                f"Odds {t.get('win')}% vs {t.get('base')}% normal" + (f", n {t['n']}" if t.get("n") is not None else "") + (f", p {t['p']}" if t.get("p") is not None else "")
                + (f". Loss at both stops ${t['loss_usd']:,}" if t.get("loss_usd") is not None else "") + ".", ""]
    if sheet["off_sheet"]:
        out += ["## Not on the sheet"] + [f"- {o['sym']}: {o['why']}" for o in sheet["off_sheet"]]
    return "\n".join(out) + "\n"


def write(root, sheet):
    out = Path(root) / "tef"
    out.mkdir(exist_ok=True)
    d = sheet["status"]["date"] + ("_close" if sheet["status"].get("mode") == "close" else "")
    txt = json.dumps(sheet, indent=1, default=str)
    (out / "sheet.json").write_text(txt, encoding="utf-8")
    (out / f"{d}.json").write_text(txt, encoding="utf-8")
    buf = io.StringIO()
    wr = csv.writer(buf, lineterminator="\n")
    wr.writerow(CSV_COLS)
    for t in sheet["trades"]:
        wr.writerow(_csv_row(t))
    (out / f"{d}.csv").write_text(buf.getvalue(), encoding="utf-8")
    (out / f"{d}.md").write_text(_md(sheet), encoding="utf-8")
    (out / f"{d}.html").write_text(_html(sheet), encoding="utf-8")
    s = sheet["status"]
    subj = ("TEF CLOSE sheet " if s.get("mode") == "close" else "TEF trade sheet ") + f"{s['date']}: {s['trades_n']} trade{'s' if s['trades_n'] != 1 else ''}" + (f", {s['over_cap_n']} over the 2% cap" if s["over_cap_n"] else "") + (" - CHECK: stale or missing inputs" if s.get("warning") else "")
    (out / "email.json").write_text(json.dumps({"date": s["date"], "mode": s.get("mode"), "subject": subj, "html_file": str((out / f"{d}.html").resolve()), "csv_file": str((out / f"{d}.csv").resolve()),
                                                "send": True}, indent=1), encoding="utf-8")
    return out


def main():
    close = "--close" in sys.argv
    prices = {}
    if close:
        P = _load(HERE / "candidates/primary_ideas.json", {}) or {}
        prices = MD.intraday(sorted({x["sym"] for x in P.get("ideas", []) if x.get("tier") == "trade"}))
    sheet = build(close=close, prices=prices)
    out = write(HERE, sheet)
    s = sheet["status"]
    push = f"TEF sheet {s['date']}: {s['trades_n']} trades" + (f", {s['over_cap_n']} over the 2% cap" if s["over_cap_n"] else "") + "."
    print(json.dumps({"file": str(out / "sheet.json"), "csv": str(out / (s["date"] + ("_close" if s.get("mode") == "close" else "") + ".csv")), "push": push, **s}, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
