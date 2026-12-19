"""Сповіщення «чого чекати»: порівняння графіків, планів і рівня ризику."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone

import pytest

from src import config, db
from src.forecast import trend


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    c = db.connect(tmp_path / "t.db")
    yield c
    c.close()


def day(d, mins, status="ScheduleApplies"):
    return {"date": f"{d}T00:00:00+02:00", "status": status,
            "slots": [{"start": 0, "end": mins, "type": "Definite"}, {"start": mins, "end": 1440, "type": "NotPlanned"}]}


def snap(conn, ts, today, tomorrow, updated):
    name = ts.replace(":", "-") + ".json"
    (config.DATA_DIR / name).write_text(json.dumps(
        {"1.1": {"today": today, "tomorrow": tomorrow, "updatedOn": updated}}), encoding="utf-8")
    conn.execute("INSERT INTO schedule_snapshots (ts_fetched, raw_path, content_hash, changed) VALUES (?, ?, 'h', 1)",
                 (ts, name))


WAIT = {"date": "2026-12-20T00:00:00+02:00", "status": "WaitingForSchedule", "slots": []}


def test_tomorrow_against_today(conn):
    snap(conn, "2026-12-19T19:00:00Z", day("2026-12-19", 780), day("2026-12-20", 540), "2026-12-19T18:45:01+00:00")
    r = trend.schedule_change(conn, datetime(2026, 12, 19, 19, 5, tzinfo=timezone.utc))
    assert r == {"date": "2026-12-20", "at": "2026-12-19T18:45:01Z", "groups": {"1.1": [780, 540]}}


def test_today_against_yesterday_until_tomorrow_is_published(conn):
    snap(conn, "2026-12-18T21:00:00Z", day("2026-12-18", 300), day("2026-12-19", 780), "2026-12-18T18:00:00+00:00")
    snap(conn, "2026-12-19T08:00:00Z", day("2026-12-19", 720), WAIT, "2026-12-18T18:00:00+00:00")
    r = trend.schedule_change(conn, datetime(2026, 12, 19, 8, 5, tzinfo=timezone.utc))
    # сьогоднішній графік узято з новішого знімка, а час новини — київська північ
    assert r == {"date": "2026-12-19", "at": "2026-12-18T22:00:00Z", "groups": {"1.1": [300, 720]}}


def test_after_midnight_stale_yasno_day_labels(conn):
    """Після опівночі YASNO ще віддає новий день як «tomorrow»: дивимося на дату, а не на назву."""
    snap(conn, "2026-12-18T21:55:00Z", day("2026-12-18", 300), day("2026-12-19", 780), "2026-12-18T18:00:00+00:00")
    r = trend.schedule_change(conn, datetime(2026, 12, 18, 22, 5, tzinfo=timezone.utc))
    assert r["date"] == "2026-12-19" and r["groups"] == {"1.1": [300, 780]}


def test_unknown_status_is_not_compared(conn):
    snap(conn, "2026-12-19T19:00:00Z", day("2026-12-19", 780, "EmergencyShutdowns"), day("2026-12-20", 540),
         "2026-12-19T18:45:01+00:00")
    assert trend.schedule_change(conn, datetime(2026, 12, 19, 19, 5, tzinfo=timezone.utc)) is None


def plan(d, lo, hi):
    return {"date": d, "queues_min": lo, "queues_max": hi, "posted_at": "2026-12-19T16:56:21Z"}


def test_plan_needs_volume_on_both_days():
    d = date(2026, 12, 19)
    both = {"plan": plan("2026-12-20", 0.5, 3.0), "plan_today": plan("2026-12-19", 1.0, 3.5)}
    assert trend.plan_change(both, d)["now"] == [0.5, 3.0]
    assert trend.plan_change({**both, "plan_today": plan("2026-12-19", None, None)}, d) is None
    assert trend.plan_change({**both, "plan": None}, d) is None


def test_risk_only_when_level_changes(conn):
    def f(issued, target, level, p):
        conn.execute("INSERT INTO forecasts (issued_at, target_date, risk_level, probability, explanation, model_version)"
                     " VALUES (?, ?, ?, ?, '[]', 'x')", (issued, target, level, p))
    now = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    f("2026-12-18T20:00:00Z", "2026-12-19", "low", 0.03)
    f("2026-12-19T08:00:00Z", "2026-12-20", "low", 0.04)
    f("2026-12-19T09:00:00Z", "2026-12-20", "high", 0.7)
    f("2026-12-19T09:10:00Z", "2026-12-20", "high", 0.7)
    r = trend.risk_change(conn, {"target_date": "2026-12-20", "level": "high", "probability": 0.7}, now)
    assert r["at"] == "2026-12-19T09:00:00Z" and r["before"] == "low" and r["p_before"] == 0.03
    assert trend.risk_change(conn, {"target_date": "2026-12-20", "level": "low", "probability": 0.04}, now) is None
