"""Колектор тривог з відкритого датасету Vadimkin/ukrainian-air-raid-sirens-dataset.

Чому він, а не API: датасет відкритий (MIT), без ключів і заявок, з історією
Києва від 15.03.2022. Мінус: оновлюється раз на добу, тож тривоги останніх
годин можуть з'явитися із запізненням. На сайті це підписано.

Файл великий (~22 МБ на всю Україну), тому зберігаємо лише рядки Києва,
стиснуті gzip, і завантажуємо не частіше за SIRENS_EVERY_HOURS.

Прогалини: офіційний файл стояв від 6 вересня до 1 листопада 2026 (автори знають,
див. README датасету). Без записів «годин тривог за тиждень» виходило 0, тобто модель
вчилася, що було тихо. Такі прогалини закриваємо волонтерським файлом того ж
датасету й позначаємо level='volunteer'; коли офіційні записи з'являться, наші
заміни прибираються самі.
"""
from __future__ import annotations

import csv
import io
import logging
import sqlite3
from datetime import datetime, timedelta

from src import config, db
from src.collectors.common import FetchError, fetch, iso, norm_ts, rel, save_raw, utc_now

log = logging.getLogger(__name__)
SOURCE = "sirens"
FIELDS = ["oblast", "raion", "hromada", "level", "started_at", "finished_at",
          "source", "alert_level", "alert_level_source"]


def parse(text: str, region: str = config.SIRENS_REGION) -> list[dict]:
    """Чиста функція: CSV датасету → тривоги одного регіону в нашому форматі UTC."""
    reader = csv.DictReader(io.StringIO(text))
    missing = {"oblast", "started_at", "finished_at"} - set(reader.fieldnames or [])
    if missing:
        raise ValueError(f"у CSV немає колонок: {', '.join(sorted(missing))}")
    rows = []
    for r in reader:
        if r["oblast"] != region:
            continue
        rows.append({
            "started_at": norm_ts(r["started_at"].replace(" ", "T")),
            "finished_at": norm_ts(r["finished_at"].replace(" ", "T")) if r["finished_at"] else None,
            "level": r.get("level") or None,
            "alert_level": r.get("alert_level") or None,
        })
    return rows


def store(conn: sqlite3.Connection, rows: list[dict]) -> int:
    """Upsert за часом початку: датасет перезаписується щодня, і кінець тривоги
    може з'явитися пізніше, ніж її початок."""
    before = conn.total_changes
    conn.executemany(
        "INSERT INTO sirens (started_at, finished_at, level, alert_level)"
        " VALUES (:started_at, :finished_at, :level, :alert_level)"
        " ON CONFLICT(started_at) DO UPDATE SET finished_at=excluded.finished_at,"
        " level=excluded.level, alert_level=excluded.alert_level",
        rows,
    )
    conn.commit()
    return conn.total_changes - before


FILL_LEVEL = "volunteer"
FILL_SINCE = "2025-12-24"           # найраніший тиждень, який бачить модель (вечір 1 січня 2026)
GAP = timedelta(days=5)             # у Києві стільки тиші поспіль у ці місяці не буває


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def gaps(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """Проміжки між сусідніми офіційними тривогами, довші за GAP. Кінець ряду сюди
    не входить: останні дні закриває канал КМДА (processing/live_alerts.py)."""
    rows = conn.execute("SELECT started_at, COALESCE(finished_at, started_at) FROM sirens"
                        " WHERE started_at >= ? AND COALESCE(level, '') != ? ORDER BY started_at",
                        (FILL_SINCE, FILL_LEVEL)).fetchall()
    return [(a[1], b[0]) for a, b in zip(rows, rows[1:]) if _dt(b[0]) - _dt(a[1]) > GAP]


def parse_fill(text: str, region: str = config.SIRENS_REGION) -> list[dict]:
    """Волонтерський CSV → той самий формат. naive=True (відбій не оголошено, кінець
    умовно через 30 хв) пропускаємо: тривалість там вигадана."""
    reader = csv.DictReader(io.StringIO(text))
    missing = {"region", "started_at", "finished_at"} - set(reader.fieldnames or [])
    if missing:
        raise ValueError(f"у волонтерському CSV немає колонок: {', '.join(sorted(missing))}")
    return [{"started_at": norm_ts(r["started_at"].replace(" ", "T")),
             "finished_at": norm_ts(r["finished_at"].replace(" ", "T")),
             "level": FILL_LEVEL, "alert_level": r.get("alert_level") or None}
            for r in reader
            if r["region"] == region and r["finished_at"] and r.get("naive") != "True"]


def fill(conn: sqlite3.Connection, load) -> int:
    """Закрити прогалини. load() → текст волонтерського CSV; викликаємо, лише якщо
    є ще не закрита прогалина, щоб не качати файл щоразу. Повертає, скільки додано."""
    holes = gaps(conn)
    ours = [r[0] for r in conn.execute("SELECT started_at FROM sirens WHERE level = ?", (FILL_LEVEL,))]
    stale = [(s,) for s in ours if not any(a < s < b for a, b in holes)]
    conn.executemany("DELETE FROM sirens WHERE started_at = ?", stale)
    conn.commit()
    todo = [(a, b) for a, b in holes if not any(a < s < b for s in ours)]
    if not todo:
        return 0
    rows = [r for r in parse_fill(load())
            if any(a < r["started_at"] and r["finished_at"] <= b for a, b in todo)]
    store(conn, rows)
    return len(rows)


def collect(conn: sqlite3.Connection) -> bool:
    ts = utc_now()
    try:
        resp = fetch(config.SIRENS_URL)
        rows = parse(resp.content.decode("utf-8"))
    except (FetchError, ValueError, UnicodeDecodeError) as exc:
        log.error("датасет тривог: %s", exc)
        db.log_fetch(conn, SOURCE, iso(ts), ok=False,
                     http_status=getattr(exc, "http_status", None), error=str(exc))
        return False
    if not rows:
        msg = f"у датасеті немає рядків для «{config.SIRENS_REGION}»"
        log.error(msg)
        db.log_fetch(conn, SOURCE, iso(ts), ok=False, http_status=resp.status_code, error=msg)
        return False

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    raw_path = rel(save_raw(SOURCE, ts, buf.getvalue().encode(), ext="csv", compress=True))
    changed = store(conn, rows)
    db.log_fetch(conn, SOURCE, iso(ts), ok=True, http_status=resp.status_code, raw_path=raw_path)
    log.info("тривоги: %d рядків Києва, змінено %d, остання %s",
             len(rows), changed, max(r["started_at"] for r in rows))
    try:  # заміна не обов'язкова: без неї офіційні записи однаково збережено
        added = fill(conn, lambda: fetch(config.SIRENS_FILL_URL).content.decode("utf-8"))
        if added:
            log.info("тривоги: прогалину закрито %d волонтерськими записами", added)
    except (FetchError, ValueError, UnicodeDecodeError) as exc:
        log.warning("волонтерський датасет тривог: %s", exc)
    return True


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with db.connect() as c:
        raise SystemExit(0 if collect(c) else 1)
