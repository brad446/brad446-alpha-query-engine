"""ibkr_report_pull.py - load IBKR's emailed Daily Trade Report into the live ledger (Brad 2026-11-10: "yes set up the nightly pull").

The mailbox is only reachable through the Gmail connector, so a Claude scheduled task (ibkr-trade-report-pull, weekdays 17:45) finds the messages and saves each one in RAW form; this
script does the rest, the same way every time:

    python ibkr_report_pull.py --missing            the last 10 weekdays with no report on file (what the task should look for)
    python ibkr_report_pull.py RAW.json [RAW.json]  verify each saved message, write its PDF to live/import and normalize it (ibkr_statement.import_reports)

A message is used only if it is from donotreply@interactivebrokers.com, Gmail recorded DKIM pass for interactivebrokers.com, the subject is 'Daily Trade Report for MM/DD/YYYY', and its one
PDF attachment is DailyTradeReport.YYYYMMDD.pdf for that same date. Anything else is refused and reported, never loaded. A date already on file is skipped, unless --force. Nothing is transmitted.
The nightly (18:30) picks the new file up through live_desk, so this only has to put it in place. Reports have no expiries, assignments or interest: those still need a statement CSV or Flex.
"""
import base64, email, email.policy, json, re, sys
from datetime import date, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent
IMPORT = BASE / "live" / "import"
SENDER = "donotreply@interactivebrokers.com"


def missing(days=10):
    """weekdays in the last two weeks with no report on file, after the last date a statement CSV already covers (a report can never add to those). Holidays simply find no email."""
    ends = [m.group(1) for f in IMPORT.glob("U*_*_*.csv") for m in [re.search(r"_(\d{8})\.csv$", f.name)] if m]
    covered = max(ends) if ends else ""
    out, d = [], date.today()
    while len(out) < days:
        if d.weekday() < 5: out.append(d)
        d -= timedelta(days=1)
    return [x.isoformat() for x in sorted(out) if f"{x:%Y%m%d}" > covered and not (IMPORT / f"tradereport_{x:%Y%m%d}.csv").exists()]


def extract(raw_json):
    """-> (yyyymmdd, pdf bytes). Raises ValueError saying why a message is refused."""
    j = json.loads(Path(raw_json).read_text(encoding="utf-8")); raw = j["raw"]
    b = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    if j.get("sizeEstimate") and len(b) != j["sizeEstimate"]: raise ValueError(f"truncated: {len(b)} bytes of {j['sizeEstimate']}")
    m = email.message_from_bytes(b, policy=email.policy.default)
    frm = str(m["from"] or "")
    if SENDER not in frm.lower(): raise ValueError(f"wrong sender: {frm[:80]}")
    auth = " ".join(str(x) for x in m.get_all("Authentication-Results", []))
    if not re.search(r"dkim=pass\s+header\.i=@interactivebrokers\.com", auth, re.I): raise ValueError("no DKIM pass for interactivebrokers.com")
    s = re.fullmatch(r"Daily Trade Report for (\d\d)/(\d\d)/(\d{4})", str(m["subject"] or "").strip())
    if not s: raise ValueError(f"not a Daily Trade Report: {str(m['subject'])[:80]}")
    day = s.group(3) + s.group(1) + s.group(2)
    pdfs = [p for p in m.iter_attachments() if str(p.get_filename() or "").lower().endswith(".pdf")]
    if len(pdfs) != 1 or pdfs[0].get_filename() != f"DailyTradeReport.{day}.pdf": raise ValueError(f"unexpected attachments: {[p.get_filename() for p in pdfs]}")
    data = pdfs[0].get_content()
    data = data.encode("latin-1") if isinstance(data, str) else data
    if data[:5] != b"%PDF-": raise ValueError("attachment is not a PDF")
    return day, data


def main(args):
    if args[:1] == ["--missing"]:
        print(json.dumps(missing())); return 0
    force = "--force" in args; paths = [a for a in args if a != "--force"]; bad = 0
    if not paths: print(__doc__); return 2
    sys.path.insert(0, str(BASE))
    import ibkr_statement as I
    for rp in paths:
        try:
            day, data = extract(rp)
            if (IMPORT / f"tradereport_{day}.csv").exists() and not force: print(f"{day}: already on file, skipped"); continue
            pdf = IMPORT / f"DailyTradeReport.{day}.pdf"; pdf.write_bytes(data)
            I.import_reports([pdf])
        except Exception as e:
            bad += 1; print(f"REFUSED {Path(rp).name}: {e}")
    print("missing now:", missing())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
