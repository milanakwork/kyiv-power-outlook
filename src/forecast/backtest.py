"""Бектест walk-forward: як прогнози спрацювали б на минулих днях.

Для кожного дня D, для якого відомий результат (outcomes) і відомий
результат напередодні D−1, робимо прогноз так, ніби зараз вечір D−1
(20:00 за Києвом), і порівнюємо з тим, що сталося в D.

Порівнюємо два підходи:
- інерція «завтра як сьогодні» (baseline з плану): ризик 100%, якщо
  екстрені були в D−1, інакше 0%;
- формула heuristic-v0 з model.py — та сама, що працює на сайті.

Чого бектест НЕ бачить: зміни графіка YASNO (їх історії не існує, ознака = 0)
і погоду, якої ще не знали (беремо архів прогнозів Open-Meteo, а не факт).

Метрики (план, розділ 9): recall і precision для класу «екстрені»,
Brier score, окремо — чи впіймали день ПОЧАТКУ епізоду.

    python -m src.forecast.backtest
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, time, timedelta, timezone

from src import config, db
from src.collectors.common import FetchError, fetch
from src.forecast import model

log = logging.getLogger(__name__)
ISSUED_MARK = "hist"  # позначка в weather_daily: прогноз з архіву Open-Meteo


def backfill_weather(conn, start: date, end: date) -> int:
    """Прогноз t_min/t_max з архіву Open-Meteo для днів [start, end].
    Записуємо як «випущений о 18:00 UTC напередодні»: так signals() бере його,
    лише коли прогноз робиться ввечері D−1, і не бачить його раніше."""
    have = {r[0] for r in conn.execute(
        "SELECT date FROM weather_daily WHERE forecast_issued_at LIKE ?", (f"%{ISSUED_MARK}%",))}
    need = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    if all(d.isoformat() in have for d in need):
        return 0
    params = {"latitude": config.KYIV_LAT, "longitude": config.KYIV_LON,
              "start_date": start.isoformat(), "end_date": end.isoformat(),
              "daily": "temperature_2m_min,temperature_2m_max", "timezone": config.TIMEZONE}
    daily = fetch(config.OPEN_METEO_HIST_URL, params=params).json()["daily"]
    rows = []
    for d, tmin, tmax in zip(daily["time"], daily["temperature_2m_min"], daily["temperature_2m_max"]):
        issued = (date.fromisoformat(d) - timedelta(days=1)).isoformat() + f"T18:00:00Z-{ISSUED_MARK}"
        rows.append((d, issued, tmin, tmax))
    conn.executemany("INSERT OR REPLACE INTO weather_daily (date, forecast_issued_at, t_min, t_max)"
                     " VALUES (?, ?, ?, ?)", rows)
    conn.commit()
    return len(rows)


def metrics(days: list[dict], key: str) -> dict:
    """recall / precision для «попередили» = імовірність ≥ 25% (середній або високий),
    Brier — середній квадрат помилки ймовірності."""
    events = [d for d in days if d["actual"]]
    warned = [d for d in days if d[key] >= 0.25]
    caught = [d for d in events if d[key] >= 0.25]
    starts = [d for d in events if d["start"]]
    brier = sum((d[key] - d["actual"]) ** 2 for d in days) / len(days) if days else None
    return {
        "events": len(events), "caught": len(caught),
        "warned": len(warned), "false_alarms": len(warned) - len(caught),
        "recall": round(len(caught) / len(events), 3) if events else None,
        "precision": round(len(caught) / len(warned), 3) if warned else None,
        "brier": round(brier, 3) if brier is not None else None,
        "starts": len(starts), "starts_caught": sum(1 for d in starts if d[key] >= 0.25),
    }


def run(conn) -> dict:
    outcomes = {r[0]: r[1] for r in conn.execute(
        "SELECT date, emergency_flag FROM outcomes WHERE emergency_flag IS NOT NULL ORDER BY date")}
    if not outcomes:
        return {"days": [], "n": 0}
    dates = sorted(date.fromisoformat(d) for d in outcomes)
    try:
        backfill_weather(conn, dates[0], dates[-1])
    except (FetchError, KeyError, ValueError) as exc:  # без погоди бектест усе одно має сенс
        log.warning("архів погоди недоступний: %s", exc)

    days = []
    for d in dates:
        prev = (d - timedelta(days=1)).isoformat()
        if prev not in outcomes:
            continue  # не знаємо, що було напередодні — чесно пропускаємо
        now = datetime.combine(d - timedelta(days=1), time(20), model.KYIV).astimezone(timezone.utc)
        sig = model.signals(conn, now)
        p, _ = model.score(sig)
        actual = int(outcomes[d.isoformat()])
        days.append({
            "date": d.isoformat(), "actual": actual,
            "start": bool(actual and not outcomes[prev]),
            "inertia": float(outcomes[prev]), "formula": round(p, 3),
            "level": model.level_of(p),
        })
    result = {
        "n": len(days),
        "period": [days[0]["date"], days[-1]["date"]] if days else None,
        "inertia": metrics(days, "inertia"),
        "formula": metrics(days, "formula"),
        "model_version": model.MODEL_VERSION,
        "days": days,
    }
    return result


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with db.connect() as conn:
        r = run(conn)
    print(f"Бектест: {r['n']} днів, {r.get('period')}")
    print(f"{'':12}{'recall':>8}{'precision':>11}{'Brier':>8}{'хибні':>7}{'початки':>10}")
    for k in ("inertia", "formula"):
        m = r.get(k) or {}
        if not m:
            continue
        print(f"{k:12}{str(m['recall']):>8}{str(m['precision']):>11}{str(m['brier']):>8}"
              f"{m['false_alarms']:>7}{m['starts_caught']:>6}/{m['starts']}")
    (config.DATA_DIR / "backtest.json").write_text(
        json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
