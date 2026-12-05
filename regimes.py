"""Named regimes for an event study. This is the only file to edit.

All History is not a line here. The scorer always adds it, and it is whatever
history the series actually has. Every line below is one regime. The windows
are consecutive: each one runs from its start through the day before the next
start, and the last one stays open through the latest bar.

An episode is counted in the regime of its event date. If the forward window
runs past the next start, it still belongs to the regime where the event happened.

Add a regime by inserting one Regime(...) line in start-date order, then run:

    python regimes.py

That rewrites web/regimes.js, which the Query Machine worker loads.
"""
import json
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
JS_PATH = HERE / "web" / "regimes.js"


class Regime:
    """One named window. `end` is inclusive; None means through the latest bar."""

    def __init__(self, id, label, start, end, description, vote=True):
        self.id, self.label, self.start, self.end = id, label, start, end
        self.description, self.vote = description, bool(vote)

    def as_dict(self):
        return {"id": self.id, "label": self.label, "start": self.start, "end": self.end,
                "description": self.description, "vote": self.vote}


# Brad 2026-12-05. Consecutive, confirmed. One line each.
REGIMES = [
    Regime("y2012_2016", "2012-2016", "2012-01-01", "2016-12-31", "2012 through 2016."),
    Regime("trump_1", "Trump #1", "2017-01-01", "2021-12-31", "2017 through 2021."),
    Regime("rate_hikes_2022", "2022 Rate Hikes", "2022-01-01", "2023-10-29", "2022 through the session before the October 30 2023 bottom."),
    Regime("oct_2023_bottom", "Oct 2023 Bottom", "2023-10-30", "2024-11-04", "October 30 2023 through the session before election day."),
    Regime("election_2024", "2024 Election", "2024-11-05", "2025-02-28", "Election day through February 2025."),
    Regime("tariff_2025", "2025 Tariff", "2025-03-01", "2025-11-30", "March through November 2025."),
    Regime("rotation_2025", "Dec 2025 Rotation", "2025-12-01", "2026-02-28", "December 2025 through February 2026."),
    Regime("iran_2026", "2026 Iran", "2026-03-01", "2026-06-30", "March through June 2026."),
    Regime("situational_2026", "Situational Awareness", "2026-07-01", None, "July 2026 through the latest bar."),
]


def next_day(iso):
    y, m, d = (int(x) for x in iso.split("-"))
    return (date(y, m, d) + timedelta(days=1)).isoformat()


def validate(regimes=None):
    """Raise ValueError if the windows are not consecutive, unique, and open at the end."""
    rs = list(REGIMES if regimes is None else regimes)
    if not rs:
        raise ValueError("at least one regime is required")
    ids = [r.id for r in rs]
    if len(ids) != len(set(ids)):
        raise ValueError("regime ids must be unique")
    labels = [r.label for r in rs]
    if len(labels) != len(set(labels)):
        raise ValueError("regime labels must be unique")
    if [r.start for r in rs] != sorted(r.start for r in rs):
        raise ValueError("list regimes in start-date order")
    for i, r in enumerate(rs):
        if not r.id or not r.label or not r.start or not r.description:
            raise ValueError(f"{r.id or '(blank)'} needs an id, label, start, and description")
        date.fromisoformat(r.start)
        if r.end is not None:
            date.fromisoformat(r.end)
            if r.end < r.start:
                raise ValueError(f"{r.id} ends before it starts")
        if r.end is None and i != len(rs) - 1:
            raise ValueError(f"{r.id} is open-ended but is not the last regime")
        if i + 1 < len(rs):
            nxt = rs[i + 1]
            if r.end is None or next_day(r.end) != nxt.start:
                raise ValueError(f"{r.id} ends {r.end}; {nxt.id} must start the next day")
    if rs[-1].end is not None:
        raise ValueError("the last regime must be open-ended (end=None), through the present")
    return rs


def payload(regimes=None):
    rs = validate(regimes)
    return [r.as_dict() for r in rs]


def js_text(regimes=None):
    body = json.dumps(payload(regimes), indent=2)
    return ("// Generated from regimes.py. Edit regimes.py, then run: python regimes.py\n"
            "export const REGIMES = " + body + ";\n")


def write(path=None):
    path = Path(path) if path else JS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(js_text(), encoding="utf-8")
    return path


if __name__ == "__main__":
    validate()
    p = write()
    print(f"wrote {p}")
    print("All History is added by the scorer and is not a line in this file.")
    for r in REGIMES:
        print(f"  {r.label:<24} {r.start}  to  {r.end or 'present'}")
