"""ibkr_hist_export.py - IBKR full-session daily bars for the Query Machine (Brad 2026-10-14: "we need to use IBKR not yahoo for this").

The Query Machine engine runs on Cloudflare and cannot reach TWS, so this script (trading machine) pulls IBKR's continuous-futures
daily OHLC and publishes it as web/data/ibkr_hist/<ROOT>=F.json; the worker reads that file first and uses Yahoo only for older
CLOSES (with intraday open/high/low blanked, so intraday conditions can only match on IBKR bars).

Why: on ZB, Yahoo's closes match IBKR to 1/32 on 276 of 284 days, but its session LOW/HIGH missed IBKR's by >2/32 on 44 of 284 days
(it misses overnight extremes) - intraday-excursion questions undercount on Yahoo.
Limits: IBKR serves ~18 months of continuous-futures history (from ~Apr 2025); bars before real volume starts are padding (O=H=L=C)
and are dropped. IBKR's continuous series is roll-adjusted, so its LEVELS differ from Yahoo's; daily changes are what matter here.
Deep history (2000+) with true session highs/lows needs a vendor (e.g. Norgate, Databento) - to replace Yahoo entirely.

    python ibkr_hist_export.py            (hourly pass + nightly; ~1-2 min)
    python ibkr_hist_export.py ZB CL      (just these roots)
"""
import json, sys, time
from datetime import datetime
from pathlib import Path
D = Path(__file__).parent; sys.path.insert(0, str(D))
import ib_fetch as I

OUT = D / "web" / "data" / "ibkr_hist"; OUT.mkdir(parents=True, exist_ok=True)
CLIENT_ID = 62
# Yahoo-style symbol -> (IBKR root, exchange, currency). US-listed futures the Query Machine is asked about.
UNIVERSE = {
    "ZB=F": ("ZB", "CBOT"), "ZN=F": ("ZN", "CBOT"), "ZF=F": ("ZF", "CBOT"), "ZT=F": ("ZT", "CBOT"),
    "ES=F": ("ES", "CME"), "NQ=F": ("NQ", "CME"), "YM=F": ("YM", "CBOT"), "RTY=F": ("RTY", "CME"),
    "CL=F": ("CL", "NYMEX"), "NG=F": ("NG", "NYMEX"), "HO=F": ("HO", "NYMEX"), "RB=F": ("RB", "NYMEX"),
    "GC=F": ("GC", "COMEX"), "SI=F": ("SI", "COMEX"), "HG=F": ("HG", "COMEX"), "PL=F": ("PL", "NYMEX"), "PA=F": ("PA", "NYMEX"),
    "ZC=F": ("ZC", "CBOT"), "ZW=F": ("ZW", "CBOT"), "ZS=F": ("ZS", "CBOT"), "ZL=F": ("ZL", "CBOT"), "ZM=F": ("ZM", "CBOT"),
    "KC=F": ("KC", "NYBOT"), "SB=F": ("SB", "NYBOT"), "CT=F": ("CT", "NYBOT"), "CC=F": ("CC", "NYBOT"),
    "LE=F": ("LE", "CME"), "HE=F": ("HE", "CME"),
    "6E=F": ("EUR", "CME"), "6J=F": ("JPY", "CME"), "6B=F": ("GBP", "CME"), "6A=F": ("AUD", "CME"), "6C=F": ("CAD", "CME"), "6S=F": ("CHF", "CME"),
}


def export(ib, sym, root, exch):
    df = I.hist_cont(ib, root, exch, duration="30 Y", bar="1 day", what="TRADES")
    if df is None or not len(df):
        return None
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    # IBKR pads older history with flat zero-volume bars (O=H=L=C) whose closes do not match the market: keep only the stretch AFTER the
    # last padded bar (2026-10-14 probe: ZB/ZN real from Apr 2025, ES mid-2024, CL mid-2023; padding is interleaved for some roots)
    pad = df[(df["Volume"] <= 0) & (df["High"] <= df["Low"])]
    if len(pad): df = df[df.index > pad.index[-1]]
    # SHORT FETCH (2026-11-02): IBKR served less than 30 Y (hist_cont stepped down) -> keep the file's older bars and splice the fresh ones on
    # (the continuous series is NOT roll-adjusted: HO / LE / CL matched the old file to the cent on ~500 shared days), fresh bars win the overlap
    req, srv = df.attrs.get("requested"), df.attrs.get("served")         # captured now: concat below drops attrs
    short = bool(srv) and srv != req
    spliced = 0
    if short and (OUT / f"{sym}.json").exists():
        try:
            import pandas as pd
            old = json.loads((OUT / f"{sym}.json").read_text(encoding="utf-8"))
            od = pd.DataFrame({"Open": old["o"], "High": old["h"], "Low": old["l"], "Close": old["c"], "Volume": old["v"]}, index=pd.to_datetime(old["d"]))
            od = od[od.index < df.index[0]]
            spliced = len(od)
            if spliced: df = pd.concat([od, df])
        except Exception as e:
            print(f"  {sym}: could not splice onto the old file ({str(e)[:60]})")
    if len(df) < 60:
        return None
    r = lambda x: float(f"{x:.6g}")
    rec = {"t": sym, "root": root, "exch": exch, "src": "IBKR continuous futures, full (Globex) session, roll-adjusted",
           "built": datetime.now().strftime("%Y-%m-%d %H:%M"), "first": str(df.index[0].date()), "last": str(df.index[-1].date()),
           "d": [str(x.date()) for x in df.index], "o": [r(x) for x in df["Open"]], "h": [r(x) for x in df["High"]],
           "l": [r(x) for x in df["Low"]], "c": [r(x) for x in df["Close"]], "v": [int(x) for x in df["Volume"]]}
    if short: rec["short_fetch"] = {"requested": req, "served": srv, "kept_old_bars": spliced}
    (OUT / f"{sym}.json").write_text(json.dumps(rec, separators=(",", ":")), encoding="utf-8")
    return rec


def main(only=None):
    ib = I.connect(client_id=CLIENT_ID)[0]; ib.RequestTimeout = 60
    ok, bad, t0 = [], [], time.time()
    try:
        for sym, (root, exch) in UNIVERSE.items():
            if only and root not in only and sym.replace("=F", "") not in only:
                continue
            try:
                rec = export(ib, sym, root, exch)
                (ok if rec else bad).append(f"{sym} {rec['first']}..{rec['last']} ({len(rec['d'])})" + (f" SHORT {rec['short_fetch']['served']} + {rec['short_fetch']['kept_old_bars']} old bars" if rec.get("short_fetch") else "") if rec else sym)
                if not rec:
                    try:
                        import data_events; data_events.record("fetch_miss", "ibkr_hist_export", sym, "no usable bars - the file keeps its old data")
                    except Exception:
                        pass
            except Exception as e:
                bad.append(f"{sym} ({str(e)[:50]})")
                try:
                    import data_events; data_events.record("fetch_failed", "ibkr_hist_export", sym, str(e)[:200])
                except Exception:
                    pass
    finally:
        ib.disconnect()
    idx = sorted(p.stem for p in OUT.glob("*=F.json"))
    (OUT / "_index.json").write_text(json.dumps({"built": datetime.now().strftime("%Y-%m-%d %H:%M"), "symbols": idx}), encoding="utf-8")
    print(f"ibkr_hist_export: {len(ok)} exported, {len(bad)} failed in {time.time() - t0:.0f}s")
    for x in ok: print("  ", x)
    if bad: print("  FAILED:", ", ".join(bad))


if __name__ == "__main__":
    main([a.upper() for a in sys.argv[1:]] or None)
