"""Quick IBKR connectivity test. Run AFTER TWS or IB Gateway is running with the API enabled.
Tries the common local API ports, connects read-only, and pulls a real-time SPY spot + one
option quote. If this prints live numbers, we're clear to wire the adapter into the book.
    C:/Python314/python.exe test_ibkr.py
"""
import sys
from ib_async import IB, Stock, Option

HOST = "127.0.0.1"
PORTS = [(7496, "TWS live"), (7497, "TWS paper"), (4001, "Gateway live"), (4002, "Gateway paper")]
CLIENT_ID = 17          # any unused id; must not collide with another API client

def connect():
    for port, label in PORTS:
        ib = IB()
        try:
            ib.connect(HOST, port, clientId=CLIENT_ID, timeout=6, readonly=True)
            print(f"OK  connected on {port} ({label})")
            return ib
        except Exception as e:
            print(f"..  {port} ({label}): {type(e).__name__} — {e}")
    return None

ib = connect()
if not ib:
    print("\nFAILED — check: TWS/Gateway running · API enabled · 127.0.0.1 trusted · port matches above.")
    sys.exit(1)

ib.reqMarketDataType(1)          # 1=live · 2=frozen · 3=delayed · 4=delayed-frozen (needs your subscription for live)

spy = Stock("SPY", "SMART", "USD"); ib.qualifyContracts(spy)
t = ib.reqMktData(spy, "", True, False); ib.sleep(2.5)
print(f"\nSPY   last {t.last}  bid {t.bid}  ask {t.ask}  close {t.close}")

try:
    chains = ib.reqSecDefOptParams(spy.symbol, "", spy.secType, spy.conId)
    ch = next((c for c in chains if c.exchange == "SMART"), chains[0])
    spot = t.last or t.close or 0
    exp = sorted(ch.expirations)[0]
    k = min(ch.strikes, key=lambda s: abs(s - spot)) if spot else sorted(ch.strikes)[len(ch.strikes) // 2]
    opt = Option("SPY", exp, k, "C", "SMART", tradingClass=ch.tradingClass); ib.qualifyContracts(opt)
    ot = ib.reqMktData(opt, "", True, False); ib.sleep(2.5)
    print(f"SPY   {exp} {k}C   bid {ot.bid}  ask {ot.ask}  last {ot.last}")
except Exception as e:
    print(f"option probe: {type(e).__name__} — {e}")

ib.disconnect()
print("\nIf SPY shows live numbers above, IBKR market data is working — ready to wire the adapter.")
