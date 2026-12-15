"""Запуск усіх колекторів за раз. Викликається з GitHub Actions кожні 30 хв.

- YASNO: щоразу.
- Погода: раз на WEATHER_EVERY_HOURS (Open-Meteo оновлює прогноз кілька разів на добу).
- Тривоги: раз на ALERTS_EVERY_HOURS. Беремо історію за місяць, тож частіше не
  треба, а ліміт історії в alerts.in.ua лише 2 запити на хвилину.

Падіння одного колектора не зупиняє інших. Код виходу 1, лише якщо не вдалося нічого.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime

from src import db
from src.collectors import alerts, weather, yasno
from src.collectors.common import utc_now

log = logging.getLogger("collect")
WEATHER_EVERY_HOURS = float(os.getenv("WEATHER_EVERY_HOURS", "3"))
ALERTS_EVERY_HOURS = float(os.getenv("ALERTS_EVERY_HOURS", "6"))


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
        ("weather", weather.collect, WEATHER_EVERY_HOURS),
        ("alerts", alerts.collect, ALERTS_EVERY_HOURS),
    ]
    results = {}
    with db.connect() as conn:
        for name, fn, every in plan:
            if every is not None and not due(conn, name, every):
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
