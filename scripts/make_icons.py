"""Логотип в одному місці: з цих координат малюються всі іконки сайту й файли brand/.

Сітка 100 × 100. Охоронне поле — 20 з кожного боку: літера й крапка цілком у квадраті 20…80,
центр крапки стоїть на куті літери. Для вкладки браузера (16–48 px) знак у рамці більший
(SMALL), бо з повним полем його там не прочитати.

Запуск (потрібен Pillow, у requirements його немає навмисно): python scripts/make_icons.py
"""
from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
INK, LIME, WHITE = "#16181D", "#D4F34A", "#FFFFFF"
K = [(25, 24), (39, 24), (39, 49), (52, 36), (46.5, 36), (54, 24), (76, 24), (64, 38.5), (71.5, 38.5),
     (51.5, 54), (73.5, 76), (55, 76), (39, 60), (39, 76), (25, 76)]
DOT, R, GAP = 75, 5, 7.4      # центр крапки, її радіус і радіус проміжку навколо неї
SMALL = 1.22


def scaled(v: float, k: float) -> float:
    return round((v - 50) * k + 50, 2)


def svg_inner(k: float = 1, dot_class: str = "") -> str:
    pts = " ".join(f"{scaled(x, k):g},{scaled(y, k):g}" for x, y in K)
    c, cls = f"{scaled(DOT, k):g}", f' class="{dot_class}"' if dot_class else ""
    # обведення кольором тла робить проміжок: видима крапка має радіус R
    return (f'<rect width="100" height="100" rx="26" fill="{INK}"/><polygon points="{pts}" fill="#fff"/>'
            f'<circle{cls} cx="{c}" cy="{c}" r="{(R + GAP) / 2 * k:g}" fill="{LIME}" stroke="{INK}" stroke-width="{(GAP - R) * k:g}"/>')


def png(size: int, k: float = 1, shape: str = "round", bg: str = INK, fg: str = WHITE) -> Image.Image:
    n = size * 8
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = lambda v: scaled(v, k) * n / 100
    if shape == "round":
        d.rounded_rectangle((0, 0, n - 1, n - 1), radius=n * 0.26, fill=bg)
    else:
        d.rectangle((0, 0, n, n), fill=bg)
    d.polygon([(f(x), f(y)) for x, y in K], fill=fg)
    for r, color in ((GAP, bg), (R, LIME)):
        d.ellipse((f(DOT - r), f(DOT - r), f(DOT + r), f(DOT + r)), fill=color)
    return im.resize((size, size), Image.LANCZOS)


def main() -> None:
    site, brand = ROOT / "site", ROOT / "brand"
    for name, size, shape in (("icon-192", 192, "round"), ("icon-512", 512, "round"),
                              ("icon-maskable-512", 512, "full"), ("apple-touch-icon", 180, "full")):
        png(size, shape=shape).save(site / f"{name}.png", optimize=True)
    png(128, shape="full").convert("RGB").save(site / "bot-avatar.png", optimize=True)
    png(32, SMALL).save(site / "favicon-32.png", optimize=True)
    png(48, SMALL).save(site / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)],
                        append_images=[png(16, SMALL), png(32, SMALL)])
    head = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
    (site / "favicon.svg").write_text(head + svg_inner(SMALL) + "</svg>", encoding="utf-8")

    (brand / "kyiv-power-outlook-icon.svg").write_text(head + svg_inner() + "</svg>", encoding="utf-8")
    png(1024).save(brand / "kyiv-power-outlook-icon.png", optimize=True)
    png(640, shape="full").convert("RGB").save(brand / "telegram-bot-avatar.png", optimize=True)
    # У горизонтальних логотипах міняємо лише квадрат зі знаком, напис лишається
    for name, at, under, bg, fg in (("logo", 12, (0, 0, 0, 0), INK, WHITE), ("logo-light", 90, "#F3F2EE", INK, WHITE),
                                    ("logo-dark", 90, INK, WHITE, INK)):
        path = brand / f"kyiv-power-outlook-{name}.png"
        im = Image.open(path).convert("RGBA")
        im.paste(under, (at - 2, at - 2, at + 202, at + 202))
        im.alpha_composite(png(200, bg=bg, fg=fg), (at, at))
        im.save(path, optimize=True)

    # Знак, вбудований у сторінку: заставка й шапка
    page = site / "index.html"
    s = page.read_text(encoding="utf-8")
    rx = re.compile(r'(<svg[^>]*viewBox="0 0 100 100"[^>]*>)<rect width="100" height="100" rx="26"[^>]*/><polygon[^>]*/><circle( class="[\w-]+")?[^>]*/>')
    s, n = rx.subn(lambda m: m.group(1) + svg_inner(dot_class="intro-dot" if m.group(2) else ""), s)
    assert n == 2, f"очікували 2 знаки в index.html, знайшли {n}"
    page.write_text(s, encoding="utf-8")


if __name__ == "__main__":
    main()
