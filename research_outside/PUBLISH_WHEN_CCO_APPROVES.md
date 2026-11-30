# AQI-RN-2026-OUTSIDE-01 "The Outside Month" - HELD for compliance (Brad 2026-11-30: "Stage now, hold for CCO")

Final build: research_outside/AQI-RN-2026-OUTSIDE-01_The_Outside_Month.pdf (built after the Nov 30 close; TSLA confirmed at 413.73 vs Oct high 410.85).
NOT copied into web/studies/: every hourly / nightly research deploy publishes web/, so staging it there would put it live.

When the CCO approves the disclosure:
1. In research_outside/build_note.py replace the draft disclosure paragraph and the footer text ("Draft disclosure, pending compliance review") with the approved wording.
2. python research_outside/build_note.py --final
3. python add_study.py research_outside/AQI-RN-2026-OUTSIDE-01_The_Outside_Month.pdf --title "Outside Months Make Headlines, Not Returns" --category "Reversals" --blurb "2,093 monthly outside reversals across 114 large stocks and ETFs since 2000: neither direction beat an ordinary month over 1, 3, 6 or 12 months. Tesla's November is the hook." --date 2026-11-30 --deploy
   (--deploy rebuilds advisor.py and publishes; check no wrangler.toml / no node 'pages deploy' is running first, as for any research deploy)
