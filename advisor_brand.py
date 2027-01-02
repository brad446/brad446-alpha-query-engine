"""Brand files for the public Advisors pages: favicon and the social preview.

advisor.py copies these into web/ on every build. The drawing uses the same
navy, gold, and cream as the site. No performance figures.
"""
from __future__ import annotations

from pathlib import Path

NAVY = (14, 35, 64, 255)
GOLD = (184, 147, 90, 255)
CREAM = (250, 247, 240, 255)
INK = (26, 21, 8, 255)

ROOT = Path(__file__).resolve().parent
BRAND = ROOT / "advisor_brand"


def _font(size: int):
    from PIL import ImageFont
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ):
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def write_brand_files(dest: Path | None = None) -> dict[str, Path]:
    from PIL import Image, ImageDraw

    dest = Path(dest) if dest is not None else BRAND
    dest.mkdir(parents=True, exist_ok=True)

    icon = Image.new("RGBA", (64, 64), NAVY)
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((2, 2, 61, 61), radius=12, outline=GOLD, width=3)
    draw.text((10, 16), "AQ", font=_font(26), fill=GOLD)
    fav_png = dest / "favicon.png"
    fav_ico = dest / "favicon.ico"
    icon.save(fav_png)
    icon.save(fav_ico, sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])

    svg = dest / "favicon.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        '<rect width="64" height="64" rx="12" fill="#0E2340"/>'
        '<rect x="2" y="2" width="60" height="60" rx="12" fill="none" stroke="#B8935A" stroke-width="3"/>'
        '<text x="32" y="42" text-anchor="middle" font-family="Georgia,serif" font-size="26" '
        'font-weight="700" fill="#B8935A">AQ</text></svg>\n',
        encoding="utf-8",
    )

    og = Image.new("RGB", (1200, 630), NAVY[:3])
    d = ImageDraw.Draw(og)
    d.rectangle((0, 0, 18, 630), fill=GOLD[:3])
    d.rectangle((0, 612, 1200, 630), fill=GOLD[:3])
    d.text((72, 78), "ALPHAQUERY", font=_font(28), fill=GOLD[:3])
    d.text((72, 122), "for Advisors", font=_font(36), fill=CREAM[:3])
    # Headline wraps by hand so the card stays readable in a share preview.
    d.text((72, 230), "Institutional-grade market research,", font=_font(42), fill=CREAM[:3])
    d.text((72, 290), "in language you can take into", font=_font(42), fill=CREAM[:3])
    d.text((72, 350), "a client meeting.", font=_font(42), fill=CREAM[:3])
    d.text((72, 500), "Daily Note  ·  Sector Compass  ·  Factor Weekly", font=_font(24), fill=GOLD[:3])
    og_path = dest / "og-advisors.png"
    og.save(og_path, "PNG")

    return {
        "favicon.ico": fav_ico,
        "favicon.png": fav_png,
        "favicon.svg": svg,
        "og-advisors.png": og_path,
    }


def publish_brand(web: Path) -> None:
    files = write_brand_files()
    web = Path(web)
    web.mkdir(parents=True, exist_ok=True)
    for name, src in files.items():
        (web / name).write_bytes(src.read_bytes())


if __name__ == "__main__":
    written = write_brand_files()
    for name, path in written.items():
        print(name, path, path.stat().st_size)
