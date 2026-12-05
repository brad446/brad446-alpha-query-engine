"""The public Flash page must not carry the live trade list.

Does not import flash.py (that pulls the research stack). It executes only the
two functions that decide what the public page prints.

Run: python tests_flash_public.py
"""
import ast
import html
import re
from pathlib import Path

src = Path("flash.py").read_text(encoding="utf-8")
mod = ast.parse(src)
want_fn = {"public_gate_issues", "decision_scorecard_html"}
parts = []
for node in mod.body:
    if isinstance(node, ast.FunctionDef) and node.name in want_fn:
        parts.append(ast.get_source_segment(src, node))
    elif isinstance(node, ast.Assign):
        names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        if "_HELD_NOTE" in names:
            parts.append(ast.get_source_segment(src, node))

FIXTURE = {
    "decisions": 3,
    "overrides": 1,
    "closed_entries": 2,
    "min_n": 10,
    "nodes": [{
        "node": "N5 Sizing",
        "score": "sizes used vs equal capital",
        "n": 2,
        "detail": "stock n=2: actual +9,999 vs equal-size -1",
        "verdict": "FLAG: sizing trails equal size",
    }],
    "by_source": [{"source": "Desk", "n": 5, "win": 40, "median_ret": -1.2, "realized": -64542}],
    "recent": [{
        "ts": "2026-12-01T15:00",
        "kind": "exit",
        "who": "brad",
        "sym": "CRWD",
        "rule_says": "sell 80 shares",
        "decided": "sold 80 @ 412.50, P&L -1200",
        "override": 0,
    }],
}

ns = {"re": re, "E": html.escape, "ROOT": Path("."), "load": lambda p, default=None: FIXTURE}
exec("\n\n".join(parts), ns)

page = ns["decision_scorecard_html"]()
assert "CRWD" not in page, page
assert "64542" not in page, page
assert "9,999" not in page, page
assert "Latest decisions" not in page
assert "80 shares" not in page
assert "N5 Sizing" in page
assert "FLAG: sizing trails equal size" in page

issues = ns["public_gate_issues"]([
    "Data quality: KVUE history stopped - HELD in the live account",
    "Model files: board_ranked was not rebuilt",
])
text = " | ".join(issues)
assert "HELD in the live account" not in text, text
assert "KVUE history stopped" in text
assert "board_ranked" in text

# The generator source itself no longer writes the trade-list table.
fn = ast.get_source_segment(src, next(n for n in mod.body if isinstance(n, ast.FunctionDef) and n.name == "decision_scorecard_html"))
assert "Latest decisions" not in fn
assert "by_source" not in fn
assert 'n["detail"]' not in fn
print("tests_flash_public: ok")
