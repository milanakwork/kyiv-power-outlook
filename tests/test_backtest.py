"""Тести бектесту: метрики, walk-forward без підглядання, пропуск днів без «напередодні»."""
from __future__ import annotations

from src import db
from src.forecast import backtest


def test_metrics_counts():
    days = [
        {"actual": 1, "start": True, "p": 0.1},   # пропустили початок
        {"actual": 1, "start": False, "p": 0.9},  # упіймали
        {"actual": 0, "start": False, "p": 0.7},  # хибна тривога
        {"actual": 0, "start": False, "p": 0.0},
    ]
    m = backtest.metrics(days, "p")
    assert (m["events"], m["caught"], m["false_alarms"]) == (2, 1, 1)
    assert m["recall"] == 0.5 and m["precision"] == 0.5
    assert m["starts"] == 1 and m["starts_caught"] == 0
    assert m["brier"] == round((0.81 + 0.01 + 0.49 + 0) / 4, 3)


def test_run_walk_forward(tmp_path, monkeypatch):
    monkeypatch.setattr(backtest, "backfill_weather", lambda *a, **k: 0)  # без мережі
    conn = db.connect(tmp_path / "t.db")
    for d, flag in [("2026-01-07", 0), ("2026-01-08", 0), ("2026-01-09", 1), ("2026-01-10", 1),
                    ("2026-01-11", 0), ("2026-01-13", 1)]:  # 12-го немає → 13-те пропускаємо
        conn.execute("INSERT INTO outcomes (date, emergency_flag, source) VALUES (?, ?, 'manual')", (d, flag))
    r = backtest.run(conn)
    got = {d["date"]: d for d in r["days"]}
    assert set(got) == {"2026-01-08", "2026-01-09", "2026-01-10", "2026-01-11"}
    assert got["2026-01-09"]["start"] is True and got["2026-01-09"]["inertia"] == 0.0
    assert got["2026-01-10"]["inertia"] == 1.0
    # прогноз на 10-те робиться ввечері 9-го: формула знає, що 9-го були екстрені
    assert got["2026-01-10"]["formula"] > got["2026-01-09"]["formula"]
    assert r["inertia"]["recall"] == 0.5 and r["inertia"]["starts_caught"] == 0
