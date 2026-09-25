import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import _aq_chrome_header, _build_research_nav_html, _aq_chrome_footer, _fmt_stamp
WEB = Path(__file__).parent / "web"
# (wrapper, note, title, subtitle, nav_label)
NOTES = [
    ("methodology_long_bias.html", "methodology_long_bias_note.html", "Why the Book Leans Long",
     "Methodology note \u00b7 why the idea engine surfaces far more buys than sells", "Why the Book Leans Long"),
    ("methodology_edge_filter.html", "methodology_edge_filter_note.html", "Before & After the Edge Filter",
     "Methodology note \u00b7 what changed when the boards moved to edge-over-base ranking", "Before & After the Edge Filter"),
]
for wrapper, note, title, sub, label in NOTES:
    body = ('<div style="max-width:820px;margin:0 auto;padding:6px 12px 44px">'
            f'<iframe id="mnote" src="{note}" title="{title}" scrolling="no" '
            'style="width:100%;border:1px solid #e6ddcb;border-radius:12px;background:#faf8f2;display:block;min-height:1500px"></iframe></div>'
            '<script>(function(){var f=document.getElementById("mnote");function fit(){try{var h=f.contentWindow.document.body.scrollHeight;if(h)f.style.height=(h+40)+"px";}catch(e){}}'
            'f.addEventListener("load",function(){fit();[200,700,1600].forEach(function(t){setTimeout(fit,t);});});window.addEventListener("resize",fit);})();</script>')
    page = ("<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{title} \u00b7 Alpha Query</title></head><body>"
            + _aq_chrome_header(title, sub + " \u00b7 " + _fmt_stamp())
            + _build_research_nav_html("RESEARCH NOTES", label)
            + body + _aq_chrome_footer("Methodology note \u00b7 scanner audit") + "</body></html>")
    (WEB / wrapper).write_text(page, encoding="utf-8")
    print("wrote web/" + wrapper)
