"""pdf_kit.py - shared look for AlphaQuery delivery PDFs (reportlab + matplotlib): DejaVu fonts (full glyphs: − ≥ × →), the ink/teal
palette, paragraph styles, tables, KPI tiles, chart embedding, cover + running footer. Used by lev_backtest.py; matches risk_report_pdf.py."""
import io
from pathlib import Path
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mt
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.fonts import addMapping
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, Table, TableStyle

FD = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
for nm, fn in (("DV", "DejaVuSans.ttf"), ("DVB", "DejaVuSans-Bold.ttf"), ("DVI", "DejaVuSans-Oblique.ttf"), ("DVS", "DejaVuSerif.ttf"), ("DVSB", "DejaVuSerif-Bold.ttf")):
    pdfmetrics.registerFont(TTFont(nm, str(FD / fn)))
addMapping("DV", 0, 0, "DV"); addMapping("DV", 1, 0, "DVB"); addMapping("DV", 0, 1, "DVI"); addMapping("DV", 1, 1, "DVB")

INK, MUTE, RULE, PAPER = "#18222f", "#5b6675", "#d5dbe2", "#f4f6f8"
TEAL, GOLD, RED, GREEN, SLATE, PLUM = "#1f6f86", "#b07d2b", "#b0473c", "#2e7d4f", "#8a95a3", "#6b4f8f"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8.5, "axes.edgecolor": RULE, "axes.labelcolor": MUTE, "xtick.color": MUTE,
                     "ytick.color": MUTE, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": "#e9edf1",
                     "grid.linewidth": .7, "axes.titleweight": "bold", "axes.titlesize": 9.5, "axes.titlecolor": INK, "legend.frameon": False})
MONEY = mt.FuncFormatter(lambda v, _: (f"${v/1e6:.2f}M" if abs(v) >= 1e6 else f"${v/1e3:.0f}k"))
PCT = mt.FuncFormatter(lambda v, _: f"{v:.0f}%")

ss = {"h1": ParagraphStyle("h1", fontName="DVSB", fontSize=17, leading=21, textColor=colors.HexColor(INK), spaceBefore=2, spaceAfter=8),
      "h2": ParagraphStyle("h2", fontName="DVSB", fontSize=11.5, leading=15, textColor=colors.HexColor(INK), spaceBefore=10, spaceAfter=4),
      "kick": ParagraphStyle("kick", fontName="DVB", fontSize=7.5, leading=10, textColor=colors.HexColor(TEAL), spaceAfter=2),
      "b": ParagraphStyle("b", fontName="DV", fontSize=9.2, leading=13.4, textColor=colors.HexColor(INK), spaceAfter=5),
      "s": ParagraphStyle("s", fontName="DV", fontSize=7.6, leading=10.4, textColor=colors.HexColor(MUTE), spaceAfter=4),
      "li": ParagraphStyle("li", fontName="DV", fontSize=9.2, leading=13.2, textColor=colors.HexColor(INK), leftIndent=12, bulletIndent=2, spaceAfter=3),
      "cell": ParagraphStyle("cell", fontName="DV", fontSize=7.8, leading=10, textColor=colors.HexColor(INK)),
      "cellb": ParagraphStyle("cellb", fontName="DVB", fontSize=7.8, leading=10, textColor=colors.HexColor(INK)),
      "call": ParagraphStyle("call", fontName="DVS", fontSize=10.5, leading=15, textColor=colors.HexColor(INK), leftIndent=10, borderPadding=(6, 8, 6, 8),
                             backColor=colors.HexColor(PAPER), spaceBefore=4, spaceAfter=8)}
def Pp(t, s="b"): return Paragraph(t, ss[s])
def bullets(items): return [Paragraph(t, ss["li"], bulletText="•") for t in items]
def m(v, d=0): return ("+" if v > 0 else "−" if v < 0 else "") + "$" + f"{abs(v):,.{d}f}"
def mk(v): return ("+" if v > 0 else "−" if v < 0 else "") + (f"${abs(v)/1e6:.2f}M" if abs(v) >= 1e6 else f"${abs(v)/1e3:,.0f}k")
def pc(v, d=1): return ("+" if v > 0 else "−" if v < 0 else "") + f"{abs(v):.{d}f}%"

def table(rows, widths, head=True, zebra=True, bold_last=False):
    esc = lambda x: str(x).replace("&", "&amp;") if "<" not in str(x) else str(x)
    data = [[(Paragraph(esc(c), ss["cellb" if ((head and i == 0) or (bold_last and i == len(rows) - 1)) else "cell"]) if not isinstance(c, Paragraph) else c)
             for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=[w * inch for w in widths], repeatRows=1 if head else 0)
    sty = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
           ("LINEBELOW", (0, -1), (-1, -1), .5, colors.HexColor(RULE))]
    if head: sty.append(("LINEBELOW", (0, 0), (-1, 0), .8, colors.HexColor(INK)))
    if zebra: sty += [("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f7f9fa")) for i in range(2 if head else 1, len(rows), 2)]
    t.setStyle(TableStyle(sty)); return t

def kpis(items, width=7.0):
    lab = ParagraphStyle("kl", fontName="DVB", fontSize=6.8, leading=9, textColor=colors.HexColor(MUTE))
    sub = ParagraphStyle("ks", fontName="DV", fontSize=6.8, leading=9, textColor=colors.HexColor(MUTE))
    val = ParagraphStyle("kv", fontName="DVSB", fontSize=16, leading=20)
    cells = [[[Paragraph(a.upper(), lab), Paragraph(f'<font color="{c}">{b}</font>', val), Paragraph(d, sub)] for a, b, d, c in items]]
    t = Table(cells, colWidths=[width / len(items) * inch] * len(items))
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(PAPER)), ("LINEAFTER", (0, 0), (-2, 0), .6, colors.white),
                           ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
    return t

def fig_img(fig, w=7.0):
    buf = io.BytesIO(); fig.savefig(buf, format="png", dpi=200, bbox_inches="tight"); plt.close(fig); buf.seek(0)
    im = Image(buf); r = im.imageHeight / im.imageWidth; im.drawWidth = w * inch; im.drawHeight = w * inch * r; return im

def side_by_side(a, b):
    return Table([[a, b]], colWidths=[3.5 * inch, 3.5 * inch], style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)])

def footer(text):
    def on_page(c, doc):
        c.saveState(); c.setFont("DV", 7); c.setFillColor(colors.HexColor(MUTE)); c.drawString(.75 * inch, .5 * inch, text)
        c.setFont("DVB", 7.5); c.drawRightString(7.75 * inch, .5 * inch, f"{doc.page}")
        c.setStrokeColor(colors.HexColor(RULE)); c.setLineWidth(.5); c.line(.75 * inch, .65 * inch, 7.75 * inch, .65 * inch); c.restoreState()
    return on_page

def cover(kicker, title, subtitle, tagline, lines, fine):
    def on_cover(c, doc):
        c.saveState(); c.setFillColor(colors.HexColor(INK)); c.rect(0, 0, 8.5 * inch, 11 * inch, fill=1, stroke=0)
        c.setFillColor(colors.HexColor(TEAL)); c.rect(0, 7.1 * inch, 8.5 * inch, .06 * inch, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#9fb3c4")); c.setFont("DVB", 9); c.drawString(.9 * inch, 9.6 * inch, kicker)
        c.setFillColor(colors.white); c.setFont("DVSB", 30); c.drawString(.9 * inch, 8.55 * inch, title)
        c.setFont("DVS", 21); c.drawString(.9 * inch, 8.05 * inch, subtitle)
        c.setFont("DV", 11); c.setFillColor(colors.HexColor("#c9d6e2")); c.drawString(.9 * inch, 7.45 * inch, tagline)
        c.setFont("DV", 9.5); y = 6.5 * inch
        for ln in lines: c.drawString(.9 * inch, y, ln); y -= .26 * inch
        c.setFillColor(colors.HexColor("#9fb3c4")); c.setFont("DV", 7.5); y = 1.15 * inch
        for ln in fine: c.drawString(.9 * inch, y, ln); y -= .2 * inch
        c.restoreState()
    return on_cover
