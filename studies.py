"""
Studies Library
===============
A searchable library of the trading studies you've built (PDF form).
Drop any PDF into  web/studies/  and it appears here on the next build —
title / date / page-count auto-derived from the PDF, and optionally enriched
by  web/studies/_manifest.json  (per-file title, date, category, blurb, tags).

Output: web/studies.html
"""
import sys, os, re, json, html
from pathlib import Path
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp)
try:
    import fitz  # PyMuPDF
except Exception:
    fitz = None

WEB = Path(__file__).parent / "web"
SDIR = WEB / "studies"; SDIR.mkdir(parents=True, exist_ok=True)
ACCENT = "#2D6A9F"

# ── manifest (optional per-file overrides) ───────────────────────────────────
manifest = {}
mpath = SDIR / "_manifest.json"
if mpath.exists():
    try:
        manifest = {k: v for k, v in json.loads(mpath.read_text(encoding="utf-8")).items()
                    if not k.startswith("_") and isinstance(v, dict)}
    except Exception:
        manifest = {}

def prettify(fn):
    stem = re.sub(r"\.pdf$", "", fn, flags=re.I)
    stem = re.sub(r"[_\-]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    return stem[:1].upper() + stem[1:] if stem else fn

def parse_pdf_date(s):
    if not s:
        return None
    m = re.search(r"D:(\d{4})(\d{2})(\d{2})", s)
    if m:
        try:
            return datetime(int(m[1]), int(m[2]), int(m[3]))
        except Exception:
            return None
    return None

def pdf_meta(path):
    """(pages, pdf_title, creation_date, first_page_text) — best-effort."""
    if fitz is None:
        return (None, None, None, "")
    try:
        d = fitz.open(str(path))
        pages = d.page_count
        md = d.metadata or {}
        title = (md.get("title") or "").strip() or None
        cdate = parse_pdf_date(md.get("creationDate") or md.get("modDate"))
        txt = ""
        if pages:
            txt = (d[0].get_text() or "").strip()
        d.close()
        return (pages, title, cdate, txt)
    except Exception:
        return (None, None, None, "")

def first_blurb(txt, title):
    if not txt:
        return ""
    lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
    # skip a leading line that just repeats the title
    body = " ".join(lines[1:] if (lines and title and lines[0][:40].lower() == title[:40].lower()) else lines)
    body = re.sub(r"\s+", " ", body).strip()
    return body[:240] + ("…" if len(body) > 240 else "")

STUDIES = []
for p in sorted(SDIR.glob("*.pdf")):
    fn = p.name
    over = manifest.get(fn, {})
    pages, ptitle, cdate, txt = pdf_meta(p)
    title = over.get("title") or ptitle or prettify(fn)
    # date: manifest → pdf creation → file mtime
    if over.get("date"):
        try:
            dt = datetime.strptime(over["date"], "%Y-%m-%d")
        except Exception:
            dt = None
    else:
        dt = cdate
    if dt is None:
        dt = datetime.fromtimestamp(p.stat().st_mtime)
    category = (over.get("category") or "").strip() or "Study"
    blurb = over.get("blurb") or first_blurb(txt, title)
    tags = over.get("tags") or []
    size_kb = p.stat().st_size / 1024.0
    STUDIES.append(dict(fn=fn, title=title, dt=dt, category=category, blurb=blurb,
                        tags=tags, pages=pages, size_kb=size_kb))

# ── computed studies (ma_query / ma_screen) — HTML pages registered in query_studies.json ──
qreg = WEB / "data" / "query_studies.json"
if qreg.exists():
    try:
        for m in json.loads(qreg.read_text(encoding="utf-8")):
            if not (WEB / m.get("href", "")).exists():
                continue
            try:
                dt = datetime.strptime(m.get("date", ""), "%Y-%m-%d")
            except Exception:
                dt = datetime.now()
            STUDIES.append(dict(fn=m["href"], href=m["href"], title=m.get("title", m["href"]), dt=dt,
                                category=m.get("category", "MA-Stretch Query"), blurb=m.get("blurb", ""),
                                tags=m.get("tags", []), pages=0, size_kb=0, computed=True))
    except Exception as e:
        print(f"  query_studies.json skipped: {e}")

STUDIES.sort(key=lambda s: s["dt"], reverse=True)
cats = sorted({s["category"] for s in STUDIES})
print(f"Studies Library: {len(STUDIES)} PDF(s) across {len(cats)} categor(y/ies)")

# ── render ───────────────────────────────────────────────────────────────────
updated = _fmt_stamp()
nav = _build_research_nav_html("STUDIES", "")
hdr = _aq_chrome_header("Studies Library",
    f"Your own trading studies, in one searchable shelf · {len(STUDIES)} document(s) · drop a PDF into "
    f"<code>web/studies/</code> and it appears here on the next build · Updated {updated}")
ftr = _aq_chrome_footer("Titles, dates &amp; page-counts auto-derived from each PDF · enrich them in "
    "<code>web/studies/_manifest.json</code> (title / date / category / blurb / tags) · Not investment advice")

def sz(kb):
    return f"{kb/1024:.1f} MB" if kb >= 1024 else f"{kb:.0f} KB"

def card(s):
    tags = "".join(f'<span class="tag">{html.escape(str(t))}</span>' for t in s["tags"])
    blurb = html.escape(s["blurb"]) if s["blurb"] else '<span class="noblurb">No preview text extracted — add a blurb in the manifest.</span>'
    pages = f'{s["pages"]} pp · ' if s["pages"] else ""
    hay = html.escape((s["title"] + " " + s["category"] + " " + s["blurb"] + " " + " ".join(map(str, s["tags"]))).lower())
    computed = s.get("computed")
    href = s.get("href") if computed else ("studies/" + s["fn"])
    meta = ('<span class="file">⚡ computed live · open ↗</span>' if computed
            else f'<span class="file">📄 {pages}{sz(s["size_kb"])} · open ↗</span>')
    return (f'<a class="scard" href="{href}" target="_blank" data-cat="{html.escape(s["category"])}" data-hay="{hay}">'
            f'<div class="scat">{html.escape(s["category"])}</div>'
            f'<div class="stitle">{html.escape(s["title"])}</div>'
            f'<div class="sdate">{s["dt"].strftime("%b %-d, %Y") if os.name!="nt" else s["dt"].strftime("%b %#d, %Y")}</div>'
            f'<div class="sblurb">{blurb}</div>'
            f'<div class="smeta">{tags}{meta}</div></a>')

if STUDIES:
    chips = ('<button class="chip active" onclick="filt(this,\'\')">All ('
             + str(len(STUDIES)) + ')</button>'
             + "".join(f'<button class="chip" onclick="filt(this,\'{html.escape(c)}\')">{html.escape(c)} '
                       f'({sum(1 for s in STUDIES if s["category"]==c)})</button>' for c in cats))
    grid = '<div class="sgrid" id="grid">' + "".join(card(s) for s in STUDIES) + "</div>"
    controls = (f'<div class="ctrls"><input id="q" type="search" placeholder="🔎 Search titles, tags, text…" oninput="run()">'
                f'<div class="chips">{chips}</div></div>')
    empty = ""
else:
    controls = grid = ""
    empty = ('<div class="empty"><div class="ei">📚</div>'
             '<div class="eh">No studies uploaded yet</div>'
             '<div class="eb">Drop your study PDFs into <code>web/studies/</code> — each one appears here automatically on the next build, '
             'with its title, date and page-count read from the file. For nicer titles, categories and one-line blurbs, add an entry per file in '
             '<code>web/studies/_manifest.json</code>.</div></div>')

page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Alpha Query — Studies Library</title><style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{text-decoration:none;color:inherit}}
.wrap{{max-width:1180px;margin:0 auto;padding:16px}}
code{{background:#EFE7D6;border-radius:4px;padding:1px 5px;font-size:11.5px}}
.ctrls{{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:14px}}
#q{{flex:1;min-width:220px;font-size:13px;padding:9px 13px;border:1px solid #C8A97A;border-radius:8px;background:#fff;outline:none}}
#q:focus{{border-color:{ACCENT}}}
.chips{{display:flex;flex-wrap:wrap;gap:6px}}
.chip{{font-size:11.5px;font-weight:700;padding:6px 12px;border:1px solid #C8A97A;background:#fff;color:#7A5F45;border-radius:20px;cursor:pointer}}
.chip.active{{background:#2C1A0A;color:#F5DEB3;border-color:#2C1A0A}}
.chip:hover:not(.active){{background:#F0E6D3}}
.sgrid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}}
.scard{{display:flex;flex-direction:column;background:#fff;border:1px solid #E8D5B0;border-top:3px solid {ACCENT};border-radius:10px;padding:14px 15px;transition:box-shadow .12s,transform .12s}}
.scard:hover{{box-shadow:0 6px 18px rgba(44,26,10,.12);transform:translateY(-2px)}}
.scat{{font-size:9.5px;font-weight:800;color:{ACCENT};text-transform:uppercase;letter-spacing:.5px}}
.stitle{{font-size:14.5px;font-weight:800;color:#2C1A0A;margin:3px 0 2px;line-height:1.3}}
.sdate{{font-size:11px;color:#8B6F47;margin-bottom:7px}}
.sblurb{{font-size:11.5px;color:#5C4A38;line-height:1.55;flex:1}}
.noblurb{{color:#A89478;font-style:italic}}
.smeta{{display:flex;flex-wrap:wrap;align-items:center;gap:5px;margin-top:11px;padding-top:9px;border-top:1px solid #F0E6D3}}
.tag{{font-size:9px;font-weight:700;color:#6B563A;background:#F0E6D3;border-radius:8px;padding:2px 7px}}
.file{{margin-left:auto;font-size:10.5px;font-weight:700;color:{ACCENT}}}
.empty{{background:#fff;border:1px dashed #C8A97A;border-radius:12px;padding:40px 24px;text-align:center;margin-top:10px}}
.empty .ei{{font-size:40px}} .empty .eh{{font-size:16px;font-weight:800;margin:8px 0 6px}}
.empty .eb{{font-size:12.5px;color:#5C4A38;line-height:1.7;max-width:640px;margin:0 auto}}
.none{{grid-column:1/-1;color:#8B6F47;font-size:12px;padding:14px;text-align:center}}
</style></head><body>
{hdr}
{nav}
<div class="wrap">
  {controls}
  {grid}
  {empty}
  <div class="none" id="none" style="display:none">No studies match your search.</div>
</div>
{ftr}
<script>
let CAT='';
function filt(btn,c){{CAT=c;document.querySelectorAll('.chip').forEach(b=>b.classList.remove('active'));btn.classList.add('active');run();}}
function run(){{
  const q=(document.getElementById('q')?.value||'').toLowerCase().trim();
  let n=0;
  document.querySelectorAll('.scard').forEach(el=>{{
    const okc = !CAT || el.dataset.cat===CAT;
    const okq = !q || el.dataset.hay.indexOf(q)>=0;
    const show = okc && okq; el.style.display = show?'':'none'; if(show)n++;
  }});
  const none=document.getElementById('none'); if(none) none.style.display = n?'none':'';
}}
</script>
</body></html>"""
(WEB / "studies.html").write_text(page, encoding="utf-8")
print(f"Saved: {WEB / 'studies.html'}  ({len(page):,} bytes)")
