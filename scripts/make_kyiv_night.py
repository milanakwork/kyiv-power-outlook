"""Ілюстрація «Про сайт»: нічний Київ і підсвічена знизу Батьківщина-Мати.

Вікна будинків розбиті на 6 «черг» — як черги відключень. Кожна черга вмикається
й вимикається за своїм таймером (цикл 18 с, зсув 3 с), тож у кожен момент десь
світло є, а десь — ні. Анімується лише прозорість 6 груп <g>, а не сотні вікон
окремо: браузер робить це на відеокарті, без підтормажувань.

    python scripts/make_kyiv_night.py     # перезаписує <svg class="kn"> у site/index.html
"""
from __future__ import annotations

import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
W, H = 640, 300
GROUND = 236            # лінія берега
QUEUES = 6              # скільки «черг» світла

rnd = random.Random(2026)


def buildings() -> tuple[list[str], dict[int, list[str]], list[str]]:
    """Силуети будинків (два плани), вікна по чергах і «темні» вікна-підкладки."""
    back, lit, dark = [], {q: [] for q in range(QUEUES)}, []
    # дальній план — нижчі, світліші силуети по всій ширині
    x = -4
    while x < W:
        w = rnd.randint(26, 48)
        h = rnd.randint(40, 90)
        if 250 < x < 400:          # біля пам'ятника — нижче, щоб не заступати
            h = rnd.randint(22, 38)
        back.append(f'<rect x="{x}" y="{GROUND - h}" width="{w}" height="{h + 4}" fill="#262A33"/>')
        x += w + rnd.randint(0, 4)
    # ближній план — вищі будинки з вікнами, ліворуч і праворуч від пам'ятника
    front = []
    for x0, x1 in ((0, 262), (402, W)):
        x = x0
        while x < x1 - 20:
            w = min(rnd.randint(30, 56), x1 - x)
            h = rnd.randint(56, 128)
            y = GROUND - h
            front.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h + 4}" rx="2" fill="#1C1F26"/>')
            q = rnd.randrange(QUEUES)              # увесь будинок — одна черга (як у житті)
            cols, rows = max(2, (w - 8) // 9), max(2, (h - 14) // 12)
            gx = (w - cols * 5) / (cols + 1)
            for r in range(rows):
                for c in range(cols):
                    wx, wy = x + gx + c * (5 + gx), y + 9 + r * 12
                    if wy + 6 > GROUND - 4:
                        continue
                    cell = f'x="{wx:.1f}" y="{wy}" width="5" height="6" rx="1"'
                    dark.append(f"<rect {cell}/>")
                    # не всі вікна світяться навіть коли світло є: хтось спить, когось нема вдома
                    if rnd.random() < 0.62:
                        lit[q].append(f"<rect {cell}/>")
            x += w + rnd.randint(2, 6)
    return back + front, lit, dark


def monument(cx: float = 332) -> str:
    """Спрощений силует Батьківщини-Матері: пагорб, постамент, фігура з мечем і щитом.
    Градієнт «каменю» — один на всю фігуру (userSpaceOnUse), тож світло знизу йде цілісно."""
    base = GROUND - 6
    b = base
    return f'''
<path d="M{cx-92} {GROUND+2}C{cx-60} {GROUND-22} {cx+60} {GROUND-22} {cx+92} {GROUND+2}Z" fill="#1A1D23"/>
<g fill="url(#kn-stone)">
  <path d="M{cx-26} {b}L{cx-19} {b-34}H{cx+19}L{cx+26} {b}Z"/>
  <rect x="{cx-21}" y="{b-39}" width="42" height="6" rx="1.5"/>
  <path d="M{cx-14} {b-39}C{cx-12} {b-60} {cx-9} {b-80} {cx-8} {b-96}Q{cx} {b-101} {cx+8} {b-96}C{cx+9} {b-80} {cx+12} {b-60} {cx+15} {b-39}Z"/>
  <path d="M{cx-2.4} {b-99}h4.8v4h-4.8z"/>
  <ellipse cx="{cx}" cy="{b-106}" rx="5" ry="5.8"/>
  <path d="M{cx-7} {b-95}C{cx-11} {b-104} {cx-14} {b-116} {cx-16} {b-128}L{cx-11.5} {b-129.5}C{cx-9} {b-118} {cx-5} {b-106} {cx-2} {b-98}Z"/>
  <path d="M{cx-16.4} {b-129}L{cx-21.5} {b-204}L{cx-18.6} {b-204.3}L{cx-12.8} {b-130}Z"/>
  <path d="M{cx-22} {b-131.5}L{cx-8} {b-133.5}L{cx-8} {b-130.5}L{cx-22} {b-128.5}Z"/>
  <path d="M{cx+5} {b-97}L{cx+17} {b-120}L{cx+21.5} {b-117.5}L{cx+10} {b-93}Z"/>
  <ellipse cx="{cx+21.5}" cy="{b-128}" rx="7.4" ry="10.2" transform="rotate(16 {cx+21.5} {b-128})"/>
</g>'''


def svg() -> str:
    blds, lit, dark = buildings()
    stars = "".join(f'<circle class="kn-s kn-s{i % 2}" cx="{rnd.randint(6, W-6)}" cy="{rnd.randint(8, 110)}" r="{rnd.choice((0.8, 1, 1.3))}"/>'
                    for i in range(34))
    queues = "".join(f'<g class="kn-q" style="--q:{q}">{"".join(lit[q])}</g>' for q in range(QUEUES))
    refl = "".join(f'<rect class="kn-q kn-r" style="--q:{rnd.randrange(QUEUES)}" x="{x}" y="{GROUND + 10 + rnd.randint(0, 30)}" '
                   f'width="{rnd.randint(8, 22)}" height="1.6" rx=".8"/>' for x in range(14, W - 20, 23))
    return f'''<svg class="kn" viewBox="0 0 {W} {H}" role="img" aria-labelledby="kn-t">
<title id="kn-t">Нічний Київ: підсвічена знизу Батьківщина-Мати, у будинках по черзі вмикається й вимикається світло</title>
<defs>
  <linearGradient id="kn-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0E1014"/><stop offset="1" stop-color="#1E222B"/></linearGradient>
  <linearGradient id="kn-stone" gradientUnits="userSpaceOnUse" x1="0" y1="{GROUND}" x2="0" y2="{GROUND-215}"><stop offset="0" stop-color="#F4F7E4"/><stop offset=".35" stop-color="#B9BDB0"/><stop offset="1" stop-color="#4B505A"/></linearGradient>
  <linearGradient id="kn-beam" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="#D4F34A" stop-opacity=".34"/><stop offset="1" stop-color="#D4F34A" stop-opacity="0"/></linearGradient>
  <radialGradient id="kn-glow" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#D4F34A" stop-opacity=".45"/><stop offset="1" stop-color="#D4F34A" stop-opacity="0"/></radialGradient>
  <linearGradient id="kn-water" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#14171D"/><stop offset="1" stop-color="#0B0D11"/></linearGradient>
</defs>
<rect width="{W}" height="{H}" fill="url(#kn-sky)"/>
<g fill="#E7E5DE">{stars}</g>
<circle cx="560" cy="54" r="15" fill="#E7E5DE" opacity=".9"/><circle cx="566" cy="49" r="13" fill="#12141A"/>
<path class="kn-beam" d="M318 {GROUND-6}L262 20H402L346 {GROUND-6}Z" fill="url(#kn-beam)"/>
{"".join(blds)}
<g fill="#2B2F38">{"".join(dark)}</g>
<g fill="#D4F34A">{queues}</g>
<ellipse class="kn-glow" cx="332" cy="{GROUND-8}" rx="70" ry="26" fill="url(#kn-glow)"/>
{monument()}
<rect y="{GROUND}" width="{W}" height="{H-GROUND}" fill="url(#kn-water)"/>
<g fill="#D4F34A" opacity=".5">{refl}</g>
<path d="M300 {GROUND+12}h64M310 {GROUND+22}h44M318 {GROUND+32}h28" stroke="#F4F7E4" stroke-opacity=".22" stroke-width="1.6" stroke-linecap="round"/>
</svg>'''


if __name__ == "__main__":
    p = ROOT / "site" / "index.html"
    page = p.read_text(encoding="utf-8")
    page, n = re.subn(r'<svg class="(?:care-ill|kn)".*?</svg>', lambda m: svg(), page, count=1, flags=re.S)
    assert n == 1, "не знайшла ілюстрацію в site/index.html"
    p.write_text(page, encoding="utf-8")
    print("ok")
