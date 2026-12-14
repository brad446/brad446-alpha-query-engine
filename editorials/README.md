# Daily Note

The advisor Daily Note is this folder. It is not filled from the dashboard, and it is not the in-browser recorder.

`python advisor.py` (the morning research build) reads every `editorials/<ID>/` and publishes:

- `advisor_daily.html` — the index, newest first (title, deck, date, ID, read time)
- one article page per note, `advisor_ed_<id>.html`
- that note's PDF and exhibit images, under `web/editorials/<ID>/`

The latest note is also the card at the top of the advisor home page. With no note on file, Daily Note stays off the nav and the page says nothing is on file.

Articles are ordinary advisor pages: public, with a firm's branding when that firm is signed in. They are not on the desk login. `advisor_record.html` stays desk-only and is not linked from the note.

## Add the next one

1. Make a folder whose name is the ID, for example `editorials/AQI-ED-2026-NEXT-01/`.
2. Add `note.md`. The front matter is required. The body is markdown, or HTML if you set `format: html`.
3. Put the PDF in that folder and name it in `pdf:`. Editorial PDFs are tracked; the repo's other `*.pdf` files stay ignored.
4. Put exhibit images in that folder. In the body, use `<img src="exhibit-1.png">` (the file name only, next to `note.md`). Keep the source line under each exhibit as `<p class="src">`.
5. Run `python advisor.py`. The research deploy publishes the pages. This repo's harness does not deploy.

```yaml
---
id: AQI-ED-2026-NEXT-01
date: 2026-12-20
title: "The headline, as plain text."
deck: "The one or two sentences under the headline."
series: Editorial
pdf: AQI-ED-2026-NEXT-01.pdf
# format: html
# minutes: 6
---
```

`id` must match the folder name. `date` is `YYYY-MM-DD`. `title` and `deck` are plain text. `series` defaults to Editorial. `minutes` is optional; otherwise the read time is the word count divided by 220.

Markdown understands paragraphs, `#` / `##` / `###` headings, `**bold**`, `*italic*`, lines that start with `- `, and a raw HTML block (`figure`, `div`, `table`, `blockquote`, `ul`, `ol`, `p`). Use HTML when the piece has a Situation box, exhibits, or a table. `format: html` means the whole body is HTML.

A Situation box, an exhibit, a pull quote, and the closing line:

```html
<div class="scqa">
<p><b>SITUATION</b> The setup, in a sentence.</p>
<p><b>COMPLICATION</b> What makes it harder.</p>
<p><b>QUESTION</b> The question the note answers.</p>
<p><b>ANSWER</b> The answer, in a sentence.</p>
</div>

<figure>
<img src="exhibit-1.png" alt="Exhibit 1. What the chart shows.">
<figcaption><b>Exhibit 1 · Title</b><span class="cap">The sentence under the title.</span></figcaption>
</figure>
<p class="src">Sources: where the figures came from, including the ranges as printed (4.00–4.25%, not a hyphen).</p>

<p class="pull">The line you want set apart.</p>

<p class="ednote">AlphaQuery Intelligence · AQI-ED-2026-NEXT-01 · For informational and educational purposes only; not investment advice.</p>
```

Copy the chart images out of the PDF (pdfimages or a crop). Do not redraw them. En dashes in ranges (`4.00–4.25%`, `2004–06`, `1914–1941`, `2026–27`) are easy to lose when text is copied out of a PDF; check the PDF and put the dash back.

The first note, `AQI-ED-2026-BRAK-01`, is the pattern.
