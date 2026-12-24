"""Тести прогнозу «чи будуть графіки відключень»."""
from __future__ import annotations

from datetime import date, datetime, timezone

from src import db
from src.forecast import horizon, sched
from src.processing import day_types as dt


def test_labels_and_history_features(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    dt.apply_history(conn)
    y = sched.labels(conn)
    assert y["2024-07-10"] == 1 and y["2024-08-07"] == 0 and "2026-02-16" not in y  # «невідомо» — без відповіді
    hall = [0.0] * len(horizon.ALL_FEATURES)
    hall[horizon.FROST] = 5.0
    x = sched.features(y, date(2024, 7, 10), hall, True, 12.0)
    assert len(x) == len(sched.FEATURES)
    assert x[0] == 1 and x[1] == 7 and x[2] == 0 and x[sched.FROST] == 5.0 and x[-2:] == [1.0, 0.5]
    assert sched.FROST not in sched.select("any7") and len(sched.select("1")) == len(sched.FEATURES)


def test_evening_plan_cutoff(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    from src.collectors import telegram
    telegram.store(conn, [
        {"channel": "Ukrenergo", "post_id": 1, "posted_at": "2026-12-09T19:30:00Z",   # 21:30 за Києвом — пізно
         "text": "ІНФОРМАЦІЯ ПРО ВІДКЛЮЧЕННЯ Завтра, 10 ГРУДНЯ, в усіх регіонах протягом всієї доби будуть застосовуватись "
                 "ГРАФІКИ ПОГОДИННИХ ВІДКЛЮЧЕНЬ"}])
    r = dt.day(conn, date(2026, 12, 10))
    assert r["type"] == "графіки" and r["plan_eve"] == 0       # на 20:00 плану ще не було
    late = dt.plan_for(conn, date(2026, 12, 10), datetime(2026, 12, 9, 20, 0, tzinfo=timezone.utc))
    assert late["known"] and late["hours"] == 24.0 and late["link"] == "https://t.me/Ukrenergo/1"


def test_level_words():
    assert [sched.level(p) for p in (0.9, 0.6, 0.3, 0.1)] == ["sure", "likely", "maybe", "unlikely"]
