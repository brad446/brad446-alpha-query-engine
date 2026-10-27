"""Snap the Kelly plan's option-vertical strikes to ACTUAL listed strikes/expirations.

build_kelly_radar.py picks approximate strikes off a rounding grid; some don't list, so they price
to $0 and the runner skips them. This reads kelly_deploy_plan.json, and for every option leg pulls
the live chain, picks the listed expiration nearest the target, snaps short/long strikes to listed
strikes near the intended OTM%/width, validates a nonzero premium, and writes the plan back. Prints
the resulting structure table (strikes, premium, max-loss/contract, target contracts).

  python snap_kelly_strikes.py [--plan kelly_deploy_plan.json]
"""
import argparse, json, sys
from datetime import datetime, date
from pathlib import Path
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
from remark_options import price
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

D = Path(__file__).resolve().parent / "web" / "data"
VERT = {"bull_put_spread", "bear_call_spread", "call_spread", "put_spread"}
CREDIT = {"bull_put_spread", "bear_call_spread"}


def nearest(strikes, target):
    return min(strikes, key=lambda s: abs(s - target))


def pick_exp(exps, want):
    wd = date.fromisoformat(want)
    return min(exps, key=lambda e: abs((date.fromisoformat(e) - wd).days))


def snap_leg(leg):
    tkr = leg["ticker"]; struct = leg["structure"]; med = leg["score"]["med"]
    try:
        tk = yf.Ticker(tkr)
        exps = list(tk.options)
        if not exps:
            return "no expirations"
        exp = pick_exp(exps, leg["expiry"])
        try:
            spot = float(tk.fast_info["lastPrice"])
        except Exception:
            spot = float(tk.history(period="1d")["Close"].iloc[-1])
        chain = tk.option_chain(exp)
        is_call = struct in ("call_spread", "bear_call_spread")
        strikes = sorted(float(s) for s in (chain.calls if is_call else chain.puts)["strike"].tolist())
        if len(strikes) < 3:
            return "thin chain"
        w = max(0.08, min(0.16, (med or 5) / 100 * 1.8))          # spread width
        if struct == "call_spread":                                # debit, bullish: long ~ATM / short OTM up
            lk = nearest(strikes, spot); sk = nearest(strikes, spot * (1 + w))
        elif struct == "put_spread":                               # debit, bearish: long ~ATM / short OTM down
            lk = nearest(strikes, spot); sk = nearest(strikes, spot * (1 - w))
        elif struct == "bull_put_spread":                          # credit, bullish: short OTM put / long below
            otm = max(0.08, min(0.12, (med or 6) / 100))
            sk = nearest(strikes, spot * (1 - otm)); lk = nearest(strikes, sk - spot * 0.05)
        else:                                                      # bear_call_spread: credit, bearish
            otm = max(0.08, min(0.12, (med or 6) / 100))
            sk = nearest(strikes, spot * (1 + otm)); lk = nearest(strikes, sk + spot * 0.05)
        if sk == lk:                                               # ensure a real width
            idx = strikes.index(sk)
            lk = strikes[max(0, idx - 1)] if struct in ("bull_put_spread", "put_spread") else strikes[min(len(strikes) - 1, idx + 1)]
        leg["expiry"] = exp; leg["short_strike"] = sk; leg["long_strike"] = lk; leg["spot_at_snap"] = round(spot, 2)
        pr = price({"id": leg["id"], "ticker": tkr, "structure": struct, "short_strike": sk,
                    "long_strike": lk, "expiry": exp, "mult": leg.get("mult", 100)})
        px = float(pr["mark"]) if pr and pr.get("mark") is not None else 0.0
        leg["snap_premium"] = round(px, 2)
        tag = datetime.strptime(exp, "%Y-%m-%d").strftime("%b%d")
        if struct == "call_spread":   leg["sym"] = f"{tkr} {tag} {lk:g}/{sk:g} call spread"
        elif struct == "put_spread":  leg["sym"] = f"{tkr} {tag} {lk:g}/{sk:g} put spread"
        elif struct == "bull_put_spread": leg["sym"] = f"{tkr} {tag} {sk:g}/{lk:g} put spread"
        else:                          leg["sym"] = f"{tkr} {tag} {sk:g}/{lk:g} call spread"
        width = abs(sk - lk) * leg.get("mult", 100)
        ml = (width - px * leg.get("mult", 100)) if struct in CREDIT else px * leg.get("mult", 100)
        leg["max_loss_per_ct"] = round(ml)
        leg["target_ct"] = max(1, int(leg["target_risk"] // max(ml, 1.0)))
        return "ok" if px > 0.02 else "PRICED $0"
    except Exception as e:
        return f"ERR {str(e)[:50]}"


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--plan", default="kelly_deploy_plan.json")
    args = ap.parse_args()
    plan = json.loads((D / args.plan).read_text(encoding="utf-8"))
    print(f"{'#':>2} {'SYM':11}{'struct':16}{'exp':>7}{'strikes':>14}{'prem':>7}{'ml/ct':>8}{'ct':>4}  status")
    for leg in plan["legs"]:
        if leg["structure"] not in VERT:
            print(f"{leg['rank']:>2} {leg['sym_disp']:11}{leg['structure']:16}{'':>7}{'':>14}{'':>7}{'':>8}{'':>4}  (non-option)")
            continue
        st = snap_leg(leg)
        sk = leg.get("short_strike"); lk = leg.get("long_strike")
        print(f"{leg['rank']:>2} {leg['sym_disp']:11}{leg['structure']:16}{leg.get('expiry',''):>7}"
              f"{f'{lk:g}/{sk:g}':>14}{leg.get('snap_premium',0):>7.2f}{leg.get('max_loss_per_ct',0):>8,}"
              f"{leg.get('target_ct',0):>4}  {st}")
    (D / args.plan).write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    bad = [l["sym_disp"] for l in plan["legs"] if l["structure"] in VERT and l.get("snap_premium", 0) <= 0.02]
    if bad: print("\n** still $0 (need attention):", ", ".join(bad))
    print(f"\nSnapped {sum(1 for l in plan['legs'] if l['structure'] in VERT)} option legs -> {args.plan}")


if __name__ == "__main__":
    main()
