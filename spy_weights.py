"""
spy_weights — SPY constituent weights from the SSGA daily holdings file.

This is the one surviving piece of the retired weighted-breadth pipeline
(weighted_ad.py). The advisor Risk Lens concentration read
(conc_top1 / top5 / top10 / names in market_health.json) still needs live
S&P 500 cap weights, so that single function is preserved here in a slim,
dependency-free module. Only the weights are consumed downstream; the sector
map that the old pipeline attached is no longer built.

    from spy_weights import fetch_spy_weights
    weights, _ = fetch_spy_weights()      # weights: Series {ticker: weight_pct}, sums to 100
"""
import io

import pandas as pd
import requests

SPY_URL = ("https://www.ssga.com/library-content/products/fund-data/etfs/us/"
           "holdings-daily-us-en-spy.xlsx")


def fetch_spy_weights() -> tuple[pd.Series, pd.Series]:
    """
    Returns (weights, sectors):
      weights: Series {ticker: weight_pct}, normalized to sum to 100
      sectors: empty Series (kept for call-signature compatibility; the old
               weighted-breadth sector map is no longer produced)
    """
    print("Fetching SPY holdings from SSGA...")
    r = requests.get(SPY_URL, timeout=30, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0"
    })
    r.raise_for_status()

    raw = pd.read_excel(io.BytesIO(r.content), header=None, engine="openpyxl")
    hrow = next(
        (i for i, row in raw.iterrows()
         if any(str(v).strip().lower() == "ticker" for v in row.values)),
        None,
    )
    if hrow is None:
        raise ValueError("'Ticker' header not found in SPY Excel file.")

    df = pd.read_excel(io.BytesIO(r.content), header=hrow, engine="openpyxl")
    df.columns = [str(c).strip() for c in df.columns]
    renames = {}
    for c in df.columns:
        cl = c.lower()
        if "ticker" in cl:   renames[c] = "Ticker"
        elif "weight" in cl: renames[c] = "Weight"
        elif "asset" in cl:  renames[c] = "AssetClass"
    df.rename(columns=renames, inplace=True)

    if "AssetClass" in df.columns:
        df = df[df["AssetClass"].astype(str).str.lower().str.contains("equity", na=False)]

    df = df.dropna(subset=["Ticker", "Weight"])
    df["Ticker"] = df["Ticker"].astype(str).str.strip().str.upper()
    df["Weight"] = pd.to_numeric(df["Weight"], errors="coerce")
    df = df[df["Weight"] > 0]

    w = df.set_index("Ticker")["Weight"]
    w = w / w.sum() * 100
    print(f"  {len(w)} constituents loaded")
    return w, pd.Series(dtype=object)


# GICS sector → SPDR sector ETF
_GICS_ETF = {
    "information technology": "XLK", "technology": "XLK",
    "financials": "XLF", "financial": "XLF",
    "health care": "XLV", "healthcare": "XLV",
    "consumer discretionary": "XLY",
    "communication services": "XLC", "communications": "XLC",
    "industrials": "XLI",
    "consumer staples": "XLP",
    "energy": "XLE",
    "utilities": "XLU",
    "real estate": "XLRE",
    "materials": "XLB",
}


def fetch_sector_weights() -> dict:
    """
    Returns {SPDR sector ETF ticker: S&P 500 GICS sector weight %}, derived by
    summing the SSGA SPY daily-holdings file by its GICS Sector column and
    mapping each sector to its sector SPDR. Sums to ~100.
    """
    print("Fetching S&P sector weights from SSGA...")
    r = requests.get(SPY_URL, timeout=30, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0"
    })
    r.raise_for_status()
    raw = pd.read_excel(io.BytesIO(r.content), header=None, engine="openpyxl")
    hrow = next(
        (i for i, row in raw.iterrows()
         if any(str(v).strip().lower() == "ticker" for v in row.values)),
        None,
    )
    if hrow is None:
        raise ValueError("'Ticker' header not found in SPY Excel file.")
    df = pd.read_excel(io.BytesIO(r.content), header=hrow, engine="openpyxl")
    df.columns = [str(c).strip() for c in df.columns]
    wcol = next((c for c in df.columns if "weight" in c.lower()), None)
    scol = next((c for c in df.columns if "sector" in c.lower()), None)
    if not wcol or not scol:
        raise ValueError("Weight/Sector column not found in SPY Excel file.")
    df[wcol] = pd.to_numeric(df[wcol], errors="coerce")
    df = df.dropna(subset=[wcol, scol])
    df = df[df[wcol] > 0]
    by = df.groupby(df[scol].astype(str).str.strip().str.lower())[wcol].sum()
    out = {}
    for gics, wt in by.items():
        etf = _GICS_ETF.get(gics)
        if etf:
            out[etf] = out.get(etf, 0.0) + float(wt)
    tot = sum(out.values())
    if tot > 0:
        out = {k: round(v / tot * 100, 3) for k, v in out.items()}
    print(f"  {len(out)} sectors mapped, sum {sum(out.values()):.0f}%")
    return out
