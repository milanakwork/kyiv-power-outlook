"""Ілюстрація «Про сайт»: Північний міст у Києві вночі.

Вантовий міст з одним А-подібним пілоном: ноги пілона сходяться в щоглу, від неї
віялом ідуть ванти до прогонової будови. Пілон підсвічений знизу, уздовж мосту
горять ліхтарі й їдуть машини, у Дніпрі — відбиття. На березі — київські панельки
(9-поверхівки, «хрущовки», «свічки»), за ними пагорби з дзвіницею, золотими банями й
телевежею. Вікна поділено на 6 «черг» світла: кожна вмикається й вимикається за своїм
таймером (цикл 18 с, зсув 3 с), тож у кожен момент десь світло є, а десь — ні.

Продуктивність: анімуються лише opacity шести груп вікон і transform груп машин —
браузер робить це на відеокарті, без перерахунку сторінки.

    python scripts/make_kyiv_night.py     # перезаписує <svg class="kn"> у site/index.html
"""
from __future__ import annotations

import math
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


FL = 8.0               # висота поверху панельки в пікселях


def onion(cx: float, b: float, w: float, h: float) -> str:
    """Цибулеподібна баня з шпилем — як на київських церквах."""
    return (f'<path d="M{cx-w/2:.1f} {b:.1f}C{cx-w*.8:.1f} {b-h*.45:.1f} {cx-w*.08:.1f} {b-h*.62:.1f} {cx:.1f} {b-h:.1f}'
            f'C{cx+w*.08:.1f} {b-h*.62:.1f} {cx+w*.8:.1f} {b-h*.45:.1f} {cx+w/2:.1f} {b:.1f}Z" fill="url(#kn-gold)"/>'
            f'<rect x="{cx-.4:.1f}" y="{b-h-5:.1f}" width=".8" height="5" fill="#C9A24A"/>')


def hill_y(x: float) -> float:
    """Правий берег — київські пагорби; лівий — пласкі масиви."""
    t = min(1, max(0, (x - 380) / 170))
    t = t * t * (3 - 2 * t)
    return WATER - 30 - 118 * t + 7 * math.sin(x / 37) * (0 if 545 < x < 655 else 1)


def hills() -> str:
    pts = " ".join(f"L{x} {hill_y(x):.1f}" for x in range(0, W + 1, 8))
    ridge = f'<path d="M0 {WATER} {pts} L{W} {WATER}Z" fill="#1F262E"/>'
    trees = "".join(f'<circle cx="{x}" cy="{hill_y(x) + 2:.1f}" r="{rnd.uniform(3, 6.5):.1f}"/>'
                    for x in range(400, W + 6, 5))
    lights = "".join(f'<circle cx="{x}" cy="{hill_y(x) + rnd.uniform(8, 40):.1f}" r=".9"/>' for x in range(430, W, 19))
    return ridge + f'<g fill="#232B32">{trees}</g><g fill="#FFD98A" opacity=".7">{lights}</g>'


def andrew() -> str:
    """Андріївська церква (бароко, Растреллі): блакитні стіни з білими пілястрами й
    золотими капітелями на високому стилобаті, барабан з арковими вікнами, зелений купол
    з золотими ребрами, чотири вежі-башточки по кутах. Координати — від низу стилобату."""
    o = []
    # стилобат-тераса з аркадою й балюстрадою
    o.append('<rect x="-50" y="-15" width="100" height="15" fill="url(#kn-stone)"/>'
             '<rect x="-51" y="-16.5" width="102" height="2" fill="#D8D3C3"/>')
    o += [f'<rect x="{x-2.5}" y="-11" width="5" height="8" rx="2.5" fill="#2A2C2E"/>' for x in range(-40, 41, 13)]
    # дах між корпусом і барабаном
    o.append('<path d="M-29 -48L-17 -58H17L29 -48Z" fill="#2F6A5D"/>')
    # корпус
    o.append('<rect x="-27" y="-48" width="54" height="32" fill="url(#kn-blue)"/>')
    for dx in (-26, -18, -10, 8, 16, 24):
        o.append(f'<rect x="{dx}" y="-46" width="2.2" height="30" fill="#EEF2F2"/>'
                 f'<rect x="{dx-.6}" y="-46.5" width="3.4" height="2" fill="#E8C25C"/>')
    o.append('<rect x="-29" y="-50.5" width="58" height="3" fill="#F1F3F1"/>'
             '<rect x="-29" y="-47.6" width="58" height=".9" fill="#E8C25C"/>')
    # портал і фронтон з картушем
    o.append('<path d="M-6 -16V-30a6 6 0 0 1 12 0V-16Z" fill="#1F2A33" stroke="#E8C25C" stroke-width=".9"/>'
             '<path d="M-15 -50.5L0 -61L15 -50.5Z" fill="#F1F3F1"/><path d="M-11 -51.5L0 -58.8L11 -51.5Z" fill="#6FB2CC"/>'
             '<circle cx="0" cy="-54" r="2.2" fill="#E8C25C"/>')
    # барабан
    o.append('<rect x="-14" y="-86" width="28" height="30" fill="url(#kn-blue)"/>')
    for dx in (-13.5, -5, 3.4, 11.8):
        o.append(f'<rect x="{dx}" y="-84" width="1.7" height="28" fill="#EEF2F2"/>')
    for dx in (-9.6, -1.2, 7.2):
        o.append(f'<path d="M{dx} -62V-75a1.8 1.8 0 0 1 3.6 0V-62Z" fill="#FFD98A" opacity=".9"/>')
    o.append('<rect x="-15.5" y="-89" width="31" height="3" fill="#F1F3F1"/>'
             '<rect x="-15" y="-86.4" width="30" height="1.3" fill="#E8C25C"/>')
    # головний купол: барочний, зелений, з золотими ребрами
    o.append('<path d="M-15 -89C-16 -101 -8 -112 0 -114C8 -112 16 -101 15 -89Z" fill="url(#kn-dome)"/>')
    o.append('<g fill="none" stroke="#E8C25C" stroke-width=".9">'
             '<path d="M-8 -89C-8.5 -100 -4 -110 0 -113.5"/><path d="M0 -89V-114"/>'
             '<path d="M8 -89C8.5 -100 4 -110 0 -113.5"/><path d="M-14.6 -92H14.6"/></g>')
    o.append('<rect x="-3.2" y="-123" width="6.4" height="9" fill="url(#kn-blue)"/>'
             '<rect x="-3.8" y="-124" width="7.6" height="1.4" fill="#E8C25C"/>')
    o.append(onion(0, -123.5, 6.5, 7) + '<path d="M-2.2 -133.6H2.2M0 -138V-131" stroke="#E8C25C" stroke-width=".9"/>')
    # чотири башточки: дві передні видно повністю, задні виглядають з-за них
    for dx, y0, sc in ((-24, -70, .85), (24, -70, .85), (-30, -66, 1), (30, -66, 1)):
        w = 9 * sc
        o.append(f'<rect x="{dx-w/2:.1f}" y="{y0}" width="{w:.1f}" height="{-48-y0+2}" fill="url(#kn-blue)"/>'
                 f'<rect x="{dx-w/2:.1f}" y="{y0}" width="1.3" height="{-48-y0+2}" fill="#EEF2F2"/>'
                 f'<rect x="{dx+w/2-1.3:.1f}" y="{y0}" width="1.3" height="{-48-y0+2}" fill="#EEF2F2"/>'
                 f'<rect x="{dx-w/2-.6:.1f}" y="{y0-1.6}" width="{w+1.2:.1f}" height="1.8" fill="#E8C25C"/>'
                 f'<path d="M{dx-w/2:.1f} {y0-1.6}C{dx-w/2:.1f} {y0-8*sc:.1f} {dx+w/2:.1f} {y0-8*sc:.1f} {dx+w/2:.1f} {y0-1.6}Z" fill="url(#kn-dome)"/>'
                 f'<rect x="{dx-.9}" y="{y0-11*sc:.1f}" width="1.8" height="{4*sc:.1f}" fill="#E8C25C"/>'
                 f'<path d="M{dx} {y0-16*sc:.1f}V{y0-10*sc:.1f}M{dx-1.4} {y0-14*sc:.1f}H{dx+1.4}" stroke="#E8C25C" stroke-width=".8"/>')
    return "".join(o)


def funicular() -> str:
    """Фунікулер: рейки по схилу від Подолу вгору і вагончик з теплими вікнами."""
    x1, y1, x2, y2 = 470, WATER - 60, 548, hill_y(548) + 6
    mx, my = x1 + (x2 - x1) * .72, y1 + (y2 - y1) * .72
    ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
    return (f'<path d="M{x1} {y1}L{x2} {y2:.1f}" stroke="#5B616C" stroke-width="2"/>'
            f'<g transform="translate({mx:.1f} {my:.1f}) rotate({ang:.1f})">'
            f'<rect x="-7" y="-6" width="14" height="6" rx="1" fill="#E7E5DE"/>'
            f'<rect x="-5.5" y="-4.8" width="11" height="2.4" fill="#FFD98A"/></g>')


def landmarks() -> str:
    """Силуети, з яких Київ упізнають: Андріївська церква над Подолом із фунікулером
    на схилі, дзвіниця з золотою банею, телевежа з червоними вогнями."""
    out = []
    # дзвіниця: ярус на ярусі, звужується догори
    bx, b = 792, hill_y(792) + 4
    for w, h in ((24, 22), (19, 19), (15, 16), (11, 12)):
        out.append(f'<rect x="{bx-w/2}" y="{b-h}" width="{w}" height="{h}" fill="url(#kn-stone)"/>'
                   f'<rect x="{bx-w/2-1}" y="{b-h}" width="{w+2}" height="1.4" fill="#B7B19C"/>')
        for k in range(-1, 2):                  # арки ярусу
            out.append(f'<rect x="{bx + k*w/3.4 - .9:.1f}" y="{b-h+5}" width="1.8" height="{h-9}" rx=".9" fill="#3B3A35"/>')
        b -= h
    out.append(onion(bx, b + 1, 11, 13))
    # Андріївська церква на пагорбі над Подолом — як її видно з Поштової площі
    cx, b = 600, hill_y(600) + 4
    out.insert(0, f'<ellipse cx="{cx}" cy="{b-46}" rx="78" ry="64" fill="url(#kn-warm)"/>')
    out.append(funicular())
    out.append(f'<g transform="translate({cx} {b}) scale(.8)">{andrew()}</g>')
    out.append('<g fill="#232B32">' + "".join(          # дерева на схилі Андріївської гори
        f'<circle cx="{x}" cy="{b - rnd.uniform(0, 5):.1f}" r="{rnd.uniform(4, 8):.1f}"/>'
        for x in list(range(cx - 74, cx - 34, 6)) + list(range(cx + 36, cx + 76, 6))) + '</g>')
    # телевежа: ґратчаста, тонка, з вогнями
    tx, b = 892, hill_y(892) + 4
    out.append(f'<path d="M{tx-9} {b}L{tx-1.6} {b-150}H{tx+1.6}L{tx+9} {b}H{tx+6.5}L{tx} {b-40}L{tx-6.5} {b}Z" fill="#2C313B"/>'
               f'<rect x="{tx-5}" y="{b-96}" width="10" height="3" fill="#2C313B"/>'
               f'<rect x="{tx-.6}" y="{b-182}" width="1.2" height="34" fill="#2C313B"/>')
    for k, y in enumerate((b - 182, b - 150, b - 96)):
        out.append(f'<circle cx="{tx}" cy="{y}" r="1.4" fill="#FF5A36" class="kn-aero" style="animation-delay:{k*.7}s"/>')
    return f'<g>{"".join(out)}</g>'


def skyline() -> tuple[str, dict[int, list[str]], list[str]]:
    """Київські панельки: довгі 9-поверхівки, «хрущовки», 16-поверхові «свічки».
    Кожен під'їзд — своя черга світла, як у житті: черга залежить від адреси."""
    far, near, lit, dark = [], [], {q: [] for q in range(QUEUES)}, []
    x = -6
    while x < 470:                             # дальній план лівого берега — пласкі масиви
        w, h = rnd.randint(50, 110), rnd.choice((60, 76, 100, 128))
        far.append(f'<rect x="{x}" y="{WATER - 14 - h}" width="{w}" height="{h}" fill="#1B1F27"/>')
        x += w + rnd.randint(4, 18)
    kinds = (("slab", 9, 90, 170, 4), ("slab", 16, 90, 140, 2), ("khr", 5, 64, 110, 2), ("tower", 16, 34, 42, 3))
    x = 2
    while x < W - 10:
        kind, floors, wmin, wmax, _ = rnd.choices(kinds, weights=[k[4] for k in kinds])[0]
        if x > 470 and floors == 16:           # під пагорбами нижче — щоб було видно бані
            kind, floors, wmin, wmax = rnd.choice((("slab", 9, 90, 150), ("khr", 5, 64, 110)))
        w = rnd.randint(wmin, wmax)
        h = floors * FL + 3
        y = WATER - 6 - h
        near.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#171A21"/>'
                    f'<rect x="{x}" y="{y}" width="{w}" height="1.6" fill="#262A34"/>')
        if kind == "tower":                    # машинне відділення ліфта на даху
            near.append(f'<rect x="{x + w/2 - 5}" y="{y - 5}" width="10" height="5" fill="#171A21"/>')
        elif kind == "slab":
            for sx in range(x + 18, x + w - 12, 38):
                near.append(f'<rect x="{sx}" y="{y - 3}" width="8" height="3" fill="#171A21"/>')
        cols = max(3, int((w - 4) // 7))
        gx = (w - cols * 3.4) / (cols + 1)
        per = 5 if kind != "tower" else cols   # вікон на під'їзд
        qs = [rnd.randrange(QUEUES) for _ in range(cols // per + 1)]
        for c in range(cols):
            q = qs[c // per]
            stair = kind != "tower" and c % per == per // 2   # сходова клітка: вікна між поверхами
            for r in range(floors):
                wx = x + gx + c * (3.4 + gx)
                wy = y + 4 + r * FL + (FL / 2 if stair else 0)
                if wy > WATER - 9 or (stair and r == floors - 1):
                    continue
                cell = f'x="{wx:.1f}" y="{wy:.1f}" width="3.4" height="3.6"'
                dark.append(f"<rect {cell}/>")
                if rnd.random() < (0.35 if stair else 0.58):
                    lit[q].append(f"<rect {cell}/>")
        x += w + rnd.randint(6, 22)
    return "".join(far) + "".join(near), lit, dark


def trees() -> str:
    """Зелений Київ: крони вздовж набережної ховають нижні поверхи."""
    return "".join(f'<circle cx="{x}" cy="{WATER - rnd.uniform(4, 10):.1f}" r="{rnd.uniform(6, 13):.1f}"/>'
                   for x in range(-4, W + 8, 9))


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
<title id="kn-t">Північний міст у Києві вночі: підсвічений пілон, ванти, ліхтарі й машини на мосту; на пагорбі — блакитна Андріївська церква з золотим декором і фунікулер, далі дзвіниця й телевежа; у панельках на березі по черзі вмикається й вимикається світло</title>
<defs>
  <linearGradient id="kn-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0B0D11"/><stop offset=".7" stop-color="#171B23"/><stop offset="1" stop-color="#262A2A"/></linearGradient>
  <linearGradient id="kn-haze" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#D4F34A" stop-opacity="0"/><stop offset="1" stop-color="#E9EDC9" stop-opacity=".09"/></linearGradient>
  <linearGradient id="kn-pylon" gradientUnits="userSpaceOnUse" x1="0" y1="{WATER}" x2="0" y2="{TOP}"><stop offset="0" stop-color="#F4F7E4"/><stop offset=".45" stop-color="#C9CDBF"/><stop offset="1" stop-color="#7C818C"/></linearGradient>
  <linearGradient id="kn-cable" gradientUnits="userSpaceOnUse" x1="0" y1="{TOP}" x2="0" y2="{DECK}"><stop offset="0" stop-color="#C9CDBF"/><stop offset="1" stop-color="#8A8F99"/></linearGradient>
  <radialGradient id="kn-flood" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#F4F7E4" stop-opacity=".55"/><stop offset="1" stop-color="#F4F7E4" stop-opacity="0"/></radialGradient>
  <linearGradient id="kn-beam" gradientUnits="userSpaceOnUse" x1="0" y1="{WATER}" x2="0" y2="{TOP-30}"><stop offset="0" stop-color="#E9EDC9" stop-opacity=".22"/><stop offset="1" stop-color="#E9EDC9" stop-opacity="0"/></linearGradient>
  <linearGradient id="kn-water" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#161A20"/><stop offset="1" stop-color="#090B0E"/></linearGradient>
  <linearGradient id="kn-fade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
  <linearGradient id="kn-gold" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#F3D27A"/><stop offset="1" stop-color="#A9802F"/></linearGradient>
  <linearGradient id="kn-stone" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#A9A493"/><stop offset="1" stop-color="#6E6A5E"/></linearGradient>
  <radialGradient id="kn-warm" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#F3D27A" stop-opacity=".16"/><stop offset="1" stop-color="#F3D27A" stop-opacity="0"/></radialGradient>
  <linearGradient id="kn-blue" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#9FD3E6"/><stop offset="1" stop-color="#4A8DB0"/></linearGradient>
  <linearGradient id="kn-dome" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#2C6656"/><stop offset=".45" stop-color="#5FA892"/><stop offset="1" stop-color="#244F45"/></linearGradient>
  <mask id="kn-refl-m" maskUnits="userSpaceOnUse" x="0" y="{WATER}" width="{W}" height="{H-WATER}"><rect y="{WATER}" width="{W}" height="{H-WATER}" fill="url(#kn-fade)"/></mask>
</defs>
<rect width="{W}" height="{H}" fill="url(#kn-sky)"/>
<g fill="#E7E5DE">{stars}</g>
<circle cx="822" cy="62" r="17" fill="#EEF0E4"/><circle cx="829" cy="56" r="15.5" fill="#0D0F13"/>
<rect y="{WATER-110}" width="{W}" height="110" fill="url(#kn-haze)"/>
{hills()}
{landmarks()}
{sky}
<g fill="#252A33">{"".join(dark)}</g>
<g fill="#D4F34A">{queues}</g>
<g fill="#101318">{trees()}</g>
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
