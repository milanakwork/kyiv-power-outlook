"""Де підзарядитися: офіційні пункти незламності Києва (КМДА, відкриті дані, CC BY).

Джерело: шар «Пункти обігріву» сервісу stiykist на gis.kyivcity.gov.ua
(набір «Дані про розташування пунктів обігріву (пунктів незламності) в місті
Києві» на data.gov.ua). Це ТРЦ, кафе, громадські місця, заклади освіти тощо,
у кожного є поля «генератор», «зарядка», «інтернет», графік роботи.

Чого тут немає і не буде: приватних домівок. Лише публічні місця з офіційного
переліку. Наявність світла саме зараз перелік не гарантує: це місця, які мають
працювати під час відключень.

Оновлюємо раз на добу: перелік змінюється рідко.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
import sqlite3

from src import config, db
from src.collectors.common import FetchError, fetch, iso, rel, save_raw, utc_now

log = logging.getLogger(__name__)
SOURCE = "places"

# Короткі групи для фільтрів на карті
KIND = {
    "ТРЦ та магазини": "mall",
    "Кафе та ресторани": "cafe",
    "Громадські місця": "public",
    "Заклади культури": "public",
    "АЗС": "fuel",
    "Заклади освіти": "edu",
}


RESIDENTIAL = re.compile(r"ОСББ|ЖБК|[Кк]ооператив")


def yes(v) -> bool:
    return str(v).strip().lower() == "так"


def edited(ms) -> str | None:
    """last_edited_date з ArcGIS (мілісекунди) → 'YYYY-MM-DD' або None."""
    try:
        return datetime.fromtimestamp(int(ms) / 1000, timezone.utc).date().isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def parse(geojson: dict) -> list[dict]:
    """Лише чинні пункти (actual = 1) з координатами в межах Києва й зарядкою."""
    out = []
    for f in geojson.get("features", []):
        p = f.get("properties") or {}
        geom = f.get("geometry") or {}
        coords = geom.get("coordinates") or [p.get("long"), p.get("lat")]
        try:
            lon, lat = float(coords[0]), float(coords[1])
        except (TypeError, ValueError, IndexError):
            continue
        if p.get("actual") != 1 or not (50.2 < lat < 50.6 and 30.2 < lon < 30.9):
            continue
        if not yes(p.get("charge")):
            continue
        if RESIDENTIAL.search(p.get("name_po") or ""):
            continue  # ОСББ і ЖБК — житлові будинки; домівок на карті не показуємо
        out.append({
            "id": p.get("globalid") or str(p.get("objectid")),
            "name": (p.get("name_po") or "").strip() or "Пункт незламності",
            "type": p.get("type_po") or "",
            "kind": KIND.get(p.get("type_po") or "", "other"),
            "district": p.get("district") or "",
            "address": (p.get("address") or "").strip(),
            "hours": (p.get("working_time") or "").strip(),
            "allday": p.get("timeworkfilter") == "Цілодобово",
            "generator": yes(p.get("generator")),
            "internet": yes(p.get("internet")),
            "heater": yes(p.get("heater")),
            "water": yes(p.get("water")),
            "ramp": yes(p.get("pandus")),
            "edited": edited(p.get("last_edited_date")),
            "lat": round(lat, 6), "lon": round(lon, 6),
        })
    return out


def store(conn: sqlite3.Connection, places: list[dict], ts: str) -> None:
    """Перелік повністю замінюємо: пункт, якого більше немає в джерелі, зникає й з карти."""
    conn.execute("DELETE FROM places")
    conn.executemany(
        "INSERT INTO places (id, fetched_at, data) VALUES (?, ?, ?)",
        [(p["id"], ts, json.dumps(p, ensure_ascii=False)) for p in places],
    )
    conn.commit()


def outdated(conn: sqlite3.Connection) -> bool:
    """Збережений перелік записаний старішою версією колектора (без дат або з ОСББ)."""
    rows = [r[0] for r in conn.execute("SELECT data FROM places")]
    if not rows:
        return False
    return '"edited"' not in rows[0] or any(RESIDENTIAL.search(json.loads(r)["name"]) for r in rows)


def load(conn: sqlite3.Connection) -> list[dict]:
    return [json.loads(r[0]) for r in conn.execute("SELECT data FROM places ORDER BY id")]


def collect(conn: sqlite3.Connection) -> bool:
    ts = utc_now()
    params = {"where": "1=1", "outFields": "*", "returnGeometry": "true", "outSR": "4326", "f": "geojson"}
    try:
        resp = fetch(config.PLACES_URL, params=params)
        data = resp.json()
        places = parse(data)
    except (FetchError, ValueError) as exc:
        log.error("пункти незламності: %s", exc)
        db.log_fetch(conn, SOURCE, iso(ts), ok=False, error=str(exc))
        return False
    if len(places) < 100:  # захист: зламана відповідь не має стерти карту
        msg = f"підозріло мало пунктів: {len(places)}"
        log.error(msg)
        db.log_fetch(conn, SOURCE, iso(ts), ok=False, error=msg)
        return False
    path = save_raw(SOURCE, ts, resp.content, compress=True)
    store(conn, places, iso(ts))
    db.log_fetch(conn, SOURCE, iso(ts), ok=True, http_status=resp.status_code, raw_path=rel(path))
    log.info("пункти незламності: %d із зарядкою", len(places))
    return True
