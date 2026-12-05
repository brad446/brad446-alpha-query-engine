"""
Range-Close universe builder
=============================
Curate a generous large-cap pool, pull each name's market cap (stocks) / net
assets (ETFs) from yfinance ONCE, rank, and keep the true top 250 stocks + top
75 ETFs. Writes web/data/rangeclose_universe.json for range_close.py to read.

Run weekly (or on demand) — the daily study just reads the cached ticker list,
so this slow cap-fetch never runs in the nightly hot path.

    python build_rangeclose_universe.py
"""
import json, time, sys
from pathlib import Path
from datetime import datetime
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)

WEB = Path(__file__).parent / "web"; (WEB / "data").mkdir(parents=True, exist_ok=True)
N_STOCKS, N_ETFS = 250, 75

# ── candidate pools (deliberately larger than the target so cap-ranking + any
#    fetch failures still leave a full top-N). Dedup is automatic via the set. ──
STOCK_POOL = """
NVDA MSFT AAPL GOOGL GOOG AMZN META AVGO TSLA BRK-B LLY WMT JPM V ORCL MA NFLX XOM COST JNJ
HD PG ABBV BAC KO UNH PLTR CRM CVX TMUS WFC CSCO PM IBM ABT GE MRK LIN AMD NOW MS AXP ISRG GS
INTU ACN DIS TXN RTX QCOM BKNG ADBE CAT T VZ PFE AMGN SPGI BSX UBER BLK C NEE HON SYK TJX LOW
DHR PGR GILD BA UNP ETN ADP MMC COP MU ADI LRCX KLAC PANW CRWD ANET MDT VRTX REGN CB SCHW FI SO
DE MO BMY PLD DUK APH CME ICE ELV MCD KKR AMAT TT SNPS CDNS EQIX WM MCK CI SHW CL ZTS MMM GD APD
FCX EMR NSC ITW AON PH MSI CVS ORLY HCA FDX ECL SLB WELL TDG APO PNC USB AJG MAR PCAR ROP AZO CMG
COF NKE TFC RSG CPRT PSA TRV SPG MET AEP CARR GEV VST NXPI ROST KMB OKE PAYX PSX MPC DHI FTNT ODFL
KVUE HLT CTAS IDXX A DELL WMB EW EA CSX GWW BK ALL D SRE F GM STZ KDP MNST CCI DLR AME OTIS VLO
FANG HES KHC EXC XEL ED PEG WEC AWK DOW LYB PPG NUE STLD CTVA CHTR COIN ABNB DDOG SNOW TEAM WDAY
ADSK MRVL SMCI ON MCHP KEYS GLW TEL AVB EQR ESS MAA DFS SYF NTRS RF HBAN CFG KEY MTB FITB TROW AMP
RJF PRU AFL GL PFG CNC MOH HUM LH DGX RMD ZBH BAX BDX ALGN STE WST COO HOLX PODD MTD WAT KMI TRGP
EPD LNG BKR HAL DVN EOG OXY APA CTRA GIS K HSY MKC CAG TSN HRL CLX CHD CINF HIG AIG ACGL WRB PYPL
FIS GPN LMT NOC HII LHX TXT UPS JBHT EXPD CHRW AMT SBAC IRM VICI O WY ARE INVH SWKS QRVO INTC MELI
NEM VLTO GEHC KDP DASH TTD ANSS FTV IFF EL HUBB PWR VMC MLM CBRE FAST URI PAYC ULTA DPZ YUM MCO VRSK
NDAQ TW MSCI FICO BR CTSH IT GRMN ZS PLTR WDC STX HPQ HPE JCI ROK AMD DOV XYL BALL AVY PKG IP
""".split()

ETF_POOL = """
SPY IVV VOO VTI QQQ VUG VEA IEFA VTV BND AGG VGT IWF IJH VXUS IEMG IJR GLD VIG VO IWM VWO XLK BNDX
SCHD VB IWD RSP VYM ITOT IVW VEU TLT VT MUB LQD IWB QUAL DIA XLF VCSH IXUS MBB JEPI DGRO USMV VV EFA
GOVT SCHF XLV XLE XLI XLY XLP XLU XLB XLRE XLC SMH SOXX IBB XBI IYW VNQ SCHX SCHG SCHB MGK DVY SDY
VONG VTWO IWR IWS IWP EEM GDX SLV IAU IEF SHY BIL SGOV SHV VGIT VGSH VCIT HYG JNK EMB BSV SPDW SPLG
SPYG SPYV JEPQ SCHP FTEC QQQM VOOG ARKK MOAT VONV VBR VBK IJK IJJ IWN IWO VXF VNQI FNDX FNDF COWZ
""".split()

# Always kept, even when the top-75 assets cut would drop them. The honest-check
# catalog scores MTUM/SPYV, XLY/XLP, GLD/SLV and HYG/TLT, and the Compass ratio
# panel (sector_compass.py). MTUM, QQQE, SPHB, SPLV, SPMO and COPX are not in the
# pool above; XLY, SLV, HYG and LQD are, but a volume cut can still drop them.
PINNED_ETFS = ["MTUM", "XLY", "SLV", "HYG", "QQQE", "SPHB", "SPLV", "SPMO", "COPX", "LQD"]

import pandas as pd

def chunked_prices(pool, period="3mo", size=40):
    """Reliable last close + ~60d avg volume per ticker, via chunked chart-endpoint
    downloads. A missing close = no usable data in this environment (delisted, or a
    Yahoo-side symbol gap) → the name is dropped, since the daily study couldn't
    compute its bars either. This is the authoritative liveness signal."""
    close, avgvol = {}, {}
    for i in range(0, len(pool), size):
        ch = pool[i:i + size]
        try:
            px = yf.download(ch, period=period, progress=False, auto_adjust=True)
        except Exception:
            continue
        C = px.get("Close"); V = px.get("Volume")
        if C is None: continue
        if isinstance(C, pd.Series): C = C.to_frame(ch[0]); V = V.to_frame(ch[0])
        for s in ch:
            if s in C.columns:
                cc = C[s].dropna()
                if len(cc):
                    close[s] = float(cc.iloc[-1])
                    if V is not None and s in V.columns:
                        vv = V[s].dropna().tail(60)
                        if len(vv): avgvol[s] = float(vv.mean())
        print(f"  prices {min(i+size,len(pool))}/{len(pool)}  ({len(close)} live)")
    return close, avgvol

def shares_of(sym):
    """Shares outstanding via fast_info (chart-backed, resilient — returns even when
    quoteSummary 404s). Returns float or None."""
    try:
        sh = yf.Ticker(sym).fast_info.get("shares")
        return float(sh) if sh else None
    except Exception:
        return None

def etf_aum(sym, tries=2):
    """ETF net assets via .info (reliable for ETFs in practice). Returns float/None."""
    for k in range(tries):
        try:
            info = yf.Ticker(sym).info
            aum = info.get("totalAssets") or info.get("netAssets") or info.get("marketCap")
            if aum: return float(aum)
        except Exception:
            pass
        time.sleep(0.4 * (k + 1))
    return None

def rank_stocks(pool, n):
    pool = sorted(set(pool))
    print(f"\nSTOCKS: {len(pool)} candidates")
    close, _ = chunked_prices(pool)
    live = [s for s in pool if s in close]
    dead = [s for s in pool if s not in close]
    if dead: print(f"  no data (delisted/gap, dropped): {', '.join(dead)}")
    print(f"  {len(live)} live -> cap = shares x close")
    caps, miss = {}, []
    for i, s in enumerate(live, 1):
        sh = shares_of(s)
        if sh: caps[s] = sh * close[s]
        else: miss.append(s)
        if i % 40 == 0: print(f"  shares {i}/{len(live)}")
        time.sleep(0.02)
    med = sorted(caps.values())[len(caps) // 2] if caps else 5e10
    for s in miss: caps[s] = med                          # keep live names; median-fill missing shares
    if miss: print(f"  shares-filled (kept, live): {', '.join(miss)}")
    ranked = sorted(caps.items(), key=lambda kv: -kv[1])[:n]
    print(f"  -> kept {len(ranked)}; top {ranked[0][0]} ${ranked[0][1]/1e9:.0f}B ... floor {ranked[-1][0]} ${ranked[-1][1]/1e9:.1f}B")
    return ranked

def rank_etfs(pool, n):
    pool = sorted(set(pool))
    print(f"\nETFS: {len(pool)} candidates")
    close, avgvol = chunked_prices(pool)
    live = [s for s in pool if s in close]
    dead = [s for s in pool if s not in close]
    if dead: print(f"  no data (dropped): {', '.join(dead)}")
    print(f"  {len(live)} live -> rank by net assets (AUM)")
    aums, miss = {}, []
    for i, s in enumerate(live, 1):
        a = etf_aum(s)
        if a: aums[s] = a
        else: miss.append(s)
        if i % 40 == 0: print(f"  aum {i}/{len(live)}")
        time.sleep(0.02)
    # fallback for missing AUM: dollar-volume proxy (monotone-ish with size for big ETFs)
    for s in miss:
        aums[s] = close[s] * avgvol.get(s, 0) * 20 or (sorted(aums.values())[len(aums)//2] if aums else 1e10)
    if miss: print(f"  aum-filled via $vol proxy: {', '.join(miss)}")
    ranked = sorted(aums.items(), key=lambda kv: -kv[1])[:n]
    print(f"  -> kept {len(ranked)}; top {ranked[0][0]} ${ranked[0][1]/1e9:.0f}B ... floor {ranked[-1][0]} ${ranked[-1][1]/1e9:.1f}B")
    return ranked

def main():
    stocks = rank_stocks(STOCK_POOL, N_STOCKS)
    etfs   = rank_etfs(ETF_POOL, N_ETFS)
    have = {s for s, _ in etfs}
    for sym in PINNED_ETFS:
        if sym not in have:
            etfs.append((sym, 0.0))
            print(f"  pinned {sym}: kept for the study catalog even if it is outside the top {N_ETFS} by assets")
    out = {
        "asof": datetime.now().strftime("%Y-%m-%d"),
        "n_stocks": len(stocks), "n_etfs": len(etfs),
        "stocks": [[s, c] for s, c in stocks],
        "etfs":   [[s, c] for s, c in etfs],
    }
    fp = WEB / "data" / "rangeclose_universe.json"
    fp.write_text(json.dumps(out), encoding="utf-8")
    print(f"\nSaved {fp}  ({len(stocks)} stocks + {len(etfs)} ETFs)")

if __name__ == "__main__":
    main()
