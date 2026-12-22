"""Офіційні повідомлення з публічних Telegram-каналів (веб-перегляд t.me/s/…).

- Укренерго: щовечора «Завтра, <дата>… графіки погодинних відключень (від X до
  Y черг)» — офіційний прогноз режиму на завтра; зранку — наслідки атак
  («знеструмлена частина споживачів у м. Києві…»).
- КМДА (офіційний канал): київські новини, зокрема про екстрені відключення.
- ДТЕК: прямо пише, коли екстрені відключення в Києві почалися й коли їх скасували
  (мітки днів — src/processing/outcomes_from_dtek.py).

Без ключа й без входу: публічна сторінка t.me/s/<канал> показує останні ~20
дописів; старіші — через ?before=<id>. Запитуємо ввічливо (пауза між сторінками).
Текст дописів зберігаємо як є (сирі дані); розбирає їх src/processing/announcements.py.

    python -m src.collectors.telegram --backfill 2026-01-01   # дозібрати історію Укренерго
"""
from __future__ import annotations

import argparse
import html
import logging
import re
import sqlite3
import time

from src import config, db
from src.collectors.common import FetchError, fetch, iso, rel, save_raw, utc_now

log = logging.getLogger(__name__)
SOURCE = "telegram"
CHANNELS = ("Ukrenergo", "KyivCityOfficial", "dtek_ua")

POST_RE = re.compile(r'data-post="([^"/]+)/(\d+)"(.*?)(?=data-post="|\Z)', re.S)
TEXT_RE = re.compile(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', re.S)
TIME_RE = re.compile(r'<time datetime="([^"]+)"')


def clean(fragment: str) -> str:
    t = re.sub(r"<br\s*/?>", "\n", fragment)
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    t = t.replace("⁠", "").replace("\xa0", " ")
    return re.sub(r"[ \t]+\n", "\n", t).strip()


def parse(page: str) -> list[dict]:
    """Сторінка t.me/s/<канал> → [{channel, post_id, posted_at, text}]. Дописи без тексту пропускаємо."""
    out = []
    for m in POST_RE.finditer(page):
        body = m.group(3)
        t, d = TEXT_RE.search(body), TIME_RE.search(body)
        if not t or not d:
            continue
        posted = d.group(1).replace("+00:00", "Z")
        out.append({"channel": m.group(1), "post_id": int(m.group(2)), "posted_at": posted,
                    "text": clean(t.group(1))})
    return out


def store(conn: sqlite3.Connection, posts: list[dict]) -> int:
    before = conn.total_changes
    conn.executemany(
        "INSERT INTO tg_posts (channel, post_id, posted_at, text) VALUES (:channel, :post_id, :posted_at, :text)"
        " ON CONFLICT(channel, post_id) DO UPDATE SET text = excluded.text",  # допис могли відредагувати
        posts,
    )
    conn.commit()
    return conn.total_changes - before


def page(channel: str, before: int | None = None) -> tuple[str, bytes]:
    url = f"https://t.me/s/{channel}"
    resp = fetch(url, params={"before": before} if before else None)
    return resp.text, resp.content


def collect(conn: sqlite3.Connection) -> bool:
    ts = utc_now()
    ok_any = False
    for ch in CHANNELS:
        try:
            text, raw = page(ch)
            posts = parse(text)
            if not posts:
                raise FetchError("сторінка без дописів — змінилася розмітка?")
        except FetchError as exc:
            log.error("Telegram %s: %s", ch, exc)
            db.log_fetch(conn, SOURCE, iso(ts), ok=False, error=f"{ch}: {exc}")
            continue
        path = save_raw(f"{SOURCE}/{ch}", ts, raw, ext="html", compress=True)
        n = store(conn, posts)
        db.log_fetch(conn, SOURCE, iso(ts), ok=True, http_status=200, raw_path=rel(path))
        log.info("Telegram %s: %d дописів, змінено %d", ch, len(posts), n)
        ok_any = True
    return ok_any


def backfill(conn: sqlite3.Connection, channel: str, since: str, pause: float = 1.0, max_pages: int = 200) -> int:
    """Гортаємо канал назад, доки не дійдемо до дати `since` (YYYY-MM-DD)."""
    before, total = None, 0
    for _ in range(max_pages):
        text, _ = page(channel, before)
        posts = parse(text)
        if not posts:
            break
        total += store(conn, posts)
        oldest = min(posts, key=lambda p: p["post_id"])
        if oldest["posted_at"][:10] < since:
            break
        before = oldest["post_id"]
        time.sleep(pause)
    log.info("Telegram %s: історія до %s, змінено %d", channel, since, total)
    return total


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", metavar="YYYY-MM-DD")
    ap.add_argument("--channel", default="Ukrenergo")
    a = ap.parse_args()
    with db.connect() as c:
        if a.backfill:
            backfill(c, a.channel, a.backfill)
        else:
            collect(c)
