"""Ілюстрація «Про сайт»: Північний міст у Києві вночі.

Вантовий міст з одним А-подібним пілоном: ноги пілона сходяться в щоглу, від неї
віялом ідуть ванти до прогонової будови. Пілон підсвічений знизу, уздовж мосту
горять ліхтарі й їдуть машини, у Дніпрі — відбиття. На тому березі — багатоповерхівки,
вікна яких поділено на 6 «черг» світла: кожна вмикається й вимикається за своїм
таймером (цикл 18 с, зсув 3 с), тож у кожен момент десь світло є, а десь — ні.

Продуктивність: анімуються лише opacity шести груп вікон і transform груп машин —
браузер робить це на відеокарті, без перерахунку сторінки.

    python scripts/make_kyiv_night.py     # перезаписує <svg class="kn"> у site/index.html
"""
from __future__ import annotations

import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
W, H = 960, 420
WATER = 318            # лінія води
DECK = 270             # верх проїжджої частини
PX = 430               # вісь пілона (ближче до центру — на телефоні кадр обрізається з боків)
TOP = 58               # верх щогли
QUEUES = 6

rnd = random.Random(1976)   # рік відкриття мосту — просто стабільне зерно


def skyline() -> tuple[str, dict[int, list[str]], list[str]]:
    """Багатоповерхівки лівого берега (Оболонь/Троєщина): два плани, вікна по чергах."""
    far, near, lit, dark = [], [], {q: [] for q in range(QUEUES)}, []
    x = -6
    while x < W:                               # дальній план — силуети без вікон
        w, h = rnd.randint(22, 46), rnd.randint(40, 96)
        far.append(f'<rect x="{x}" y="{WATER - h}" width="{w}" height="{h}" fill="#1D212A"/>')
        x += w + rnd.randint(-2, 6)
    x = 4
    while x < W - 10:                          # ближній план — 14–26 поверхів, з вікнами
        w = rnd.randint(26, 44)
        floors = rnd.randint(14, 26)
        h = floors * 6 + 8
        y = WATER - h
        near.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#171A21"/>'
                    f'<rect x="{x}" y="{y}" width="{w}" height="2" fill="#242833"/>')
        q = rnd.randrange(QUEUES)              # увесь будинок — одна черга, як у житті
        cols = max(3, (w - 6) // 6)
        gx = (w - cols * 3) / (cols + 1)
        for r in range(floors):
            for c in range(cols):
                wx, wy = x + gx + c * (3 + gx), y + 6 + r * 6
                if wy > DECK + 30:
                    continue
                cell = f'x="{wx:.1f}" y="{wy}" width="3" height="3.2"'
                dark.append(f"<rect {cell}/>")
                if rnd.random() < 0.55:        # хтось спить, когось нема вдома
                    lit[q].append(f"<rect {cell}/>")
        x += w + rnd.randint(8, 26)
    return "".join(far) + "".join(near), lit, dark


def bridge() -> str:
    """Пілон, ванти, прогонова будова, опори, ліхтарі."""
    # Пілон масивний, як справжній (≈119 м при прольоті ≈300 м): А-подібні ноги → щогла
    legs = (f'<path d="M{PX-36} {WATER+2}L{PX-8} {TOP+74}L{PX+8} {TOP+74}L{PX+36} {WATER+2}'
            f'H{PX+22}L{PX+3} {TOP+104}L{PX-3} {TOP+104}L{PX-22} {WATER+2}Z" fill="url(#kn-pylon)"/>')
    mast = f'<path d="M{PX-8} {TOP+76}L{PX-4.6} {TOP}H{PX+4.6}L{PX+8} {TOP+76}Z" fill="url(#kn-pylon)"/>'
    shade = (f'<path d="M{PX+1.5} {TOP+74}L{PX+8} {TOP+74}L{PX+36} {WATER+2}H{PX+28}Z" fill="#0E1014" opacity=".3"/>'
             f'<path d="M{PX+1} {TOP}H{PX+4.6}L{PX+8} {TOP+76}H{PX+1}Z" fill="#0E1014" opacity=".26"/>'
             f'<path d="M{PX-22} {WATER+2}L{PX-3} {TOP+104}H{PX-1}L{PX-16} {WATER+2}Z" fill="#0E1014" opacity=".2"/>')
    cables = []
    for i in range(13):                        # віяло вант: праворуч головний проліт, ліворуч анкерний
        ay = TOP + 6 + i * 4.6
        tr = PX + 40 + (i + 1) * 40
        tl = PX - 28 - (i + 1) * 21
        op = 0.75 - i * 0.03
        cables.append(f'<path d="M{PX+2} {ay}L{tr} {DECK}" stroke-opacity="{op:.2f}"/>')
        cables.append(f'<path d="M{PX-2} {ay}L{tl} {DECK}" stroke-opacity="{op:.2f}"/>')
    cab = f'<g stroke="url(#kn-cable)" stroke-width=".9" fill="none">{"".join(cables)}</g>'
    deck = (f'<rect x="-10" y="{DECK}" width="{W+20}" height="4" fill="#3A3F4A"/>'
            f'<rect x="-10" y="{DECK+4}" width="{W+20}" height="7" fill="#22262E"/>'
            f'<rect x="-10" y="{DECK+11}" width="{W+20}" height="2" fill="#14171C"/>'
            f'<rect x="-10" y="{DECK-3}" width="{W+20}" height="1.2" fill="#5B606B"/>')
    piers = "".join(f'<path d="M{x-4} {DECK+13}h8l2 {WATER-DECK-11}h-12z" fill="#1B1E25"/>'
                    for x in list(range(40, PX - 60, 70)) + list(range(PX + 260, W, 150)))
    lamps = "".join(f'<rect x="{x}" y="{DECK-12}" width="1" height="11" fill="#4A4F5A"/>'
                    f'<circle cx="{x+0.5}" cy="{DECK-12.5}" r="1.6" fill="#FFD98A"/>'
                    for x in range(18, W, 36))
    return f'''
<g>{piers}{cab}{legs}{shade}{mast}
  <rect x="{PX-13}" y="{TOP+98}" width="26" height="4" fill="url(#kn-pylon)"/>
  <circle cx="{PX}" cy="{TOP+2}" r="1.6" fill="#FF5A36" class="kn-aero"/>
  {deck}<g>{lamps}</g>
</g>
<ellipse cx="{PX}" cy="{WATER}" rx="64" ry="10" fill="url(#kn-flood)"/>'''


def cars() -> str:
    """Фари (світлі, рух ліворуч) і габарити (червоні, рух праворуч)."""
    def lane(color: str, y: float, n: int) -> str:
        xs = sorted(rnd.sample(range(0, W, 9), n))
        return "".join(f'<rect x="{x}" y="{y}" width="3.2" height="1.6" rx=".8" fill="{color}"/>' for x in xs)
    a = lane("#F4F7E4", DECK - 2.2, 16)
    b = lane("#FF5A36", DECK - 1.2, 16)
    # дві копії поспіль — зсув рівно на ширину сцени дає безшовний рух
    return (f'<g class="kn-lane-l">{a}<g transform="translate({W} 0)">{a}</g></g>'
            f'<g class="kn-lane-r">{b}<g transform="translate({-W} 0)">{b}</g></g>')


def svg() -> str:
    sky, lit, dark = skyline()
    stars = "".join(f'<circle class="kn-s kn-s{i % 2}" cx="{rnd.randint(6, W-6)}" cy="{rnd.randint(8, 150)}" '
                    f'r="{rnd.choice((0.6, 0.8, 1, 1.2))}"/>' for i in range(46))
    queues = "".join(f'<g class="kn-q" style="--q:{q}">{"".join(lit[q])}</g>' for q in range(QUEUES))
    refl = "".join(f'<rect class="kn-q" style="--q:{rnd.randrange(QUEUES)}" x="{x + rnd.randint(-6, 6)}" '
                   f'y="{WATER + 10 + rnd.randint(0, 50)}" width="{rnd.randint(6, 18)}" height="1.4" rx=".7"/>'
                   for x in range(10, W - 20, 17))
    lamp_refl = "".join(f'<rect x="{x - rnd.uniform(0.5, 2.5):.1f}" y="{WATER + 6 + k * 7 + rnd.randint(0, 3)}" '
                        f'width="{rnd.uniform(2.5, 5):.1f}" height="1.3" rx=".6"/>'
                        for x in range(18, W, 36) for k in range(rnd.randint(3, 6)))
    br = bridge()
    return f'''<svg class="kn" viewBox="0 36 {W} 344" preserveAspectRatio="xMidYMid slice" role="img" aria-labelledby="kn-t">
<title id="kn-t">Північний міст у Києві вночі: підсвічений пілон, ванти, ліхтарі й машини на мосту; у будинках на березі по черзі вмикається й вимикається світло</title>
<defs>
  <linearGradient id="kn-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0B0D11"/><stop offset=".7" stop-color="#171B23"/><stop offset="1" stop-color="#262A2A"/></linearGradient>
  <linearGradient id="kn-haze" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#D4F34A" stop-opacity="0"/><stop offset="1" stop-color="#E9EDC9" stop-opacity=".09"/></linearGradient>
  <linearGradient id="kn-pylon" gradientUnits="userSpaceOnUse" x1="0" y1="{WATER}" x2="0" y2="{TOP}"><stop offset="0" stop-color="#F4F7E4"/><stop offset=".45" stop-color="#C9CDBF"/><stop offset="1" stop-color="#7C818C"/></linearGradient>
  <linearGradient id="kn-cable" gradientUnits="userSpaceOnUse" x1="0" y1="{TOP}" x2="0" y2="{DECK}"><stop offset="0" stop-color="#C9CDBF"/><stop offset="1" stop-color="#8A8F99"/></linearGradient>
  <radialGradient id="kn-flood" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#F4F7E4" stop-opacity=".55"/><stop offset="1" stop-color="#F4F7E4" stop-opacity="0"/></radialGradient>
  <linearGradient id="kn-beam" gradientUnits="userSpaceOnUse" x1="0" y1="{WATER}" x2="0" y2="{TOP-30}"><stop offset="0" stop-color="#E9EDC9" stop-opacity=".22"/><stop offset="1" stop-color="#E9EDC9" stop-opacity="0"/></linearGradient>
  <linearGradient id="kn-water" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#161A20"/><stop offset="1" stop-color="#090B0E"/></linearGradient>
  <linearGradient id="kn-fade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
  <mask id="kn-refl-m" maskUnits="userSpaceOnUse" x="0" y="{WATER}" width="{W}" height="{H-WATER}"><rect y="{WATER}" width="{W}" height="{H-WATER}" fill="url(#kn-fade)"/></mask>
</defs>
<rect width="{W}" height="{H}" fill="url(#kn-sky)"/>
<g fill="#E7E5DE">{stars}</g>
<circle cx="822" cy="62" r="17" fill="#EEF0E4"/><circle cx="829" cy="56" r="15.5" fill="#0D0F13"/>
<rect y="{WATER-110}" width="{W}" height="110" fill="url(#kn-haze)"/>
{sky}
<g fill="#252A33">{"".join(dark)}</g>
<g fill="#D4F34A">{queues}</g>
<rect y="{WATER-20}" width="{W}" height="20" fill="url(#kn-haze)"/>
<rect y="{WATER}" width="{W}" height="{H-WATER}" fill="url(#kn-water)"/>
<g mask="url(#kn-refl-m)">
  <g transform="translate(0 {2*WATER}) scale(1 -1)" opacity=".26">{br}</g>
  <g fill="#FFD98A" opacity=".55">{lamp_refl}</g>
  <g fill="#D4F34A" opacity=".6">{refl}</g>
</g>
<path class="kn-beam" d="M{PX-16} {WATER}L{PX-70} {TOP-30}H{PX+70}L{PX+16} {WATER}Z" fill="url(#kn-beam)"/>
{br}
{cars()}
<g stroke="#E9EDC9" stroke-opacity=".12" stroke-linecap="round">
  <path d="M120 {WATER+22}h70M520 {WATER+30}h90M300 {WATER+48}h60M700 {WATER+56}h110M60 {WATER+70}h80"/>
</g>
</svg>'''


if __name__ == "__main__":
    p = ROOT / "site" / "index.html"
    page = p.read_text(encoding="utf-8")
    page, n = re.subn(r'<svg class="(?:care-ill|kn)".*?</svg>', lambda m: svg(), page, count=1, flags=re.S)
    assert n == 1, "не знайшла ілюстрацію в site/index.html"
    p.write_text(page, encoding="utf-8")
    print("ok")
