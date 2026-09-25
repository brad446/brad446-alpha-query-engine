"""
First Principles — the TEF thesis page (naming vs understanding).
A hand-built editorial page; uses the shared chrome. Output: web/thesis.html
"""
import sys
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer, _fmt_stamp

WEB = Path(__file__).parent / "web"
updated = _fmt_stamp()
nav = _build_research_nav_html("PORTFOLIO", "First Principles")
hdr = _aq_chrome_header("First Principles — the TEF thesis",
    "Naming is not understanding · the intellectual-honesty core beneath the Traveler's Exhaustion Fund mandate · "
    f"Updated {updated}")
ftr = _aq_chrome_footer("Traveler's Exhaustion Fund · thesis &amp; first principles · educational — not investment advice")
FILM = "https://archive.org/details/ThePleasureOfFindingThingsOut_201809"

body = f"""
<div class="paper">
  <div class="kick">First Principles · the TEF thesis</div>
  <h1 class="hl">Naming Is Not Understanding</h1>

  <blockquote class="epi">"You can know the name of every pattern in the market and understand nothing about why a single one
  works. It is the whole difference between an edge and a story you tell yourself."
  <cite>— after Richard Feynman</cite></blockquote>

  <p>At the board it's simple. Feynman's obsession was the gap between <b>naming</b> a thing and <b>understanding</b> it.
  You can memorize the word for why a stock moved &mdash; <i>"momentum," "mean reversion"</i> &mdash; and still know nothing
  about whether it will happen again. Real understanding means you can say <b>why, from the mechanism up</b>, and name
  <b>what would break it</b>. Everything else is a label pasted over ignorance. That is the whole "edge," minus the marketing.</p>

  <p>Feynman's rule was that <b>the first principle is that you must not fool yourself &mdash; and you are the easiest
  person to fool.</b> Same point as the casino piece: the market is a machine for handing you convincing stories, and the
  only defense is refusing to believe one you cannot explain.</p>

  <div class="tie">
    <div class="tieh">How this <i>is</i> the mandate</div>
    <p>The Traveler's Exhaustion Fund fades behavioral exhaustion &mdash; but only where the <b>mechanism</b> is nameable:
    a crowded trade running out of marginal buyers, a ratio-spread dislocation reverting, stress transmitting across assets.
    Every trade on the platform is gated the same way: <b>can we say why the edge exists, and what would kill it?</b>
    That is why the studies lead with base rates and honest caveats, why momentum only earns a seat when its own forward
    data clears the bar (the Soybean rule), and why the stat that matters is the one that survives &mdash; not the label
    that sounds good. <b>"I named it but I don't understand it" is the sentence we say out loud before we size anything.</b></p>
  </div>

  <div class="film">
    <div class="filmk">Watch it tonight &mdash; free</div>
    <div class="filmt">Richard Feynman &middot; <i>The Pleasure of Finding Things Out</i></div>
    <div class="filmd">BBC <i>Horizon</i>, 1981 (dir. Christopher Sykes). A Nobel laureate teaching you how to actually think &mdash;
    recorded by the BBC and free ever since. It's where he tells the bird story: his father taught him that knowing a bird's name
    in every language tells you <b>nothing</b> about the bird. The whole thesis in one childhood lesson.</div>
    <a class="filmb" href="{FILM}" target="_blank" rel="noopener">▶ Watch on the Internet Archive</a>
  </div>

  <p class="close">The film is free and anyone can watch it tonight. What nobody can give you is the discipline to admit
  <b>"I named it but I don't understand it"</b> before you put money on it. That honesty is the edge &mdash; and it is the
  rarest thing there is.</p>
</div>
"""

html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Alpha Query — First Principles</title><style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,Segoe UI,sans-serif;background:#F7F3EC;color:#241A0C;font-size:16px;line-height:1.72}}
a{{color:#0052CC;text-decoration:none}}
.paper{{max-width:720px;margin:0 auto;padding:34px 22px 56px}}
.kick{{font-size:12px;font-weight:800;letter-spacing:1.6px;text-transform:uppercase;color:#B26A00}}
.hl{{font-size:40px;line-height:1.12;font-weight:800;letter-spacing:-.6px;margin:8px 0 20px;color:#1A1508;
     font-family:Georgia,"Times New Roman",serif}}
.epi{{border-left:4px solid #B26A00;background:#FBF3E6;padding:16px 22px;margin:6px 0 24px;border-radius:0 8px 8px 0;
      font-size:20px;line-height:1.5;font-style:italic;color:#3A2E1A;font-family:Georgia,serif}}
.epi cite{{display:block;font-size:13px;font-style:normal;color:#8B6F47;margin-top:8px;font-family:Inter,sans-serif;font-weight:700}}
.paper p{{margin:0 0 18px}}
.tie{{background:#2C1A0A;color:#F0E3CE;border-radius:12px;padding:20px 24px;margin:26px 0}}
.tie .tieh{{font-size:13px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;color:#D9A64E;margin-bottom:8px}}
.tie p{{margin:0;font-size:15px;line-height:1.7;color:#EBDDC6}} .tie b{{color:#fff}}
.film{{border:1px solid #E6D6B4;background:#fff;border-top:4px solid #B26A00;border-radius:12px;padding:20px 24px;margin:26px 0}}
.filmk{{font-size:11px;font-weight:800;letter-spacing:1px;text-transform:uppercase;color:#B26A00}}
.filmt{{font-size:20px;font-weight:800;margin:4px 0 6px;font-family:Georgia,serif}}
.filmd{{font-size:14px;color:#4A3E28;line-height:1.65;margin-bottom:14px}}
.filmb{{display:inline-block;background:#2C1A0A;color:#F5DEB3;font-weight:700;font-size:14px;padding:11px 20px;border-radius:8px}}
.filmb:hover{{background:#43290f;text-decoration:none}}
.close{{font-size:18px;line-height:1.65;color:#241A0C;border-top:1px solid #E6DDCB;padding-top:22px;margin-top:28px}}
@media(max-width:560px){{.hl{{font-size:30px}}}}
</style></head><body>
{hdr}
{nav}
{body}
{ftr}
</body></html>"""
(WEB / "thesis.html").write_text(html, encoding="utf-8")
print(f"Saved: {WEB / 'thesis.html'}  ({len(html):,} bytes)")
