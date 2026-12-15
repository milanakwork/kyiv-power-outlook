"""Запуск усіх колекторів за раз. Викликається з GitHub Actions.

Погоду беремо не щоразу: Open-Meteo оновлює прогноз кілька разів на добу, тому
досить раз на 3 години (WEATHER_EVERY_HOURS). Падіння одного колектора не
зупиняє інших; код виходу 1, лише якщо не вдалося нічого.
"""
from __future__ import annotations

import logging
import os

from src import db
from src.collectors import weather, yasno
from src.collectors.common import utc_now

log = logging.getLogger("collect")
WEATHER_EVERY_HOURS = int(os.getenv("WEATHER_EVERY_HOURS", "3"))


def weather_due(conn) -> bool:
    row = conn.execute(
        "SELECT MAX(ts_fetched) AS last FROM fetch_log WHERE source='weather' AND ok=1"
    ).fetchone()
    if not row["last"]:
        return True
    from datetime import datetime
    last = datetime.fromisoformat(row["last"].replace("Z", "+00:00"))
    return (utc_now() - last).total_seconds() >= WEATHER_EVERY_HOURS * 3600 - 300


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    results = {}
    with db.connect() as conn:
        for name, fn in (("yasno", yasno.collect),):
            try:
                results[name] = fn(conn)
            except Exception:  # останній рубіж: лог і далі
                log.exception("колектор %s упав", name)
                results[name] = False
        if weather_due(conn):
            try:
                results["weather"] = weather.collect(conn)
            except Exception:
                log.exception("колектор weather упав")
                results["weather"] = False
    log.info("підсумок: %s", results)
    return 0 if any(results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
