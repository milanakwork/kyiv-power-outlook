"""Колектор тривог з відкритого датасету Vadimkin/ukrainian-air-raid-sirens-dataset.

Чому він, а не API: датасет відкритий (MIT), без ключів і заявок, з історією
Києва від 15.03.2022. Мінус: оновлюється раз на добу, тож тривоги останніх
годин можуть з'явитися із запізненням. На сайті це підписано.

Файл великий (~22 МБ на всю Україну), тому зберігаємо лише рядки Києва,
стиснуті gzip, і завантажуємо не частіше за SIRENS_EVERY_HOURS.
"""
from __future__ import annotations

import csv
import io
import logging
import sqlite3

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
    return True


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with db.connect() as c:
        raise SystemExit(0 if collect(c) else 1)
