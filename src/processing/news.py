"""Що в новинах про удари по енергетиці: правила замість «чорної скриньки».

Новина вважається ударом по енергетиці, якщо в одному реченні є і об'єкт
енергетики (ТЕЦ, ТЕС, ГЕС, підстанція, енергооб'єкт, енергетична інфраструктура…),
і дія атаки (атака, удар, влучання, обстріл, пошкодження, знеструмлення…).
Відкидаємо: удари по Росії («уразили НПЗ у Тульській області»), суди й
корупційні справи («ексміністр енергетики», ВАКС), допомогу й форуми.

Масштаб: «Київ» (місто), «Київщина» (область) або «Україна» (інші регіони).

Ознаки для моделі (на момент прогнозу, лише новини ДО нього):
  news_kyiv_48h    — чи були новини про удар по енергетиці Києва/Київщини за 48 год;
  news_ua_24h      — скільки новин про удари по енергетиці України за добу (log).
"""
from __future__ import annotations

import math
import re
import sqlite3
from datetime import datetime, timedelta

# назви — як у data-post сторінки (Telegram пише їх малими літерами)
NEWS_CHANNELS = ("ukrpravda_news", "suspilne_kyiv")
NAMES = {"ukrpravda_news": "Українська правда", "suspilne_kyiv": "Суспільне Київ"}

OBJ = re.compile(r"\bТЕЦ|\bТЕС\b|\bГЕС\b|\bГАЕС\b|енергооб.?єкт|енергетичн\w*\s+(?:об.?єкт|інфраструктур|підприєм)|"
                 r"енергоінфраструктур|енергетик|підстанці|енергосистем|електромереж|об.?єкт\w*\s+енергетики", re.I)
ACT = re.compile(r"атак|удар|влуча|влучи|обстріл|уражен|пошкодж|вибух|приліт|прильот|знеструмл|руйнуван|зруйнов", re.I)
FOREIGN = re.compile(r"(?:в|у|на)\s+(?:території\s+)?(?:Росії|РФ|Бєлгородськ|Курськ|Брянськ|Тульськ|Москв|Ростовськ|Воронезьк|"
                     r"Смоленськ|Ленінградськ|Татарстан|Краснодарськ|Кримі|окупован)|тимчасово\s+окупован|"
                     r"(?:ЗСУ|Сили оборони|СБУ|ГУР|дрони СБУ|українські дрони|безпілотники)\s+(?:\w+\s+)?(?:уразил|атакувал|вразил|завдал)|"
                     r"російськ\w+\s+(?:НПЗ|нафтопереробн)|\bНПЗ\b", re.I)
NOISE = re.compile(r"ВАКС|НАБУ|САП\b|суд\b|застав|Галущенк|Мідас|форум|інвестиц|виділил|допомог|грант|ексміністр|"
                   r"закупівл|тендер|корупц|міністр\w*\s+енергетики|міністерств\w*\s+енергетики|з\s+початку\s+повномасштабного|"
                   r"загалом\s+з\s+початку", re.I)
FOOTER = re.compile(r"📰.*$|підписатися.*$|Суспільне\s+Київ\s*$", re.I | re.S)
KYIV_CITY = re.compile(r"(?<![А-Яа-яІіЇїЄєҐґ])(?:Києв|Київ(?!ськ\w*\s+област|щин)|столиц|столичн|Троєщин|Лівобережн|Лівого\s+берега|Лівому\s+березі)", re.I)
KYIV_REGION = re.compile(r"Київщин|Київськ\w*\s+област", re.I)
# «Пошкодження» буває й від негоди: потрібна ознака ворожої атаки в реченні чи заголовку
HOSTILE = re.compile(r"атак|удар|обстріл|влуча|прил[іе]т|прильот|ракет|дрон|шахед|ворог|росі|\bРФ\b|окупант|загарбник|бомб", re.I)
SENT = re.compile(r"(?<=[.!?])\s+")

# Розділ 10 плану: на сайті — лише загальні формулювання, без назв об'єктів і адрес.
# NAMED ловить конкретику: тип станції (ТЕЦ-6, Трипільська ТЕС…), підстанції, адреси.
NAMED = re.compile(r"\bТЕЦ|\bТЕС\b|\bГЕС\b|\bГАЕС\b|\bАЕС\b|\bПС\b|підстанці|котельн|"
                   r"вул\.|вулиц|просп|бульв|провул|\bбуд\.|ДТЕК\s+[А-ЯІЇЄҐ]\w+\s+(?:ТЕС|ТЕЦ)", re.I)
OUTAGE = re.compile(r"знеструм|без\s+світла|без\s+електро|відключ|без\s+тепла|без\s+води", re.I)
DAMAGED = re.compile(r"пошкодж|зруйн|руйнув|пожеж|влуча|влучи", re.I)


def summary(text: str) -> str:
    """Загальний опис події без назв: «Удар по енергетиці, є знеструмлення»."""
    if OUTAGE.search(text):
        return "Удар по енергетиці, є знеструмлення"
    if DAMAGED.search(text):
        return "Удар по енергетиці, є пошкодження"
    return "Удар по енергетиці"


def safe_quote(text: str) -> str | None:
    """Цитата, якщо в ній немає назв об'єктів чи адрес; інакше None."""
    return None if NAMED.search(text) else text


def classify(text: str) -> dict | None:
    """None — не про удар по енергетиці; інакше {scope, quote}."""
    text = FOOTER.sub("", text).strip()   # підпис каналу («📰 підписатися», «Суспільне Київ») — не про подію
    if FOREIGN.search(text):
        return None
    sents = [x for x in SENT.split(text) if x.strip()]
    for s in sents:
        head = sents[0] if sents else ""
        if OBJ.search(s) and ACT.search(s) and not NOISE.search(s) and (HOSTILE.search(s) or HOSTILE.search(head)):
            # Де саме: у самому реченні або в заголовку (першому реченні) допису
            where = s + " " + (sents[0] if sents else "")
            scope = "kyiv" if KYIV_CITY.search(where) else "kyiv_region" if KYIV_REGION.search(where) else "ukraine"
            return {"scope": scope, "quote": " ".join(s.split())[:220]}
    return None


def _posts(conn: sqlite3.Connection, a: datetime, b: datetime):
    q = ",".join("?" * len(NEWS_CHANNELS))
    return conn.execute(
        f"SELECT channel, post_id, posted_at, text FROM tg_posts WHERE channel IN ({q})"
        " AND posted_at > ? AND posted_at <= ? ORDER BY posted_at DESC",
        (*NEWS_CHANNELS, a.strftime("%Y-%m-%dT%H:%M:%SZ"), b.strftime("%Y-%m-%dT%H:%M:%SZ")),
    ).fetchall()


def features(conn: sqlite3.Connection, now: datetime) -> tuple[float, float]:
    kyiv = any((c := classify(r[3])) and c["scope"] != "ukraine" for r in _posts(conn, now - timedelta(hours=48), now))
    ua = sum(1 for r in _posts(conn, now - timedelta(hours=24), now) if classify(r[3]))
    return (1.0 if kyiv else 0.0), math.log1p(ua)


def latest(conn: sqlite3.Connection, now: datetime, hours: int = 48, limit: int = 4) -> list[dict]:
    """Для сайту: свіжі удари по енергетиці (Київ і область — першими).

    Без цитат: лише масштаб, загальний опис і посилання на новину (розділ 10 плану).
    Не більше одного рядка на масштаб."""
    # Один рядок на масштаб (Київ / Київщина / інші регіони): найсерйозніший опис,
    # посилання на найсвіжіший допис і скільки всього було повідомлень.
    rank = {"Удар по енергетиці": 0, "Удар по енергетиці, є пошкодження": 1, "Удар по енергетиці, є знеструмлення": 2}
    out: dict[str, dict] = {}
    for ch, pid, posted, text in _posts(conn, now - timedelta(hours=hours), now):   # від свіжих до старих
        c = classify(text)
        if not c:
            continue
        sm = summary(FOOTER.sub("", text))
        o = out.get(c["scope"])
        if o:
            o["count"] += 1
            if rank[sm] > rank[o["summary"]]:
                o["summary"] = sm
            continue
        out[c["scope"]] = {"scope": c["scope"], "summary": sm, "posted_at": posted, "count": 1,
                           "source": NAMES.get(ch, ch), "link": f"https://t.me/{ch}/{pid}"}
    order = {"kyiv": 0, "kyiv_region": 1, "ukraine": 2}
    return sorted(out.values(), key=lambda x: order[x["scope"]])[:limit]   # у межах масштабу — свіжіші вище
