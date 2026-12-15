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
KYIV_CITY = re.compile(r"(?<![А-Яа-яІіЇїЄєҐґ])(?:Києв|Київ(?!ськ\w*\s+област|щин)|столиц)", re.I)
KYIV_REGION = re.compile(r"Київщин|Київськ\w*\s+област", re.I)
# «Пошкодження» буває й від негоди: потрібна ознака ворожої атаки в реченні чи заголовку
HOSTILE = re.compile(r"атак|удар|обстріл|влуча|прил[іе]т|прильот|ракет|дрон|шахед|ворог|росі|\bРФ\b|окупант|загарбник|бомб", re.I)
SENT = re.compile(r"(?<=[.!?])\s+")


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
    """Для сайту: свіжі новини про удари по енергетиці (Київ і область — першими)."""
    out, seen = [], set()
    for ch, pid, posted, text in _posts(conn, now - timedelta(hours=hours), now):
        c = classify(text)
        if not c:
            continue
        key = c["quote"][:60]
        if key in seen:
            continue
        seen.add(key)
        out.append({"scope": c["scope"], "quote": c["quote"], "posted_at": posted, "source": NAMES.get(ch, ch),
                    "link": f"https://t.me/{ch}/{pid}"})
    order = {"kyiv": 0, "kyiv_region": 1, "ukraine": 2}
    out.sort(key=lambda x: (order[x["scope"]], x["posted_at"]), reverse=False)
    out.sort(key=lambda x: order[x["scope"]])
    return out[:limit]
