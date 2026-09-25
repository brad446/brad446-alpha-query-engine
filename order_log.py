# AQI Trading — append-only order blotter. Every fill / add / trim / cut writes one
# immutable line here; the Deployments tab renders it. Shared by the scheduled tasks
# (dipbuy_tranche.py, cut_spy_ironfly.py, strike_new_opens.py) and aqi_trading.py.
import json, os, time
from pathlib import Path

_LOG = Path(__file__).parent / "web" / "data" / "order_log.json"
_LOCK = _LOG.with_suffix(".lock")

# ⚠ 2026-09-17: two tranche tasks fired in the same minute; one read a half-written blotter, the old
#   read_orders() swallowed the JSONDecodeError and returned [], and append_order then REWROTE the
#   960-row blotter as a single order (recovered from the deployed copies). Rules now:
#   (1) a read that fails is retried, then RAISES — an append never proceeds on an empty/failed read;
#   (2) read-modify-write happens under an exclusive lock file (cross-process, Windows-safe);
#   (3) the write is atomic (temp file + os.replace) so a reader never sees a half-written file.
class _Lock:
    def __init__(self, path, timeout=20.0):
        self.path = path; self.timeout = timeout; self.fd = None
    def __enter__(self):
        t0 = time.time()
        while True:
            try:
                self.fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY); return self
            except FileExistsError:
                if time.time() - t0 > self.timeout:
                    try:                                            # stale lock (a crashed writer) — older than 60s → break it
                        if time.time() - os.path.getmtime(self.path) > 60: os.remove(self.path); continue
                    except OSError: pass
                    raise TimeoutError(f"order_log lock held too long: {self.path}")
                time.sleep(0.2)
    def __exit__(self, *a):
        try:
            if self.fd is not None: os.close(self.fd)
            os.remove(str(self.path))
        except OSError: pass

def _read_strict():
    last = None
    for _ in range(6):
        try:
            if not _LOG.exists(): return []
            txt = _LOG.read_text(encoding="utf-8")
            if not txt.strip(): return []
            return json.loads(txt)
        except Exception as e:
            last = e; time.sleep(0.5)
    raise RuntimeError(f"order_log.json unreadable after retries — refusing to write: {last}")

def read_orders():
    """read-only callers (renderers) keep the forgiving behaviour; writers use _read_strict."""
    try:
        return _read_strict()
    except Exception:
        return []

def _write_atomic(orders):
    _LOG.parent.mkdir(parents=True, exist_ok=True)
    tmp = _LOG.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(orders, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(str(tmp), str(_LOG))

def append_order(ts, id, sym, action, side, qty, unit, px,
                 kind="options", detail="", usd=None, realized=None, status="filled"):
    """action: open | buy | sell | trim | cut | strike | roll.  qty in `unit` (sh/ct).
    px = execution price; usd = notional/premium of THIS order; realized = booked P&L if a close."""
    date = ts.split(" ")[0] if " " in ts else ts
    with _Lock(_LOCK):
        orders = _read_strict()                                     # raises rather than clobbering
        if _LOG.exists() and len(orders) < 50 and _LOG.stat().st_size > 20000:
            raise RuntimeError("order_log.json parsed to a suspiciously short list for its size — refusing to write")
        orders.append(dict(ts=ts, date=date, id=id, sym=sym, action=action, side=side,
                           qty=qty, unit=unit, px=px, kind=kind, detail=detail,
                           usd=usd, realized=realized, status=status))
        _write_atomic(orders)
    return orders
