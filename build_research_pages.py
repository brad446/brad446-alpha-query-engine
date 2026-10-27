"""
build_research_pages — slim driver for the standalone research analytics pages
that used to be built by `weighted_ad.py --web`.

When the weighted-breadth pipeline was retired, these five NON-breadth pages
still needed a home, so they build here directly off export_dashboard (which
remains the shared page/chrome library):

    macro.html    Macro correlation matrix
    squeeze.html  Short-squeeze candidates
    hedge.html    Portfolio hedge designer
    space.html    SpaceX ecosystem
    news.html     News & feed directory

Usage:  python build_research_pages.py
"""
import sys
from pathlib import Path

import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
WEB = Path(__file__).parent / "web"
WEB.mkdir(exist_ok=True)

from export_dashboard import (export_html_macro_correlation_aq,
                              export_html_squeeze_aq, export_html_hedge_aq,
                              export_html_space_aq, export_html_news_aq)


def fetch_macro_prices(period: str = "2y") -> pd.DataFrame:
    """Daily adjusted closes for the macro-correlation universe (via yfinance)."""
    import yfinance as yf
    import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
    tickers = ["SPY", "GLD", "TLT", "HYG", "IWM", "UUP", "USO", "XLF", "XLE"]
    try:
        raw = yf.download(tickers, period=period, auto_adjust=True,
                          progress=False, threads=True)
        prices = raw["Close"].copy() if isinstance(raw.columns, pd.MultiIndex) else raw.copy()
        prices = prices.dropna(how="all").dropna(axis=1, how="all")
        print(f"  Macro prices: {len(prices)} days, {len(prices.columns)} assets "
              f"({', '.join(prices.columns.tolist())})")
        return prices
    except Exception as e:
        print(f"  Warning: fetch_macro_prices failed ({e}); returning empty DataFrame.")
        return pd.DataFrame()


if __name__ == "__main__":
    print("[1/5] Macro Correlations -> macro.html")
    export_html_macro_correlation_aq(fetch_macro_prices(period="2y"), out=WEB / "macro.html")
    print("[2/5] Short Squeeze Candidates -> squeeze.html")
    export_html_squeeze_aq(out=WEB / "squeeze.html")
    print("[3/5] Portfolio Hedge Designer -> hedge.html")
    export_html_hedge_aq(out=WEB / "hedge.html")
    print("[4/5] SpaceX Ecosystem -> space.html")
    export_html_space_aq(out=WEB / "space.html")
    print("[5/5] News & Feed Directory -> news.html")
    export_html_news_aq(out=WEB / "news.html")
    print("Saved: macro.html, squeeze.html, hedge.html, space.html, news.html")
