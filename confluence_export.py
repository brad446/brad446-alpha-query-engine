"""Nightly confluence snapshot (Brad 2026-10-10) - feeds the "Research Confluence" dashboard and builds the history
needed to test whether cross-bucket agreement predicts anything.

    python confluence_export.py      (run_daily.bat, right after testing_hub.py)

Re-runs testing_hub.py's own bucket-loading code (everything before its page writing), so the numbers match the
Testing Hub exactly, then writes:
  confluence/<asof>/ideas.json, buckets.json     dated snapshot, never overwritten (the history)
  confluence/latest_ideas.json, latest_buckets.json, latest_meta.json   what the morning upload task publishes
Each idea row adds: n_buckets, family / n_independent (Range-Close, STORM 50 and Ensemble 25 are ONE pooled family -
STORM and the Ensemble both pool every cand_*.json feed; Daily Testing equities+commodities = one family; Weekly
ideas+spreads = one family; STORM 50 + Ensemble 25 were removed from the hub 2026-10-10), regime theme, held flag (desk book) and the both-ways flag.
Kept OUT of web/ on purpose: the held flags are desk data and web/ is deployed.
"""
import json, sys
from collections import defaultdict, Counter
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "confluence"
FAMILY = {"dt": "Daily Testing", "dtc": "Daily Testing",   # STORM 50 / Ensemble 25 left the hub 2026-10-10, so no pooled family remains
          "wk": "Weekly", "wks": "Weekly"}


def hub_state():
    src = (ROOT / "testing_hub.py").read_text(encoding="utf-8")
    cut = src.index("TODAY = date.today().isoformat()")          # stop before any HTML / page writing
    g = {"__file__": str(ROOT / "testing_hub.py"), "__name__": "hub_export"}
    exec(compile(src[:cut], "testing_hub.py", "exec"), g)
    return g["BUCKETS"], g["grid"], set(g["conflicts"]), g["held"]


def main():
    sys.path.insert(0, str(ROOT))
    B, grid, conflicts, held = hub_state()
    try:
        from regime_blend import regime_for
        theme_of = lambda s: (regime_for(s) or {}).get("theme", "")
    except Exception:
        theme_of = lambda s: ""
    num = lambda v: v if isinstance(v, (int, float)) and v == v else None
    title = {b["key"]: b["title"] for b in B}
    fams = {k: {FAMILY.get(bk, title[bk]) for bk in d} for k, d in grid.items()}
    ideas = []
    for (sym, dr), d in grid.items():
        for bk, i in d.items():
            w, ba = num(i.get("win")), num(i.get("base"))
            ideas.append({"sym": sym, "dir": dr, "bucket": title[bk], "bucket_key": bk, "n_buckets": len(d),
                          "family": FAMILY.get(bk, title[bk]), "n_independent": len(fams[(sym, dr)]),
                          "win": w, "base": ba, "edge": round(w - ba, 1) if w is not None and ba is not None else None,
                          "med": num(i.get("med")), "n": num(i.get("n")), "signal": i.get("lead") or "", "horizon": i.get("dur") or "",
                          "held": held.get(sym, "") or "", "conflict": sym in conflicts, "theme": theme_of(sym)})
    today = date.today()
    buckets, asofs = [], []
    for b in B:
        a = str(b["asof"] or "")[:10]
        try:
            age = (today - date.fromisoformat(a)).days; asofs.append(a)
        except Exception:
            age = None
        syms = {(str(i["sym"]).upper(), i["dir"]) for i in b["ideas"] if i.get("sym")}
        buckets.append({"bucket": b["title"], "bucket_key": b["key"], "asof": a or None, "age_days": age, "ideas": len(syms),
                        "in_confluence": sum(1 for k in syms if len(grid.get(k, {})) >= 2), "page": b["href"]})
    asof = max(asofs) if asofs else today.isoformat()
    from datetime import timedelta                      # a weekend stamp (a feed's file time on a Saturday rebuild) -> the session it reflects
    d_ = date.fromisoformat(asof)
    while d_.weekday() >= 5: d_ -= timedelta(days=1)
    asof = d_.isoformat()
    names = {(r["sym"], r["dir"]): (r["n_buckets"], r["n_independent"]) for r in ideas}
    meta = {"asof": asof, "exported": datetime.now().strftime("%Y-%m-%d %H:%M"), "buckets": len(buckets), "idea_rows": len(ideas),
            "names": len(names), "multi": sum(1 for v in names.values() if v[0] >= 2), "independent": sum(1 for v in names.values() if v[1] >= 2),
            "stale_buckets": [b["bucket"] for b in buckets if b["age_days"] is None or b["age_days"] > 4]}
    day = OUT / asof
    day.mkdir(parents=True, exist_ok=True)
    for name, obj in (("ideas", ideas), ("buckets", buckets)):
        txt = json.dumps(obj, ensure_ascii=False)
        (day / f"{name}.json").write_text(txt, encoding="utf-8")
        (OUT / f"latest_{name}.json").write_text(txt, encoding="utf-8")
    (OUT / "latest_meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"confluence {asof}: {meta['names']} names, {meta['multi']} in 2+ buckets, {meta['independent']} in 2+ independent families"
          + (f" | STALE: {', '.join(meta['stale_buckets'])}" if meta["stale_buckets"] else ""))


if __name__ == "__main__":
    main()
