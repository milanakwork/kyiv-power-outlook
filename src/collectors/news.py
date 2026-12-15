"""Новини відкритих українських медіа про удари по енергетиці (публічні Telegram-канали).

Джерела — офіційні канали редакцій, читаємо публічний веб-перегляд t.me/s/<канал>
без ключа й без входу:
  - Українська правда   (@ukrpravda_news) — загальноукраїнські новини
  - Суспільне Київ      (@suspilne_kyiv)  — київські новини
Forbes.ua не має публічного каналу чи RSS, які можна прочитати без входу.

Наживо: остання сторінка кожного каналу (~20 дописів) кожні 10 хв.
Історія: гортаємо канал назад хронологічно (?before=<id>) — пошук ?q= віддає
лише ~20 найрелевантніших результатів і не гортається, тож для чесної історії
(усі новини, а не вибрані) він не годиться. Тексти зберігаємо як є в tg_posts;
що в них про удари по енергетиці, вирішує src/processing/news.py.

    python -m src.collectors.news                       # останні новини
    python -m src.collectors.news --backfill 2026-01-01 # історія (можна частинами)
"""
from __future__ import annotations

import argparse
import logging
import sqlite3
import time

from src import db
from src.collectors.common import FetchError, fetch, iso, utc_now
from src.collectors.telegram import parse, store

log = logging.getLogger(__name__)
SOURCE = "news"
CHANNELS = ("ukrpravda_news", "suspilne_kyiv")


def page(channel: str, before: int | None = None, q: str | None = None) -> str:
    params = {}
    if q:
        params["q"] = q
    if before:
        params["before"] = before
    return fetch(f"https://t.me/s/{channel}", params=params or None).text


def collect(conn: sqlite3.Connection) -> bool:
    ts = utc_now()
    ok_any = False
    for ch in CHANNELS:
        try:
            posts = parse(page(ch))
            if not posts:
                raise FetchError("сторінка без дописів")
        except FetchError as exc:
            log.error("новини %s: %s", ch, exc)
            db.log_fetch(conn, SOURCE, iso(ts), ok=False, error=f"{ch}: {exc}")
            continue
        n = store(conn, posts)
        db.log_fetch(conn, SOURCE, iso(ts), ok=True, http_status=200)
        log.info("новини %s: %d дописів, змінено %d", ch, len(posts), n)
        ok_any = True
    return ok_any


def backfill(conn: sqlite3.Connection, since: str, pause: float = 0.7, pages: int = 3000) -> dict:
    """Догортає історію назад від НАЙСТАРІШОГО вже збереженого допису каналу —
    тож можна запускати частинами (у CI: по `pages` сторінок за запуск), доки
    не дійдемо до `since`. Повертає {канал: чи дійшли до since}."""
    done = {}
    for ch in CHANNELS:
        row = conn.execute("SELECT MIN(post_id), MIN(posted_at) FROM tg_posts WHERE channel = ?", (ch,)).fetchone()
        before, oldest = row
        if oldest and oldest[:10] < since:
            done[ch] = True
            continue
        n, reached = 0, False
        for _ in range(pages):
            try:
                posts = parse(page(ch, before))
            except FetchError as exc:
                log.warning("новини %s: %s", ch, exc)
                break
            if not posts:
                reached = True
                break
            n += store(conn, posts)
            low = min(posts, key=lambda p: p["post_id"])
            before = low["post_id"]
            if low["posted_at"][:10] < since:
                reached = True
                break
            time.sleep(pause)
        log.info("новини %s: історія — змінено %d, дійшли до %s: %s", ch, n, since, reached)
        done[ch] = reached
    return done


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", metavar="YYYY-MM-DD")
    ap.add_argument("--pages", type=int, default=3000)
    a = ap.parse_args()
    with db.connect() as c:
        backfill(c, a.backfill, pages=a.pages) if a.backfill else collect(c)
