"""Deterministic checks for the rules in AGENTS.md. No network, no brokerage."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from harness.state import MAX_ATTEMPTS, SAME_ERROR_LIMIT

ROOT = Path(__file__).resolve().parents[1]

CONTRACT_NEEDLES = (
    "goal",
    "inputs",
    "output",
    "constraints",
    "done_when",
    "EXPECTED",
    "SAW",
    "same error twice",
    f"{MAX_ATTEMPTS} attempts",
    "python harness/verify.py",
    "DEMO_FROZEN",
    "Deploy",
    "Secrets",
    "migration",
    ".harness/state.json",
)

SECRET_RES = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
)

SKIP_SUFFIX = {
    ".db", ".sqlite", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf",
    ".parquet", ".pkl", ".zip", ".woff", ".woff2", ".ico",
}
GITIGNORE_NEEDLES = (".dev.vars", ".env*", "clients.local.json", "live/.flex*", ".harness/")


def _tracked_files() -> list[str]:
    """Tracked files plus untracked files that are not gitignored."""
    out = subprocess.check_output(
        ["git", "ls-files", "-z", "-c", "-o", "--exclude-standard"], cwd=ROOT)
    return [p for p in out.decode().split("\0") if p]


def map_problems() -> list[tuple[str, str]]:
    raw = json.loads((ROOT / "harness" / "map.json").read_text(encoding="utf-8"))
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    problems = []
    for key, value in raw.items():
        paths = [value] if isinstance(value, str) else list(value)
        for rel in paths:
            if not (ROOT / rel).is_file():
                problems.append((f"{rel} exists", "missing"))
            if rel not in agents:
                problems.append((f"AGENTS.md mentions {rel}", "not mentioned"))
        if key not in agents.lower() and key != "verify":
            problems.append((f"AGENTS.md names the {key} group", "group name missing"))
    if raw.get("verify") != "harness/verify.py":
        problems.append(("map verify entry is harness/verify.py", str(raw.get("verify"))))
    return problems


def contract_problems() -> list[tuple[str, str]]:
    problems = []
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for needle in CONTRACT_NEEDLES:
        if needle not in agents:
            problems.append((f"AGENTS.md contains {needle!r}", "missing"))
    if SAME_ERROR_LIMIT != 2:
        problems.append(("same-error stall limit is 2", str(SAME_ERROR_LIMIT)))
    if MAX_ATTEMPTS != 3:
        problems.append(("attempt stall limit is 3", str(MAX_ATTEMPTS)))
    head = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")[:800]
    if "@AGENTS.md" not in head:
        problems.append(("CLAUDE.md imports @AGENTS.md near the top", "import missing"))
    if "domain handbook" not in head:
        problems.append(("CLAUDE.md points at AGENTS.md and keeps the handbook", "pointer missing"))
    return problems


def boundary_problems() -> list[tuple[str, str]]:
    problems = []
    if not (ROOT / "DEMO_FROZEN").is_file():
        problems.append(("DEMO_FROZEN exists", "missing"))
    vehicle = (ROOT / "vehicle.py").read_text(encoding="utf-8")
    if "def guard" not in vehicle or "sys.exit(0)" not in vehicle:
        problems.append(("vehicle.guard stops a frozen demo writer with exit 0", "guard missing"))
    stage = (ROOT / "order_stage.py").read_text(encoding="utf-8")
    n_place = len(re.findall(r"\.placeOrder\(", stage))
    if n_place != 1:
        problems.append(("order_stage.py has exactly one .placeOrder(", f"{n_place} calls"))
    if "transmit=True" in stage:
        problems.append(("order_stage.py never sets transmit=True", "transmit=True is present"))
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for needle in GITIGNORE_NEEDLES:
        if needle not in ignore:
            problems.append((f".gitignore contains {needle}", "missing"))
    workflow = ROOT / ".github" / "workflows" / "verify.yml"
    if not workflow.is_file():
        problems.append((".github/workflows/verify.yml exists", "missing"))
    else:
        text = workflow.read_text(encoding="utf-8")
        if "python harness/verify.py" not in text:
            problems.append(("CI runs python harness/verify.py", "command missing"))
        for banned in ("wrangler", "pages deploy", "git push"):
            if banned in text:
                problems.append((f"CI workflow does not contain {banned!r}", "found"))
    return problems


def _bad_tracked_path(rel: str) -> str:
    name = Path(rel).name
    if name == ".env" or name.startswith(".env") or name == ".dev.vars":
        return "env file"
    if name in {"clients.local.json", "credentials.json", "id_rsa", "id_ed25519"}:
        return name
    if rel.startswith("live/.flex"):
        return "flex token"
    if name.endswith((".pem", ".p12", ".key")):
        return name
    return ""


def secret_problems() -> list[tuple[str, str]]:
    problems = []
    for rel in _tracked_files():
        why = _bad_tracked_path(rel)
        if why:
            problems.append(("no secret-shaped paths tracked", f"{rel} ({why})"))
            continue
        path = ROOT / rel
        if not path.is_file() or path.suffix.lower() in SKIP_SUFFIX or path.stat().st_size > 1_000_000:
            continue
        blob = path.read_bytes()
        if b"\0" in blob[:8192]:
            continue
        try:
            text = blob.decode("utf-8")
        except UnicodeDecodeError:
            continue
        for cre in SECRET_RES:
            hit = cre.search(text)
            if hit:
                problems.append(("no credential material in tracked files", f"{rel}: {hit.group(0)[:12]}…"))
                break
    return problems
