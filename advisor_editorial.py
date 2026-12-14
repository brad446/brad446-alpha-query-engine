"""Daily Note editorials. No page writes until publish_articles is called.

A note is a folder under editorials/<ID>/ with note.md (front matter + body),
the PDF named in that front matter, and the exhibit images the body references.
advisor.py calls load_editorials and publish_articles. See editorials/README.md.
"""
from __future__ import annotations

import html
import re
import shutil
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EDITORIALS = ROOT / "editorials"

_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,80}$")
_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_BLOCK = re.compile(
    r"(?s)<(figure|div|table|blockquote|ul|ol|dl|section|p)\b[^>]*>.*?</\1>"
)
_SRC = re.compile(r"""src=(["'])([^"']+)\1""")
_WORDS_PER_MIN = 220


class EditorialError(ValueError):
    pass


@dataclass(frozen=True)
class Editorial:
    id: str
    date: str
    title: str
    deck: str
    series: str
    pdf: str | None
    minutes: int
    body_html: str
    folder: Path
    images: tuple[str, ...]

    @property
    def date_long(self) -> str:
        y, m, d = (int(p) for p in self.date.split("-"))
        return f"{_MONTHS[m - 1]} {d}, {y}"

    @property
    def filename(self) -> str:
        return f"advisor_ed_{self.id.lower()}.html"

    @property
    def href(self) -> str:
        return self.filename


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def load_editorials(root: Path | None = None) -> list[Editorial]:
    """Newest first. An empty folder is an empty list, not an error."""
    folder = Path(root) if root is not None else EDITORIALS
    if not folder.is_dir():
        return []
    notes = []
    seen = set()
    for child in sorted(p for p in folder.iterdir() if p.is_dir() and not p.name.startswith(".")):
        note_path = child / "note.md"
        if not note_path.is_file():
            extras = [p.name for p in child.iterdir() if p.name != "README.md"]
            if extras:
                raise EditorialError(f"{child.name}: add note.md (found {', '.join(extras[:4])})")
            continue
        note = _parse(note_path)
        if note.id in seen:
            raise EditorialError(f"duplicate editorial id {note.id}")
        seen.add(note.id)
        notes.append(note)
    notes.sort(key=lambda n: (n.date, n.id), reverse=True)
    return notes


def article_body(note: Editorial) -> str:
    pdf = ""
    if note.pdf:
        href = f"editorials/{note.id}/{note.pdf}"
        pdf = f'<a class="pdfbtn" href="{esc(href)}">Download PDF</a>'
    body = _rewrite_images(note.body_html, note)
    return f"""<article class="ed">
<p class="edback"><a href="advisor_daily.html">Daily Note</a></p>
<header class="edmast">
  <span>AlphaQuery Intelligence · {esc(note.series)}</span>
  <span>{esc(note.id)} · {esc(note.date_long)}</span>
</header>
<h1>{esc(note.title)}</h1>
<p class="deck">{esc(note.deck)}</p>
<p class="edtools"><span>{note.minutes} min read</span>{pdf}</p>
{body}
</article>"""


def daily_page_body(notes: list[Editorial]) -> str:
    if not notes:
        library = (
            '<div class="dnempty"><b>The next note publishes with the morning research.</b><br>'
            "When an editorial is on file it shows here, newest first. Nothing is on file yet.</div>"
        )
        sub = ("Notes appear here after an editorial is added and the morning research build publishes it. "
               "Nothing is on file yet.")
    else:
        cards = []
        for n in notes:
            cards.append(
                f'<a class="edix" href="{esc(n.href)}">'
                f'<div class="edixm">{esc(n.date_long)} · {esc(n.id)} · {n.minutes} min read</div>'
                f"<h3>{esc(n.title)}</h3>"
                f"<p>{esc(n.deck)}</p>"
                f'<span class="edixgo">Read the note →</span></a>'
            )
        library = '<div class="edlist">' + "".join(cards) + "</div>"
        sub = ("The morning editorial, newest first. Each note is the piece as written, "
               "with its exhibits and the PDF.")
    return f"""<div class="sec" style="margin-top:8px">
  <div class="kick">AlphaQuery Intelligence · Editorial</div>
  <h2 style="margin-top:4px">The Daily Note</h2>
  <div class="sub">{sub}</div>
</div>
{library}
<div class="discl">Educational market commentary — <b>not investment advice</b>, not a recommendation, and not an offer to buy or sell any security.</div>
"""


def home_card(notes: list[Editorial]) -> str:
    """The latest note, for the advisor home. Empty when nothing is on file."""
    if not notes:
        return ""
    n = notes[0]
    return (
        '<div class="sec" style="margin-top:28px">'
        f'<div class="kick">Daily Note · {esc(n.date_long)} · {esc(n.id)} · {n.minutes} min read</div>'
        f'<h2 style="margin-top:4px">{esc(n.title)}</h2>'
        f'<p class="sub">{esc(n.deck)}</p>'
        f'<a class="cta" href="{esc(n.href)}">Read the note</a>'
        "</div>"
    )


def jump_card(notes: list[Editorial]) -> str:
    if not notes:
        return ""
    n = notes[0]
    return (
        '<a class="step" href="advisor_daily.html" style="text-decoration:none;color:inherit">'
        "<h4>Daily Note →</h4>"
        f"<p>{esc(n.title)}</p></a>"
    )


def publish_articles(web: Path, chrome, notes: list[Editorial] | None = None) -> list[Editorial]:
    """Write one article page per note and copy its PDF and exhibit images under web/."""
    notes = load_editorials() if notes is None else notes
    web = Path(web)
    for note in notes:
        dest = web / "editorials" / note.id
        dest.mkdir(parents=True, exist_ok=True)
        for name in note.images:
            shutil.copy2(note.folder / name, dest / name)
        if note.pdf:
            shutil.copy2(note.folder / note.pdf, dest / note.pdf)
        page = chrome("daily", f"{note.title} — The Daily Note", article_body(note))
        page = page.replace("</head>", EDITORIAL_CSS + "</head>", 1)
        (web / note.filename).write_text(page, encoding="utf-8", newline="\n")
    return notes


def _parse(path: Path) -> Editorial:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
    if not text.startswith("---\n"):
        raise EditorialError(f"{path.parent.name}: note.md must start with --- front matter")
    end = text.find("\n---\n", 4)
    if end < 0:
        raise EditorialError(f"{path.parent.name}: front matter is missing its closing ---")
    meta = _front_matter(text[4:end], path.parent.name)
    body = text[end + 5:].strip()
    note_id = meta["id"]
    if path.parent.name != note_id:
        raise EditorialError(f"{path.parent.name}: folder name must match id {note_id}")
    if not _ID.match(note_id) or ".." in note_id:
        raise EditorialError(f"{note_id}: id must be letters, numbers, dots, or hyphens")
    y, m, d = _date_parts(meta["date"], note_id)
    date(y, m, d)
    title = meta["title"].strip()
    deck = meta["deck"].strip()
    if not title or not deck:
        raise EditorialError(f"{note_id}: title and deck are required")
    if "<" in title or "<" in deck:
        raise EditorialError(f"{note_id}: title and deck are plain text")
    series = (meta.get("series") or "Editorial").strip() or "Editorial"
    pdf = (meta.get("pdf") or "").strip() or None
    if pdf and (Path(pdf).name != pdf or pdf.startswith(".")):
        raise EditorialError(f"{note_id}: pdf must be a file name in the note folder")
    if pdf and not (path.parent / pdf).is_file():
        raise EditorialError(f"{note_id}: missing {pdf}")
    fmt = (meta.get("format") or "markdown").strip().lower()
    if fmt == "html":
        body_html = body
    elif fmt == "markdown":
        body_html = markdown_to_html(body)
    else:
        raise EditorialError(f"{note_id}: format must be markdown or html")
    images = _images(body_html, note_id)
    for name in images:
        if not (path.parent / name).is_file():
            raise EditorialError(f"{note_id}: missing exhibit image {name}")
    minutes = _minutes(meta.get("minutes"), title, deck, body_html, note_id)
    return Editorial(
        id=note_id, date=meta["date"], title=title, deck=deck, series=series, pdf=pdf,
        minutes=minutes, body_html=body_html, folder=path.parent, images=images,
    )


def _front_matter(raw: str, folder: str) -> dict[str, str]:
    meta = {}
    for line in raw.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            raise EditorialError(f"{folder}: bad front-matter line {line!r}")
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        meta[key] = val
    for key in ("id", "date", "title", "deck"):
        if not meta.get(key):
            raise EditorialError(f"{folder}: front matter needs {key}")
    return meta


def _date_parts(value: str, note_id: str) -> tuple[int, int, int]:
    m = _DATE.match(value or "")
    if not m:
        raise EditorialError(f"{note_id}: date must be YYYY-MM-DD")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def _images(body_html: str, note_id: str) -> tuple[str, ...]:
    found = []
    for m in _SRC.finditer(body_html):
        src = m.group(2).strip()
        if re.match(r"^(https?:|data:|/)", src):
            continue
        name = Path(src).name
        if name != src or name.startswith(".") or ".." in src:
            raise EditorialError(f"{note_id}: image {src} must be a file name next to note.md")
        if name not in found:
            found.append(name)
    return tuple(found)


def _minutes(override, title, deck, body_html, note_id: str) -> int:
    if override:
        try:
            n = int(override)
        except ValueError as e:
            raise EditorialError(f"{note_id}: minutes must be a whole number") from e
        if n < 1:
            raise EditorialError(f"{note_id}: minutes must be at least 1")
        return n
    text = title + " " + deck + " " + re.sub(r"<[^>]+>", " ", body_html)
    words = [w for w in re.split(r"\s+", text) if w]
    return max(1, int(round(len(words) / _WORDS_PER_MIN)))


def _rewrite_images(body_html: str, note: Editorial) -> str:
    def repl(m):
        src = m.group(2).strip()
        if re.match(r"^(https?:|data:|/|editorials/)", src):
            return m.group(0)
        return f"src={m.group(1)}editorials/{note.id}/{src}{m.group(1)}"
    return _SRC.sub(repl, body_html)


def markdown_to_html(src: str) -> str:
    """Paragraphs, headings, bold, italic, lists, and raw HTML blocks."""
    src = src.replace("\r\n", "\n").strip()
    slots = []

    def hold(m):
        slots.append(m.group(0))
        return f"\n\n@@RAW{len(slots) - 1}@@\n\n"

    src = _BLOCK.sub(hold, src)
    out = []
    for block in re.split(r"\n\s*\n", src.strip()):
        b = block.strip()
        if not b:
            continue
        if "@@RAW" in b:
            for part in re.split(r"(@@RAW\d+@@)", b):
                part = part.strip()
                if not part:
                    continue
                m = re.fullmatch(r"@@RAW(\d+)@@", part)
                if m:
                    out.append(slots[int(m.group(1))])
                else:
                    out.append(_md_block(part))
            continue
        out.append(_md_block(b))
    return "\n".join(out)


def _md_block(b: str) -> str:
    if b.lstrip().startswith("<"):
        return b
    lines = b.split("\n")
    if lines[0].startswith("### "):
        return f"<h3>{_inline(lines[0][4:])}</h3>"
    if lines[0].startswith("## "):
        return f"<h2>{_inline(lines[0][3:])}</h2>"
    if lines[0].startswith("# "):
        return f"<h1>{_inline(lines[0][2:])}</h1>"
    if all(line.lstrip().startswith("- ") for line in lines):
        items = "".join(f"<li>{_inline(line.lstrip()[2:])}</li>" for line in lines)
        return f"<ul>{items}</ul>"
    return "<p>" + "<br>\n".join(_inline(line) for line in lines) + "</p>"


def _inline(s: str) -> str:
    s = html.escape(s, quote=True)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<!\*)\*(.+?)\*(?!\*)", r"<i>\1</i>", s)
    s = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r'<img src="\2" alt="\1">', s)
    return s


EDITORIAL_CSS = """<style>
.ed{max-width:42rem;margin:8px auto 0;color:#1D2230}
.ed p,.ed li{font-family:"Palatino Linotype",Palatino,"Iowan Old Style",Georgia,"Liberation Serif","DejaVu Serif",serif}
.edback{font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:12px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;margin:0 0 14px}
.edback a{color:#B8935A;text-decoration:none}
.edback a:hover{text-decoration:underline}
.edmast{display:flex;justify-content:space-between;gap:16px;align-items:baseline;border-top:1px solid #0E2340;border-bottom:2px solid #0E2340;padding:10px 0;font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:11.5px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:#0E2340}
.ed h1{font-family:"Palatino Linotype",Palatino,Georgia,"Liberation Serif","DejaVu Serif",serif;font-size:40px;line-height:1.12;font-weight:800;letter-spacing:-.3px;color:#14213D;margin:18px 0 12px}
.deck{font-family:"Palatino Linotype",Palatino,Georgia,"Liberation Serif","DejaVu Serif",serif;font-size:18.5px;line-height:1.45;font-style:italic;color:#4A5060;margin:0 0 14px}
.edtools{display:flex;align-items:center;gap:14px;flex-wrap:wrap;font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:13px;color:#6A5F4A;margin:0 0 22px}
.scqa{background:#F4F0E6;border-left:3px solid #B8935A;border-radius:0 10px 10px 0;padding:14px 16px 4px;margin:0 0 22px}
.scqa p{font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:15px;line-height:1.55;margin:0 0 10px;color:#14213D}
.scqa b{letter-spacing:.04em;font-size:12.5px}
.ed > p:not(.deck):not(.edtools):not(.src):not(.pull):not(.ednote),.ed li{font-size:17.5px;line-height:1.65;margin:0 0 14px}
.ed h2{font-family:"Palatino Linotype",Palatino,Georgia,"DejaVu Serif",serif;font-size:26px;line-height:1.25;color:#14213D;margin:28px 0 10px;font-weight:800}
.ed ul{margin:0 0 16px;padding:0 0 0 1.2em}
.ed li{margin:0 0 10px}
.ed figure{margin:8px 0 4px}
.ed figcaption{margin:0 0 8px}
.ed figcaption b{display:block;font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:15.5px;color:#14213D;margin-bottom:3px}
.ed .cap{display:block;font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:14.5px;line-height:1.45;color:#4A5060}
.ed figure img{width:100%;height:auto;display:block;background:#fff;border:1px solid #E6DDCB;border-radius:8px}
.ed .src{font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:12.5px;line-height:1.55;color:#7A7F8A;margin:8px 0 20px}
.ed .pull{font-size:22px;line-height:1.4;font-style:italic;color:#A23B2A;margin:20px 0 8px}
.edwrap{margin:8px 0 18px}
.ed table{width:100%;border-collapse:collapse;font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:14.5px;line-height:1.45}
.ed th{background:#0E2340;color:#fff;text-align:left;font-weight:700;padding:10px 12px}
.ed td{padding:12px;border-bottom:1px solid #E6DDCB;vertical-align:top;background:#fff}
.ed td b{color:#0E2340}
.ed .pathnote{display:block;color:#4A5060;font-weight:500;margin-top:3px}
.ednote{font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:12.5px;line-height:1.55;color:#7A7F8A;border-top:1px solid #E6DDCB;margin-top:28px;padding-top:12px}
.edlist{display:flex;flex-direction:column;gap:12px}
.edix{display:block;background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:16px 18px;color:inherit;text-decoration:none}
.edix:hover{border-color:#B8935A;text-decoration:none}
.edixm{font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:12px;font-weight:800;letter-spacing:.04em;text-transform:uppercase;color:#B8935A}
.edix h3{font-size:20px;line-height:1.25;margin:6px 0;color:#0E2340}
.edix p{font-size:15px;color:#4A4030;margin:0;line-height:1.5}
.edixgo{display:inline-block;margin-top:10px;font-weight:800;font-size:13.5px;color:#0E2340}
.dnempty{background:#fff;border:1px dashed #C8A97A;border-radius:14px;padding:30px 24px;text-align:center;color:#5C4A38;font-size:14px;line-height:1.8}
@media(max-width:700px){
  .ed h1{font-size:30px}
  .edmast{flex-direction:column;gap:4px}
  .deck{font-size:16.5px}
  .ed .pull{font-size:18.5px}
  .ed table,.ed thead,.ed tbody,.ed tr,.ed th,.ed td{display:block;width:100%}
  .ed thead{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
  .ed tr{border:1px solid #E6DDCB;border-radius:10px;margin:0 0 12px;overflow:hidden}
  .ed td{border-bottom:1px solid #F0E9DB}
  .ed td:first-child{background:#0E2340;color:#fff}
  .ed td:first-child b{color:#fff}
  .ed td:first-child .pathnote{color:#E4D2B0}
  .ed td:nth-child(2)::before{content:"What it looks like";display:block;font-size:11px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:#B8935A;margin-bottom:4px}
  .ed td:nth-child(3)::before{content:"What you'd see first";display:block;font-size:11px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:#B8935A;margin-bottom:4px}
}
</style>"""
