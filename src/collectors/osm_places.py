"""Кафе, ресторани, коворкінги й ТРЦ Києва з OpenStreetMap (ODbL), для карти.

Навіщо: офіційний перелік пунктів незламності містить лише заклади, які самі
зареєструвалися в місті, тож багато знайомих кафе там немає. OpenStreetMap
показує, що заклад існує, але НЕ знає, чи є там генератор. На карті ці місця
позначені окремо й з чесним попередженням.

Лише публічні заклади (amenity=cafe/restaurant/fast_food/coworking_space,
shop=mall), жодних житлових будинків. Оновлення раз на добу через Overpass API
(кілька дзеркал, бо сервери бувають перевантажені).
"""
from __future__ import annotations

import gzip
import json
import logging
from pathlib import Path
import sqlite3

import requests

from src import config, db
from src.collectors.common import iso, rel, save_raw, utc_now

log = logging.getLogger(__name__)
SOURCE = "osm_places"
BBOX = "50.21,30.23,50.59,30.83"
QUERY = (
    "[out:json][timeout:180];("
    f'nwr["amenity"~"^(cafe|restaurant|fast_food|coworking_space)$"]({BBOX});'
    f'nwr["shop"="mall"]({BBOX});'
    ");out center tags;"
)
TYPE = {"cafe": "Кафе", "restaurant": "Ресторан", "fast_food": "Фастфуд",
        "coworking_space": "Коворкінг", "mall": "ТРЦ"}
KIND = {"cafe": "cafe", "restaurant": "cafe", "fast_food": "cafe", "coworking_space": "public", "mall": "mall"}


def parse(data: dict) -> list[dict]:
    out = []
    for e in data.get("elements", []):
        t = e.get("tags") or {}
        name = (t.get("name:uk") or t.get("name") or "").strip()
        what = t.get("shop") if t.get("shop") == "mall" else t.get("amenity")
        lat = e.get("lat", (e.get("center") or {}).get("lat"))
        lon = e.get("lon", (e.get("center") or {}).get("lon"))
        if not name or what not in TYPE or lat is None or lon is None:
            continue  # без назви людина місце не знайде — пропускаємо
        street, house = t.get("addr:street"), t.get("addr:housenumber")
        out.append({
            "id": f"osm:{e['type'][0]}{e['id']}",
            "name": name, "type": TYPE[what], "kind": KIND[what],
            "address": ", ".join(x for x in (street, house) if x),
            "hours": t.get("opening_hours", ""),
            "lat": round(float(lat), 6), "lon": round(float(lon), 6),
        })
    return out


def store(conn: sqlite3.Connection, places: list[dict], ts: str) -> None:
    conn.execute("DELETE FROM osm_places")
    conn.executemany("INSERT INTO osm_places (id, fetched_at, data) VALUES (?, ?, ?)",
                     [(p["id"], ts, json.dumps(p, ensure_ascii=False)) for p in places])
    conn.commit()


def load(conn: sqlite3.Connection) -> list[dict]:
    return [json.loads(r[0]) for r in conn.execute("SELECT data FROM osm_places ORDER BY id")]


SEED = Path(__file__).resolve().parents[1] / "seed" / "osm_places.json.gz"


def seed(conn: sqlite3.Connection) -> int:
    """Запасний знімок у репозиторії: якщо Overpass недоступний, а таблиця ще
    порожня, карта все одно покаже заклади (з датою знімка)."""
    if conn.execute("SELECT COUNT(*) FROM osm_places").fetchone()[0] or not SEED.exists():
        return 0
    with gzip.open(SEED, "rt", encoding="utf-8") as f:
        snap = json.load(f)
    store(conn, snap["places"], snap["fetched_at"])
    log.info("OpenStreetMap недоступний: узяли знімок від %s (%d місць)", snap["fetched_at"], len(snap["places"]))
    return len(snap["places"])


def collect(conn: sqlite3.Connection) -> bool:
    ts = utc_now()
    last = None
    for url in config.OVERPASS_URLS:
        try:
            resp = requests.post(url, data={"data": QUERY}, timeout=240,
                                 headers={"User-Agent": config.USER_AGENT})
            data = resp.json()  # дзеркало з помилкою віддає HTML — це теж ValueError
            places = parse(data)
            if len(places) < 1000:
                raise ValueError(f"підозріло мало місць: {len(places)}")
            break
        except (requests.RequestException, ValueError) as exc:
            last = f"{url}: {exc}"
            log.warning("OpenStreetMap, %s", last)
    else:
        db.log_fetch(conn, SOURCE, iso(ts), ok=False, error=str(last))
        seed(conn)
        return False
    path = save_raw(SOURCE, ts, resp.content, compress=True)
    store(conn, places, iso(ts))
    db.log_fetch(conn, SOURCE, iso(ts), ok=True, http_status=resp.status_code, raw_path=rel(path))
    log.info("OpenStreetMap: %d кафе, ресторанів і ТРЦ", len(places))
    return True
