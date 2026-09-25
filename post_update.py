"""
Desk Updates — post a broadcast to the site.

    python post_update.py "Fed cuts 25bps; risk assets ripping"
    python post_update.py "SMH gapping on earnings" --tag Earnings
    python post_update.py --build-only          # just (re)build the feed page
    python post_update.py --list                # show recent posts
    python post_update.py --remove <id>         # pull a post

Appends to web/data/updates.json, rebuilds web/updates.html (the feed), and
deploys to Cloudflare so the "📣 DESK" ticker updates site-wide. Add --no-deploy
to stage without publishing.
"""
import sys, json, html, subprocess
from pathlib import Path
import pandas as pd
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp)

WEB = Path(__file__).parent / "web"
UPD = WEB / "data" / "updates.json"
WRANGLER = r"C:\Users\bsul\AppData\Roaming\npm\wrangler.cmd"
TAG_COL = {"News": "#2D6A9F", "Earnings": "#6554C0", "Macro": "#B26A00",
           "Trade": "#1B7A43", "Risk": "#B22222", "Note": "#8B6F47"}


def load():
    if UPD.exists():
        try:
            return json.loads(UPD.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"updates": []}


def save(data):
    (WEB / "data").mkdir(parents=True, exist_ok=True)
    UPD.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def build_feed(data):
    ups = data.get("updates", [])
    nav = _build_research_nav_html("UPDATES", "")
    hdr = _aq_chrome_header("Desk Updates",
        f"Running log of market events &amp; desk notes — the source behind the 📣 DESK ticker · {len(ups)} posts · Updated {data.get('updated','')}")
    ftr = _aq_chrome_footer("Personal desk notes &amp; market observations · not investment advice · newest first")
    if ups:
        items = ""
        for u in ups:
            tag = u.get("tag", "Note"); col = TAG_COL.get(tag, "#8B6F47")
            items += (f'<div class="upd"><div class="uphead"><span class="uptag" style="background:{col}">{html.escape(tag)}</span>'
                      f'<span class="upmeta">{html.escape(u.get("disp",""))}</span></div>'
                      f'<div class="uptext">{html.escape(u.get("text",""))}</div></div>')
        body = f'<div class="feed">{items}</div>'
    else:
        body = '<div class="empty">No desk updates yet. Post one with <code>python post_update.py "your update"</code>.</div>'
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Alpha Query — Desk Updates</title><style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:14px}}
code{{background:#EFE7D6;border-radius:4px;padding:1px 6px;font-size:12px}}
.wrap{{max-width:760px;margin:0 auto;padding:20px 18px 40px}}
.feed{{display:flex;flex-direction:column;gap:12px}}
.upd{{background:#fff;border:1px solid #E8D5B0;border-left:4px solid #C8A97A;border-radius:10px;padding:13px 16px}}
.uphead{{display:flex;align-items:center;gap:10px;margin-bottom:6px}}
.uptag{{color:#fff;font-size:9.5px;font-weight:800;letter-spacing:.4px;text-transform:uppercase;padding:2px 8px;border-radius:10px}}
.upmeta{{font-size:11.5px;color:#8B6F47}}
.uptext{{font-size:14.5px;line-height:1.55;color:#2C1A0A}}
.empty{{background:#fff;border:1px dashed #C8A97A;border-radius:10px;padding:30px;text-align:center;color:#8B6F47}}
</style></head><body>
{hdr}
{nav}
<div class="wrap">{body}</div>
{ftr}
<script src="/updates_banner.js" defer></script>
</body></html>"""
    (WEB / "updates.html").write_text(page, encoding="utf-8")


def deploy():
    print("Deploying…")
    r = subprocess.run(f'"{WRANGLER}" pages deploy "{WEB}" --project-name=alphaquery-research '
                       f'--branch=main --commit-dirty=true', shell=True, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    tail = (r.stdout or "")[-400:]
    print(tail)
    return r.returncode == 0


def main():
    args = sys.argv[1:]
    do_deploy = "--no-deploy" not in args
    args = [a for a in args if a != "--no-deploy"]
    data = load()

    if "--list" in args:
        for u in data.get("updates", [])[:20]:
            print(f'  {u["id"]}  [{u.get("tag","")}] {u.get("disp","")} — {u.get("text","")[:90]}')
        return
    if "--remove" in args:
        i = args.index("--remove"); rid = args[i + 1] if i + 1 < len(args) else None
        n0 = len(data["updates"])
        data["updates"] = [u for u in data["updates"] if u.get("id") != rid]
        data["updated"] = _fmt_stamp()
        save(data); build_feed(data)
        print(f"Removed {n0 - len(data['updates'])} post(s).")
        if do_deploy: deploy()
        return
    if "--build-only" in args:
        build_feed(data); print("Feed page rebuilt."); return

    tag = "Note"
    if "--tag" in args:
        i = args.index("--tag"); tag = args[i + 1] if i + 1 < len(args) else tag; del args[i:i + 2]
    text = " ".join(args).strip()
    if not text:
        print(__doc__); return

    now = pd.Timestamp.now()
    data.setdefault("updates", []).insert(0, {
        "id": "u" + str(int(now.timestamp())),
        "ts": now.isoformat(timespec="minutes"),
        "disp": _fmt_stamp(), "text": text, "tag": tag})
    data["updates"] = data["updates"][:250]
    data["updated"] = _fmt_stamp()
    save(data); build_feed(data)
    print(f'Posted [{tag}]: {text[:90]}')
    if do_deploy:
        ok = deploy()
        print("✅ Broadcast live." if ok else "⚠ Deploy failed — run manually.")
    else:
        print("Staged (not deployed). Run a deploy to broadcast.")


if __name__ == "__main__":
    main()
