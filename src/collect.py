"""Запуск усіх колекторів за раз. Викликається з GitHub Actions кожні 30 хв.

- YASNO: щоразу.
- Погода: раз на WEATHER_EVERY_HOURS (Open-Meteo оновлює прогноз кілька разів на добу).
- Укренерго й КМДА (Telegram): кожен запуск — офіційний план на завтра й новини Києва.
- Тривоги: відкритий датасет, раз на SIRENS_EVERY_HOURS (він оновлюється щодоби).
- Пункти незламності (карта «Де підзарядитися»): раз на PLACES_EVERY_HOURS.
  Колектор alerts.in.ua лишається в коді, але вимкнений: він потребує токена.

Падіння одного колектора не зупиняє інших. Код виходу 1, лише якщо не вдалося нічого.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime

from src import db
from src.collectors import news, osm_places, places, sirens, telegram, weather, yasno
from src.collectors.common import utc_now

log = logging.getLogger("collect")
WEATHER_EVERY_HOURS = float(os.getenv("WEATHER_EVERY_HOURS", "3"))
SIRENS_EVERY_HOURS = float(os.getenv("SIRENS_EVERY_HOURS", "6"))
PLACES_EVERY_HOURS = float(os.getenv("PLACES_EVERY_HOURS", "24"))


def due(conn, source: str, every_hours: float) -> bool:
    """Чи минуло every_hours від останнього вдалого запиту до джерела.
    5 хв запасу: розклад GitHub запускає не точно о :00 і :30."""
    row = conn.execute(
        "SELECT MAX(ts_fetched) AS last FROM fetch_log WHERE source=? AND ok=1", (source,)
    ).fetchone()
    if not row["last"]:
        return True
    last = datetime.fromisoformat(row["last"].replace("Z", "+00:00"))
    return (utc_now() - last).total_seconds() >= every_hours * 3600 - 300


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    plan = [
        ("yasno", yasno.collect, None),
        ("telegram", telegram.collect, None),
        ("news", news.collect, None),
        ("weather", weather.collect, WEATHER_EVERY_HOURS),
        ("sirens", sirens.collect, SIRENS_EVERY_HOURS),
        ("places", places.collect, PLACES_EVERY_HOURS),
        ("osm_places", osm_places.collect, PLACES_EVERY_HOURS),
    ]
    results = {}
    with db.connect() as conn:
        for name, fn, every in plan:
            stale = name == "places" and places.outdated(conn)  # новий формат — оновити одразу
            if every is not None and not stale and not due(conn, name, every):
                continue
            try:
                result = fn(conn)
            except Exception:  # останній рубіж: лог і далі
                log.exception("колектор %s упав", name)
                result = False
            if result is not None:  # None = пропущено (наприклад, немає токена)
                results[name] = result
    log.info("підсумок: %s", results)
    return 0 if any(results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
