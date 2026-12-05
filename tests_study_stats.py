"""Synthetic tests for the event-study statistics. No price files required.

    python tests_study_stats.py
"""
import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import regimes as R
import study_stats as S


def days(start, end):
    d, out = date.fromisoformat(start), []
    last = date.fromisoformat(end)
    while d <= last:
        out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def maps(n, horizons, fill=0.1, at=None):
    """Base return `fill` every session. `at` is {index: return} applied to every horizon."""
    fwd = {h: [fill] * n for h in horizons}
    base = {h: [fill] * n for h in horizons}
    for i, v in (at or {}).items():
        for h in horizons:
            fwd[h][i] = v
    return fwd, base


def test_regimes_are_brad_confirmed_and_consecutive():
    R.validate()
    labels = [r.label for r in R.REGIMES]
    assert labels == ["2012-2016", "Trump #1", "2022 Rate Hikes", "Oct 2023 Bottom", "2024 Election",
                      "2025 Tariff", "Dec 2025 Rotation", "2026 Iran", "Situational Awareness"]
    assert R.REGIMES[0].start == "2012-01-01" and R.REGIMES[0].end == "2016-12-31"
    assert R.REGIMES[1].start == "2017-01-01" and R.REGIMES[1].end == "2021-12-31"
    assert R.REGIMES[2].start == "2022-01-01" and R.REGIMES[2].end == "2023-10-29"
    assert R.REGIMES[3].start == "2023-10-30" and R.REGIMES[3].end == "2024-11-04"
    assert R.REGIMES[4].start == "2024-11-05" and R.REGIMES[4].end == "2025-02-28"
    assert R.REGIMES[5].start == "2025-03-01" and R.REGIMES[5].end == "2025-11-30"
    assert R.REGIMES[6].start == "2025-12-01" and R.REGIMES[6].end == "2026-02-28"
    assert R.REGIMES[7].start == "2026-03-01" and R.REGIMES[7].end == "2026-06-30"
    assert R.REGIMES[8].start == "2026-07-01" and R.REGIMES[8].end is None
    # one line in the file is one regime
    src = (HERE / "regimes.py").read_text(encoding="utf-8")
    assert sum(1 for line in src.splitlines() if line.strip().startswith("Regime(")) == len(R.REGIMES)
    text = R.js_text()
    assert "TODO" not in text
    assert "All History" not in text  # added by the scorer, not a dated line
    written = (HERE / "web" / "regimes.js").read_text(encoding="utf-8")
    assert written == text


def test_wilson_and_bh_match_the_known_values():
    lo, hi = S.wilson(8, 10)
    assert abs(lo * 100 - 54.08) < 0.02 and abs(hi * 100 - 93.14) < 0.02
    assert S.t_crit(9) == 1.8331
    # stretch-lab step-up: sorted p 0.01, 0.03, 0.04, 0.20, M=4
    qs = S.bh_q([0.01, 0.04, 0.03, 0.20, None])
    assert qs[4] is None
    assert qs[0] == 0.04
    assert abs(qs[2] - 0.0533) < 1e-9
    assert abs(qs[1] - 0.0533) < 1e-9
    assert qs[3] == 0.2
    assert abs(S.binom_p(8, 10, 0.5) - 0.109375) < 1e-6


def test_cluster_then_drop_overlapping_forward_windows():
    # five consecutive signal days are one episode; a second event 30 sessions later is another
    decluster_case()
    dates = days("2020-01-01", "2020-06-01")
    n = len(dates)
    # 20 is outside the gap of 10, so it is a second episode, but not outside a 21-session horizon
    idx = [0, 1, 2, 3, 4, 20]
    fwd, base = maps(n, [21], fill=0.0, at={i: 3.0 for i in idx})
    study = S.score_study(dates, idx, fwd, base, [21], gap=10)
    assert study["signal_days"] == 6
    assert study["episodes"] == 2
    allr = study["horizons"][0]["rows"][0]
    assert allr["label"] == "All History"
    assert allr["n"] == 1
    # spaced far enough, both count
    idx2 = [0, 1, 2, 3, 4, 40]
    fwd2, base2 = maps(n, [21], fill=0.0, at={i: 3.0 for i in idx2})
    study2 = S.score_study(dates, idx2, fwd2, base2, [21], gap=10)
    assert study2["horizons"][0]["rows"][0]["n"] == 2


def decluster_case():
    assert S.decluster([0, 1, 2, 3, 4, 30], 10) == [0, 30]
    assert S.decluster([0, 11], 10) == [0, 11]
    assert S.decluster([0, 11], 21) == [0]
    return [0, 1, 2, 3, 4, 30]


def test_episode_belongs_to_the_event_date_even_if_the_forward_window_crosses():
    dates = days("2023-10-01", "2024-12-31")
    i_hike = dates.index("2023-10-29")     # last day of 2022 Rate Hikes
    i_bot = dates.index("2023-11-20")      # inside Oct 2023 Bottom, far enough that the windows don't overlap
    assert i_bot - i_hike > 10
    n = len(dates)
    fwd, base = maps(n, [10], fill=0.2)
    fwd[10][i_hike] = 4.0
    fwd[10][i_bot] = 4.0
    study = S.score_study(dates, [i_hike, i_bot], fwd, base, [10], gap=5)
    rows = {r["id"]: r for r in study["horizons"][0]["rows"]}
    # the Oct 29 event's 10-day window lands in November, inside the next regime. It still counts here.
    assert rows["rate_hikes_2022"]["n"] == 1
    assert rows["oct_2023_bottom"]["n"] == 1
    assert rows["all"]["n"] == 2
    assert "event date" in study["note"]


def test_small_sample_is_not_an_edge():
    dates = days("2018-01-01", "2018-06-01")
    idx = [0, 30, 60, 90]                  # 4 episodes, every one up hard
    n = len(dates)
    fwd, base = maps(n, [5], fill=-0.2, at={i: 8.0 for i in idx})
    study = S.score_study(dates, idx, fwd, base, [5], gap=10)
    h = study["horizons"][0]
    allr = h["rows"][0]
    assert allr["n"] == 4 and allr["small"] and allr["hit"] == 100.0
    assert h["calls_edge"] is False
    assert "small sample" in h["text"].lower()
    assert "No action." in h["text"]
    assert h["action"] == "none"
    assert "not a trade" in h["text"].lower()


def test_holdout_that_reverses_is_not_an_edge():
    # Plenty of episodes before 2023, all up; plenty after, all down. The idea fails out of sample.
    dates = days("2019-01-01", "2024-06-01")
    idx = list(range(0, len(dates), 15))
    n = len(dates)
    fwd = {10: [0.1] * n}
    base = {10: [0.1 if i % 2 == 0 else -0.1 for i in range(n)]}
    for i in idx:
        fwd[10][i] = 4.0 if dates[i] < "2023-01-01" else -4.0
    study = S.score_study(dates, idx, fwd, base, [10], gap=10)
    allr = study["horizons"][0]["rows"][0]
    assert allr["oos"]["kind"] == "2023-01-01"
    assert allr["oos"]["status"] == "failed"
    assert study["horizons"][0]["calls_edge"] is False
    assert study["headline"]["calls_edge"] is False


def _panel(step, value_at):
    """Every `step`th session is an event. value_at(date) is that event's forward return."""
    dates = days("2012-01-01", "2026-12-01")
    n = len(dates)
    idx = list(range(0, n, step))
    fwd = {10: [0.2 if i % 2 == 0 else -0.2 for i in range(n)]}
    base = {10: list(fwd[10])}
    for i in idx:
        fwd[10][i] = value_at(dates[i])
    return S.score_study(dates, idx, fwd, base, [10], gap=10)


def test_holds_when_every_regime_with_a_sample_agrees():
    study = _panel(12, lambda d: 4.0)
    h = study["horizons"][0]
    assert h["verdict"] == "holds" and h["detail"] == "holds across regimes"
    assert h["calls_edge"] is True
    assert study["headline"]["calls_edge"] is True
    # the short regimes stay under 10 and are named as not voting, not as an edge
    assert "Not enough episodes to vote" in h["reason"]
    allr = h["rows"][0]
    assert allr["n"] >= S.MIN_N and allr["edge"] >= 5
    assert allr["oos"]["status"] == "confirmed"
    assert allr["q"] is not None and allr["q"] <= S.Q_MAX
    assert allr["hit_lo"] is not None and allr["hit_lo"] <= allr["hit"] <= allr["hit_hi"]
    assert allr["hit_hi"] - allr["hit_lo"] > 0


def test_regime_specific_and_sign_conflict():
    dates = days("2012-01-01", "2026-12-01")
    n = len(dates)
    idx = list(range(0, n, 12))
    base_ret = [0.2 if i % 2 == 0 else -0.2 for i in range(n)]
    fwd = {10: list(base_ret)}
    for j, i in enumerate(idx):
        # later events alternate, so they do not inherit the even-index base and fake an edge
        fwd[10][i] = 4.0 if dates[i] <= "2016-12-31" else (0.2 if j % 2 == 0 else -0.2)
    study = S.score_study(dates, idx, fwd, {10: base_ret}, [10], gap=10)
    h = study["horizons"][0]
    assert h["verdict"] == "regime-specific"
    assert h["detail"] == "regime-specific (only in 2012-2016)"
    assert h["calls_edge"] is False

    fwd2 = {10: list(base_ret)}
    for i in idx:
        if dates[i] <= "2016-12-31":
            fwd2[10][i] = 4.0
        elif dates[i] <= "2021-12-31":
            fwd2[10][i] = -4.0
    study2 = S.score_study(dates, idx, fwd2, {10: base_ret}, [10], gap=10)
    assert study2["horizons"][0]["verdict"] == "not robust"
    assert "disagree" in study2["horizons"][0]["reason"]
    assert study2["headline"]["calls_edge"] is False


def test_rank_and_z_do_not_use_the_future():
    rising = [i * 0.01 for i in range(80)]
    with_future = rising + [1e6]
    a = S.causal_rank_flag(rising, 5, "top", min_hist=20)
    b = S.causal_rank_flag(with_future, 5, "top", min_hist=20)
    assert a == [i for i in b if i < len(rising)]
    # a full-sample rank of an early point DOES move once the spike exists: that is the lookahead we refuse
    def full_sample_top(values, i, tail=5, min_hist=20):
        hist = sorted(v for v in values if v is not None)
        if len(hist) < min_hist:
            return False
        # percentile of values[i] against the WHOLE sample, including the future
        pc = sum(1 for v in hist if v <= values[i]) / len(hist) * 100
        return pc >= 100 - tail
    # one future spike is enough to push yesterday's high out of the top 1%
    assert full_sample_top(rising, len(rising) - 1, tail=1)
    assert not full_sample_top(with_future, len(rising) - 1, tail=1)

    rng = __import__("random").Random(1)
    quiet = [rng.uniform(-0.01, 0.01) for _ in range(120)]
    quiet[80] = 5.0
    later = quiet + [50.0] * 30
    za = S.causal_z_flag(quiet, 40, 2, "above")
    zb = S.causal_z_flag(later, 40, 2, "above")
    assert 80 in za
    assert za == [i for i in zb if i < len(quiet)]


def test_ratio_and_completed_periods():
    d, c = S.align_ratio(["2020-01-01", "2020-01-02", "2020-01-03"], [10, 10, 12],
                         ["2020-01-01", "2020-01-03"], [2, 3])
    assert d == ["2020-01-01", "2020-01-03"] and c == [5.0, 4.0]
    # week ending Friday 2024-01-05 is complete; a file that stops on Thursday is not
    week = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
    assert S.resample(week, [1, 2, 3, 4], "W")[0] == ["2024-01-05"]
    assert S.resample(week[:3], [1, 2, 3], "W")[0] == []
    # January is complete once February has started, and also once the next weekday would be February.
    # A file that stops mid-month has not closed the month, so that bar is dropped.
    jan = ["2024-01-02", "2024-01-31", "2024-02-01"]
    assert S.resample(jan, [1, 2, 3], "M")[0] == ["2024-01-31"]
    assert S.resample(["2024-01-31"], [2], "M")[0] == ["2024-01-31"]
    assert S.resample(["2024-01-15"], [1], "M")[0] == []
    flagged = S.move_flag([100, 100, 90, 100], 1, 5, "down")
    assert flagged == [2]


def test_page_engine_matches():
    """The worker's scoreStudy is the same function on the same inputs."""
    dates = days("2024-06-01", "2024-08-01")
    n = len(dates)
    idx = list(range(0, n, 4))
    fwd, base = maps(n, [5, 10], fill=-0.1, at={i: (2.5 if i % 8 == 0 else -1.5) for i in idx})
    rng = {h: [2.0] * n for h in (5, 10)}
    py = S.score_study(dates, idx, fwd, base, [5, 10], gap=10, rng=rng)
    payload = {"dates": dates, "eventIdx": idx, "horizons": [5, 10], "gap": 10,
               "fwd": {str(h): fwd[h] for h in fwd}, "base": {str(h): base[h] for h in base},
               "rng": {str(h): rng[h] for h in rng}}
    path = HERE / "web" / "study_panel.js"
    script = (
        "import { scoreStudy, wilson, bhQ, decluster, tCrit } from " + json.dumps(path.as_uri()) + ";\n"
        "const input = " + json.dumps(payload) + ";\n"
        "const study = scoreStudy(input);\n"
        "const lo = wilson(8, 10);\n"
        "const out = { study, wilson: [lo[0] * 100, lo[1] * 100], t: tCrit(9),\n"
        "  bh: bhQ([0.01, 0.04, 0.03, 0.20, null]), dec: decluster([0,1,2,3,4,30], 10) };\n"
        "process.stdout.write(JSON.stringify(out));\n"
    )
    proc = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    js = json.loads(proc.stdout)
    assert abs(js["wilson"][0] - 54.08) < 0.02 and abs(js["wilson"][1] - 93.14) < 0.02
    assert js["t"] == 1.8331 and js["dec"] == [0, 30]
    assert js["bh"][0] == 0.04 and js["bh"][4] is None
    got = js["study"]
    assert got["headline"]["verdict"] == py["headline"]["verdict"]
    assert got["headline"]["calls_edge"] == py["headline"]["calls_edge"]
    assert got["headline"]["text"] == py["headline"]["text"]
    assert got["episodes"] == py["episodes"] and got["signal_days"] == py["signal_days"]
    for a, b in zip(got["horizons"], py["horizons"]):
        assert a["h"] == b["h"] and a["verdict"] == b["verdict"] and a["calls_edge"] == b["calls_edge"]
        assert a["text"] == b["text"]
        for ra, rb in zip(a["rows"], b["rows"]):
            for key in ("id", "n", "hit", "hit_lo", "hit_hi", "med", "avg", "edge", "p", "q", "small"):
                assert ra[key] == rb[key], (a["h"], ra["id"], key, ra[key], rb[key])
            assert ra["oos"]["status"] == rb["oos"]["status"]
            assert ra["oos"]["kind"] == rb["oos"]["kind"]


def test_ma_distance_matches_the_query_machine_and_ignores_the_future():
    # 64 closes at 100 and one at 90. The 65-day average includes today: (6400+90)/65.
    # 90 is about 9.3% under that average, so a 3% below flag fires, and a later crash does not move it.
    flat = [100.0] * 64 + [90.0]
    assert S.ma_dist_flag(flat, 65, 3, "below") == [64]
    assert 64 in S.ma_dist_flag(flat + [10.0], 65, 3, "below")
    assert S.ma_dist_flag([100.0] * 64 + [99.0], 65, 3, "below") == []
    # a ratio is just A/B, then the same average
    dates = ["2020-01-02", "2020-01-03"]
    # not enough for a 65-day average; the flag simply returns nothing rather than looking ahead
    assert S.ma_dist_flag([1.0, 0.5], 65, 3, "below") == []


def test_a_negative_edge_is_a_short_candidate():
    study = _panel(12, lambda d: -4.0)
    h = study["horizons"][0]
    assert h["action"] == "short" and h["calls_edge"] is True
    assert "Short candidate" in h["text"]
    assert study["headline"]["action"] == "short"


def test_a_compressed_range_with_no_direction_is_a_neutral_candidate():
    dates = days("2012-01-01", "2026-12-01")
    n = len(dates)
    idx = list(range(0, n, 12))
    # direction is a coin flip, the same shape as the base, so it is not a long or a short
    ret = [0.2 if i % 2 == 0 else -0.2 for i in range(n)]
    fwd, base = {10: list(ret)}, {10: list(ret)}
    for j, i in enumerate(idx):
        fwd[10][i] = 0.2 if j % 2 == 0 else -0.2
    # most sessions have a wide close-path; the events are tight
    width = [6.0 if i % 2 == 0 else 1.0 for i in range(n)]
    for i in idx:
        width[i] = 0.3
    study = S.score_study(dates, idx, fwd, base, [10], gap=10, rng={10: width})
    h = study["horizons"][0]
    assert h["action"] == "neutral", h["text"]
    assert h["structure"] == "premium-selling spread"
    assert h["calls_edge"] is False
    assert "No strike" in h["text"]
    assert "not a trade" in h["text"].lower()
    rall = next(r for r in h["range_rows"] if r["id"] == "all")
    assert f"Range test: n {rall['n']}" in h["text"]
    assert f"p {rall['p']:.4f}" in h["text"]
    assert f"q {rall['q']:.2f}" in h["text"]
    assert study["headline"]["range_n"] == rall["n"]
    assert study["headline"]["range_q"] == rall["q"]
    assert study["headline"]["edge"] == next(r for r in h["rows"] if r["id"] == "all")["edge"]
    assert f"{study['headline']['edge']:+.1f} pts" in study["headline"]["text"]


def test_catalog_uses_the_moving_average_rule_and_names_mtum():
    import study_catalog as C
    labels = [s.label for s in C.studies()]
    assert "QQQ/SPY · -3% below 65d MA" in labels
    assert "IWF/IWD · -6% below 65d MA" in labels
    assert any(s.symbol == "MTUM/SPYV" and s.kind == "ma_dist" for s in C.studies())
    assert "MTUM" in C.symbols_needed()
    uni = (HERE / "build_rangeclose_universe.py").read_text(encoding="utf-8")
    hist = (HERE / "build_rc_history.py").read_text(encoding="utf-8")
    assert 'PINNED_ETFS = ["MTUM", "XLY", "SLV", "HYG", "QQQE", "SPHB", "SPLV", "SPMO", "COPX", "LQD"]' in uni
    assert "--symbols" in hist and "ibkr_hist is futures only" in hist


def test_compass_ratio_spreads_are_in_the_catalog():
    import study_catalog as C
    pairs = ["SPY/RSP", "MTUM/RSP", "SMH/QQQE", "QQQ/QQQE", "SPHB/SPLV", "IJR/IWM",
             "SPYV/SPY", "SPMO/SPY", "COPX/GLD", "HYG/LQD", "SPYV/SPMO"]
    assert len(pairs) == 11
    rows = [s for s in C.studies() if s.symbol in pairs]
    assert len(rows) == 44
    grid = {("ma_dist", 65, side, float(pct), "D") for side in ("below", "above") for pct in (3, 6)}
    for sym in pairs:
        cells = [s for s in rows if s.symbol == sym]
        assert len(cells) == 4
        assert {(s.kind, s.n, s.side, s.pct, s.freq) for s in cells} == grid
    assert C.COMPASS_LEGS == ["QQQE", "SPHB", "SPLV", "SPMO", "COPX", "LQD"]
    for leg in C.COMPASS_LEGS:
        assert leg in C.symbols_needed()
    hint = S.price_file_hint(pairs, C.COMPASS_LEGS)
    assert hint.startswith("python build_rc_history.py --symbols ")
    for leg in C.COMPASS_LEGS:
        assert leg in hint.split()
    assert S.price_file_hint(C.COMPASS_LEGS, C.COMPASS_LEGS) == (
        "python build_rc_history.py --symbols QQQE SPHB SPLV SPMO COPX LQD")


def test_the_catalog_number_is_the_headline_horizon():
    """JSON edge and the sentence must be the same horizon. The first horizon is often not that one."""
    dates = days("2016-01-01", "2026-06-01")
    n = len(dates)
    idx = list(range(30, n, 15))
    fwd5 = [None] * n
    fwd21 = [0.05] * n
    base5 = [0.05] * n
    base21 = [0.05 if i % 2 == 0 else -0.05 for i in range(n)]
    for j, i in enumerate(idx):
        fwd21[i] = 6.0
        if j % 5 == 0:
            fwd5[i] = 0.2
    study = S.score_study(dates, idx, {5: fwd5, 21: fwd21}, {5: base5, 21: base21}, [5, 21], gap=10)
    head = study["headline"]
    first = next(r for r in study["horizons"][0]["rows"] if r["id"] == "all")
    named = next(b for b in study["horizons"] if b["h"] == head["horizon"])
    named_all = next(r for r in named["rows"] if r["id"] == "all")
    assert head["horizon"] != study["horizons"][0]["h"]
    assert head["edge"] == named_all["edge"]
    assert head["n"] == named_all["n"]
    assert head["edge"] != first["edge"]
    assert f"{head['edge']:+.1f} pts" in head["text"]


def test_neutral_is_refused_when_the_range_test_fails():
    cons = {"verdict": "not robust"}
    direction = {"small": True, "base_thin": False, "edge": 0.0, "oos": {"status": "thin"}, "q": 1.0, "n": 2}
    good = {"small": False, "base_thin": False, "edge": -20.0, "oos": {"status": "confirmed"}, "q": 0.05, "n": 40, "p": 0.01}
    holds = {"verdict": "holds"}
    assert S.decide_action(cons, direction, holds, good)[0] == "neutral"
    assert S.decide_action(cons, direction, holds, dict(good, q=0.21))[0] == "none"
    failed = dict(good)
    failed["oos"] = {"status": "failed"}
    assert S.decide_action(cons, direction, holds, failed)[0] == "none"
    assert S.decide_action(cons, direction, {"verdict": "not robust"}, good)[0] == "none"


def test_an_unscored_result_is_labelled_and_not_sized():
    page = (HERE / "query_machine.py").read_text(encoding="utf-8")
    worker = (HERE / "web" / "_worker.js").read_text(encoding="utf-8")
    assert "Not scored by the Honest check" in page
    assert "const passes = scored && approved" in page
    assert "honest.scored === true" in worker
    assert "notScoredStudy(" in worker


def test_t_table_is_the_same_list_in_the_page_engine():
    js = (HERE / "web" / "study_panel.js").read_text(encoding="utf-8")
    py = (HERE / "study_stats.py").read_text(encoding="utf-8")
    # the critical-value string is copied verbatim; a one-character drift fails here
    needle = "6.3138,2.9200,2.3534,2.1318,2.0150"
    assert needle in js and needle in py
    assert "1.6526,1.6526,1.6525,1.6525" in js and "1.6526,1.6526,1.6525,1.6525" in py


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for fn in fns:
        try:
            fn()
            print(f"ok  {fn.__name__}")
        except Exception:
            failed += 1
            import traceback
            print(f"FAIL {fn.__name__}")
            traceback.print_exc()
    if failed:
        sys.exit(1)
    print(f"{len(fns)} passed")
