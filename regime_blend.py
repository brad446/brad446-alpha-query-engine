"""
regime_blend.py — THEME REGIME DEFAULTS (adaptive blend)
========================================================
Brad, 2026-09-18: "Given the trading extremes in our thematics (war, rates…) I would like our DEFAULT testing
for anything ENERGY related to begin on March 1 2026" — then, same day: "the same adaptive weightings across
Semiconductors (August 2025 start) and Memory (DRAM) stocks."

His first idea was a 10-vs-5 event weight. Tested, it barely moves the metric: ten years of history is ~300
analogs and the regime is 5–50, so at 2:1 the regime is a few % of the weight (VLO 61% → 62% while the regime
itself reads 93%). He chose the ADAPTIVE BLEND:

    blended = λ · (since the theme's regime start)  +  (1 − λ) · (all history),     λ = n_regime / (n_regime + K),  K = 10

  · few regime analogs → leans on history;   · as the regime accumulates events it takes over by itself
  · the BASE RATE is blended the same way, so edge-over-base is like-for-like (MU's 94% is judged vs the
    regime's own 79% drift, not the 57% all-history drift)
Every themed study shows all three reads (all-history · regime-only with its n · blended) and RANKS / sizes on
the blend; "thin" is flagged under THIN regime events.

THEMES (precedence = the most recent regime start wins when a ratio spans two themes):
  energy  2026-03-01  the war regime — really refiners + products (VLO/MPC/PSX 82–93%); XLE flat, XOM worse
  memory  2025-08-01  the DRAM cycle — MU/WDC/STX completed reversals 88–100% / +29%; shorts win ~10%
  semis   2025-08-01  the capex chain — equipment + ETFs transformed (LRCX/AMAT/KLAC/SMH), AVGO/QCOM/TXN not

Usage:
    from regime_blend import regime_for, blend
    rg = regime_for(inst, cls)                      # None, or {"theme","start","label","short"}
    if rg: b = blend(events, regime=rg["start"])    # events = [(date 'YYYY-MM-DD', favorable return %), ...]
Back-compat: is_energy(inst, cls) and blend(events) (energy start) still work.
"""
import re
import numpy as np

K_BLEND = 10
THIN = 8
ENERGY_REGIME = "2026-03-01"
MEMORY_REGIME = "2025-08-01"
SEMIS_REGIME = "2025-08-01"
RATES_REGIME = "2026-03-01"     # ADOPTED by Brad 2026-09-18 ("regime for Rates Curves etc is accepted") - same catalyst date as energy

ENERGY = {
    "VLO", "MPC", "PSX", "DINO", "PBF", "DK", "PARR", "CVI",                                  # refiners
    "XOM", "CVX", "COP", "EOG", "DVN", "OXY", "FANG", "APA", "HES", "MRO", "CTRA", "EQT", "AR", "RRC", "OVV", "PXD", "SM", "MTDR", "CHRD", "PR",
    "SLB", "HAL", "BKR", "NOV", "FTI", "WFRD", "RIG", "VAL",                                   # services
    "LNG", "KMI", "WMB", "OKE", "ET", "EPD", "TRGP", "MPLX",                                   # midstream / LNG
    "XLE", "XOP", "OIH", "VDE", "CRAK", "AMLP", "USO", "UNG", "BNO", "XES", "IEO", "IEZ", "FCG", "PSCE", "FENY", "IXC", "UCO", "SCO", "BOIL", "KOLD",
    "CL=F", "RB=F", "HO=F", "BZ=F", "NG=F",                                                   # NB bare "CL" is Colgate — futures match only =F / contract codes
}
MEMORY = {"MU", "WDC", "STX", "SNDK", "DRAM", "PSTG", "NTAP"}
SEMIS = {
    "NVDA", "AMD", "AVGO", "TSM", "ASML", "LRCX", "AMAT", "KLAC", "MRVL", "MPWR", "QCOM", "TXN", "INTC", "ADI", "NXPI", "ON", "MCHP",
    "ARM", "ALAB", "CRDO", "TER", "ENTG", "ONTO", "AMKR", "GFS", "SWKS", "QRVO", "LSCC", "RMBS", "COHR", "LITE", "SMCI",
    "SMH", "SOXX", "XSD", "SOXQ", "PSI", "FTXL", "SMHEW", "SOXL", "SOXS", "AIRISK",
}
_FUT_ROOTS = ("CL", "RB", "HO", "BZ", "NG")
_CONTRACT = re.compile(r"^(CL|RB|HO|BZ|NG)[FGHJKMNQUVXZ]\d{1,2}$")                            # CLZ26, HOX6 …
_EN_NAMES = ("crude", "wti", "brent", "rbob", "gasoline", "heating oil", "natural gas", "nat gas")
_EN_CLS = ("energy", "wti crude", "brent", "rbob gasoline", "heating oil", "natural gas", "nat gas")

RATES = {"TLT", "IEF", "AGG", "MBB", "VCSH", "MUB", "BND", "GOVT", "BNDX", "SHY", "LQD", "HYG", "TIP", "TBT", "TMF", "EDV", "ZROZ", "VGLT", "SPTL",
         "ZT=F", "ZF=F", "ZN=F", "ZB=F", "UB=F", "EXHB.DE", "EXHC.DE", "EXHD.DE", "EXX6.DE", "GBS=F", "GBM=F", "GBL=F", "GBX=F"}
THEMES = [   # ordered by precedence: the most recent regime start first
    {"theme": "energy", "start": ENERGY_REGIME, "label": "Energy war-regime default (since Mar 1 2026)", "short": "Mar-26 blend",
     "name": "Energy · war regime", "color": "#B45309",
     "catalyst": "The war / supply shock: product cracks and refining margins re-priced, crude carried a persistent risk premium, and energy decoupled from the broad tape."},
    {"theme": "rates", "start": RATES_REGIME, "label": "Rates war / inflation regime default (since Mar 1 2026)", "short": "Mar-26 blend - rates",
     "name": "Rates - bond complex + curves", "color": "#1B7A43",
     "catalyst": "The same war / inflation impulse that re-priced energy: yields rose with crude (10y 4.05 -> 5.00), the front end repriced for a hawkish Fed, and the curve FLATTENED. Adopted by Brad 2026-09-18 on judgment - the nightly admission test is shown beside it, unedited."},
    {"theme": "memory", "start": MEMORY_REGIME, "label": "Memory / DRAM-cycle regime default (since Aug 1 2025)", "short": "Aug-25 blend · memory",
     "name": "Memory · DRAM cycle", "color": "#7B4FA6",
     "catalyst": "The DRAM / NAND up-cycle: AI-driven HBM and enterprise-SSD demand met constrained supply, and pricing power returned to the memory makers."},
    {"theme": "semis",  "start": SEMIS_REGIME,  "label": "Semiconductor capex-cycle regime default (since Aug 1 2025)", "short": "Aug-25 blend · semis",
     "name": "Semis · capex chain", "color": "#2D6A9F",
     "catalyst": "The AI capex cycle broadened from the GPU leaders into the equipment and foundry chain — wafer-fab equipment and the semi ETFs re-rated; the mature analog/handset names did not."},
]

def _legs(inst):
    s = str(inst or "")
    return [x.strip() for x in re.split(r"\s+vs\s+|/|\+|(?<=\d)-(?=[A-Z])|\s-\s", s, flags=re.I) if x.strip()]

def _is_energy_leg(u):
    return u in ENERGY or bool(_CONTRACT.match(u)) or (u.endswith("=F") and u[:-2] in _FUT_ROOTS)

def themes_of(inst, cls=None):
    """set of themes touched by the instrument or ANY leg of a ratio / calendar spread."""
    out = set(); s = str(inst or "")
    if (cls and str(cls).strip().lower() in _EN_CLS) or any(n in s.lower() for n in _EN_NAMES):
        out.add("energy")
    for leg in _legs(s):
        u = leg.upper()
        if _is_energy_leg(u): out.add("energy")
        if u in MEMORY: out.add("memory")
        if u in SEMIS: out.add("semis")
        if u in RATES: out.add("rates")
    return out

def regime_for(inst, cls=None):
    """the governing theme regime for this instrument (None when untouched by any theme)."""
    hit = themes_of(inst, cls)
    for t in THEMES:
        if t["theme"] in hit:
            return dict(t)
    return None

def is_energy(inst, cls=None):
    return "energy" in themes_of(inst, cls)

def _stat(vals):
    v = [float(x) for x in vals if x is not None and np.isfinite(x)]
    if not v:
        return {"n": 0, "win": None, "med": None}
    return {"n": len(v), "win": round(100.0 * sum(1 for x in v if x > 0) / len(v), 1), "med": round(float(np.median(v)), 2)}

def blend(events, regime=ENERGY_REGIME, k=K_BLEND, lam=None):
    """events = [(date 'YYYY-MM-DD', favorable-direction return %), ...]
    → {"all":{n,win,med}, "reg":{n,win,med}, "lam", "win", "med", "n", "thin", "regime"}
    win / med are the BLENDED defaults; with no regime events they equal all-history (λ = 0)."""
    ev = [(str(d)[:10], r) for d, r in events if r is not None]
    a = _stat([r for _, r in ev]); g = _stat([r for d, r in ev if d >= regime])
    # `lam` given = blend a BASE RATE with its SIGNAL's own regime weight. A base rate has an event every session, so its natural lambda is ~0.95
    # while a thin signal's is ~0.3: edge = (mostly-history signal) - (mostly-regime base) then MANUFACTURES an edge out of pure drift
    # (bond-ETF longs showed +43 'edge' on 2026-09-20 because bonds fell since March). Like-for-like (Rule 4) means the SAME weight on both sides.
    lam = ((g["n"] / (g["n"] + k)) if g["n"] else 0.0) if lam is None else (float(lam) if g["n"] else 0.0)
    def mix(x_reg, x_all):
        if x_all is None: return x_reg
        if x_reg is None or lam == 0: return x_all
        return lam * x_reg + (1 - lam) * x_all
    win = mix(g["win"], a["win"]); med = mix(g["med"], a["med"])
    return {"all": a, "reg": g, "lam": round(lam, 2), "regime": regime,
            "win": (round(win, 1) if win is not None else None), "med": (round(med, 2) if med is not None else None),
            "n": a["n"], "thin": bool(g["n"] < THIN)}

def blend_for(inst, events, cls=None):
    """convenience: (regime dict or None, blend dict or None) — the blend carries theme / label / short for display."""
    rg = regime_for(inst, cls)
    if not rg:
        return None, None
    b = blend(events, regime=rg["start"])
    return rg, b

def pack(b, rg):
    """the compact block the pages embed per idea."""
    return {"reg": b["reg"], "all": b["all"], "lam": b["lam"], "thin": b["thin"], "regime": b["regime"],
            "theme": rg["theme"], "label": rg["label"], "short": rg["short"]}

def tag(b):
    g, a = b["reg"], b["all"]
    if not g["n"]:
        return f"no analogs since {b['regime']} · all-history {a['win']:.0f}% (n{a['n']})"
    return (f"regime blend: {b['win']:.0f}% / {b['med']:+.2f}%  [since {b['regime']} {g['win']:.0f}% / {g['med']:+.2f}% n{g['n']}"
            f"{' THIN' if b['thin'] else ''} · all {a['win']:.0f}% / {a['med']:+.2f}% n{a['n']} · λ {b['lam']:.2f}]")

if __name__ == "__main__":
    for t in ("VLO", "XLE/TAN", "NQ=F/CL=F", "CLZ26-CLZ27", "CL", "AAPL", "MU", "WDC", "SMH", "AIWIN/SMH", "SMH/XLE", "MU/SMH", "LRCX", "PSCE/IJR"):
        rg = regime_for(t); print(f"{t:14} -> {rg['theme'] + ' since ' + rg['start'] if rg else 'none'}")
