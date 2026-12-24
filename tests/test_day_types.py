"""Тести типу дня в Києві з дописів Укренерго, ДТЕК і КМДА."""
from __future__ import annotations

from datetime import date, datetime

from src import db
from src.collectors import telegram
from src.processing import day_types as dt


def _t(s):
    return datetime.fromisoformat(s).replace(tzinfo=dt.KYIV_TZ)


def test_target_date():
    assert dt.target("Київ: графіки відключень на 10 грудня", _t("2026-12-09T18:00")) == date(2026, 12, 10)
    assert dt.target("Завтра, 1 СІЧНЯ, в усіх регіонах", _t("2026-12-31T19:00")) == date(2027, 1, 1)
    assert dt.target("Відключення завтра не плануються", _t("2026-05-02T19:00")) == date(2026, 5, 3)
    assert dt.target("Київ: графіки відключень на 10 березня", _t("2026-12-09T18:00")) is None  # старий заголовок


def test_classify_and_hours():
    s2024 = ("УВАГА! ІНФОРМАЦІЯ ПРО ВІДКЛЮЧЕННЯ 🔹ЗАВТРА, 30 ГРУДНЯ, час застосування і обсяг обмежень будуть такими: "
             "🔹ДЛЯ ПОБУТОВИХ СПОЖИВАЧІВ 08:00 – 17:00 – одна черга відключень "
             "🔹ДЛЯ ПРОМИСЛОВОСТІ ТА БІЗНЕСУ 08:00 – 19:00 – застосування графіків обмеження потужності")
    assert dt.classify("Ukrenergo", s2024) == "sched"
    assert dt.hours(s2024) == 9.0 and dt.queues(s2024) == 1
    s2026 = ("УВАГА! ІНФОРМАЦІЯ ПРО ВІДКЛЮЧЕННЯ Завтра, 17 ЛЮТОГО, в усіх регіонах України протягом всієї доби "
             "будуть застосовуватись ГРАФІКИ ПОГОДИННИХ ВІДКЛЮЧЕНЬ")
    assert dt.classify("Ukrenergo", s2026) == "sched" and dt.hours(s2026) == 24.0
    part = ("УВАГА! ІНФОРМАЦІЯ ПРО ВІДКЛЮЧЕННЯ Завтра, 16 ЛЮТОГО, у більшості регіонів України "
            "будуть застосовуватись ГРАФІКИ ПОГОДИННИХ ВІДКЛЮЧЕНЬ")
    assert dt.classify("Ukrenergo", part) == "part"
    assert dt.classify("Ukrenergo", "УВАГА! 7 СЕРПНЯ ВІДКЛЮЧЕННЯ НЕ ПРОГНОЗУЮТЬСЯ") == "none"
    assert dt.classify("dtek_ua", "‼️Київ: графіки відключень на 10 грудня") == "sched"
    assert dt.classify("dtek_ua", "‼️Одещина: графіки відключень на 10 грудня") is None
    assert dt.queues("З 6:00 до 19:00 обленерго застосовуватимуть дві черги відключень одночасно, у решту годин три черги") == 3


def test_day_priority(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    telegram.store(conn, [
        {"channel": "Ukrenergo", "post_id": 1, "posted_at": "2026-12-09T17:30:00Z",
         "text": "ІНФОРМАЦІЯ ПРО ВІДКЛЮЧЕННЯ Завтра, 10 ГРУДНЯ, в усіх регіонах з 08:00 до 22:00 будуть застосовуватись "
                 "ГРАФІКИ ПОГОДИННИХ ВІДКЛЮЧЕНЬ"},
        {"channel": "Ukrenergo", "post_id": 2, "posted_at": "2026-12-10T17:30:00Z",
         "text": "УВАГА! 11 ГРУДНЯ ВІДКЛЮЧЕННЯ НЕ ПРОГНОЗУЮТЬСЯ"},
    ])
    conn.execute("INSERT INTO outcomes (date, emergency_flag, source) VALUES ('2026-12-12', 1, 'manual')")
    got = {d: dt.day(conn, date(2026, 12, d)) for d in (10, 11, 12, 13)}
    assert got[10]["type"] == "графіки" and got[10]["hours"] == 14.0
    assert got[10]["link"] == "https://t.me/Ukrenergo/1"
    assert got[11]["type"] == "без відключень"
    assert got[12]["type"] == "екстрені" and got[13]["type"] == "тихо"


def test_history_file_is_valid(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    last = dt.apply_history(conn)
    rows = conn.execute("SELECT date, type FROM day_types ORDER BY date").fetchall()
    assert rows[0][0] == "2024-01-01" and last == rows[-1][0]
    assert {r[1] for r in rows} <= set(dt.TYPES)
    # без пропусків: кожен день від першого до останнього
    assert (date.fromisoformat(last) - date(2024, 1, 1)).days + 1 == len(rows)
