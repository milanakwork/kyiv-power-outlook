"""Колектор погоди Open-Meteo: прогноз на сьогодні й завтра для Києва.

Умови: безкоштовно для некомерційного використання, ліміт 10 000 викликів на
добу. На сторінці потрібна атрибуція «Weather data by Open-Meteo.com» (CC BY 4.0).

Кожен випуск прогнозу зберігається окремим рядком (forecast_issued_at), щоб
модель для дня D+1 бачила прогноз, зроблений у день D, а не фактичну погоду.
"""
from __future__ import annotations

import logging
import sqlite3

from src import config, db
from src.collectors.common import FetchError, fetch, iso, rel, save_raw, utc_now

log = logging.getLogger(__name__)
SOURCE = "weather"

DAILY_VARS = {
    "temperature_2m_min": "t_min",
    "temperature_2m_max": "t_max",
    "precipitation_sum": "precipitation_sum",
    "wind_speed_10m_max": "wind_speed_max",
    "cloud_cover_mean": "cloud_cover_mean",
}


def parse(payload: dict) -> list[dict]:
    """Чиста функція: відповідь Open-Meteo → рядки по днях.
    Якщо якоїсь змінної немає, у рядку буде None, а не помилка."""
    daily = payload.get("daily")
    if not isinstance(daily, dict) or "time" not in daily:
        raise ValueError("у відповіді немає блоку daily.time")
    rows = []
    for i, date in enumerate(daily["time"]):
        row = {"date": date}
        for api_name, col in DAILY_VARS.items():
            values = daily.get(api_name) or []
            row[col] = values[i] if i < len(values) else None
        rows.append(row)
    return rows


def collect(conn: sqlite3.Connection) -> bool:
    ts = utc_now()
    params = {
        "latitude": config.KYIV_LAT,
        "longitude": config.KYIV_LON,
        "daily": ",".join(DAILY_VARS),
        "timezone": config.TIMEZONE,
        "forecast_days": 8,  # тиждень наперед — для блоку «Тиждень» на сайті
    }
    try:
        resp = fetch(config.OPEN_METEO_URL, params=params)
        rows = parse(resp.json())
    except (FetchError, ValueError) as exc:
        log.error("Open-Meteo: %s", exc)
        db.log_fetch(conn, SOURCE, iso(ts), ok=False,
                     http_status=getattr(exc, "http_status", None), error=str(exc))
        return False

    raw_path = rel(save_raw(SOURCE, ts, resp.content))
    conn.executemany(
        "INSERT OR REPLACE INTO weather_daily (date, forecast_issued_at, t_min, t_max,"
        " precipitation_sum, wind_speed_max, cloud_cover_mean)"
        " VALUES (:date, :issued, :t_min, :t_max, :precipitation_sum, :wind_speed_max,"
        " :cloud_cover_mean)",
        [{**r, "issued": iso(ts)} for r in rows],
    )
    db.log_fetch(conn, SOURCE, iso(ts), ok=True, http_status=resp.status_code, raw_path=raw_path)
    log.info("Open-Meteo: %s", ", ".join(f"{r['date']} {r['t_min']}..{r['t_max']}°" for r in rows))
    return True


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with db.connect() as c:
        raise SystemExit(0 if collect(c) else 1)
