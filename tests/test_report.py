"""Тести звіту «що зібрано» на штучній базі з відомими пропусками."""
from datetime import datetime, timezone

import pytest

from src import db, report


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "r.db")
    yield c
    c.close()


def add_yasno(conn, ts, ok=True, changed=0, today="ScheduleApplies",
              types="Definite,NotPlanned", err=None, status=200):
    db.log_fetch(conn, "yasno", ts, ok=ok, http_status=status, error=err)
    if ok:
        conn.execute(
            "INSERT INTO schedule_snapshots (ts_fetched, raw_path, content_hash, changed,"
            " n_groups, statuses_today, statuses_tomorrow, slot_types)"
            " VALUES (?, 'x', 'h', ?, 60, ?, 'WaitingForSchedule', ?)",
            (ts, changed, today, types),
        )
        conn.commit()


def utc(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def test_empty_db(conn):
    r = report.build(conn, now=utc("2026-12-15T12:00:00"))
    assert r["empty"]
    assert "Даних ще немає" in report.render(r)


def test_missing_hours_in_kyiv_time(conn):
    # Київ = UTC+2 узимку. Перший запит 10:00 UTC = 12:00 Київ.
    # Дані о 12, 13, 15 за Києвом; «зараз» 17:30 Київ → очікуємо 12..16.
    for t in ("10:00", "10:30", "11:00", "13:00"):
        add_yasno(conn, f"2026-12-15T{t}:00Z")
    r = report.build(conn, now=utc("2026-12-15T15:30:00"))
    (day,) = r["days"]
    assert day.expected_hours == [12, 13, 14, 15, 16]
    assert day.missing_hours == [14, 16]
    assert r["missing_hours"] == 2 and r["expected_hours"] == 5


def test_utc_late_evening_belongs_to_next_kyiv_day(conn):
    """23:00 UTC 15 грудня — це вже 01:00 16 грудня в Києві."""
    add_yasno(conn, "2026-12-15T21:30:00Z")  # 23:30 Київ, 15-те
    add_yasno(conn, "2026-12-15T23:00:00Z")  # 01:00 Київ, 16-те
    r = report.build(conn, now=utc("2026-12-16T00:10:00"))  # 02:10 Київ
    assert [d.day.isoformat() for d in r["days"]] == ["2026-12-15", "2026-12-16"]
    assert r["days"][1].yasno_ok == 1
    assert r["days"][1].missing_hours == [0]


def test_errors_are_counted_but_do_not_fill_hours(conn):
    add_yasno(conn, "2026-12-15T10:00:00Z")
    add_yasno(conn, "2026-12-15T11:00:00Z", ok=False, err="HTTP 503", status=503)
    r = report.build(conn, now=utc("2026-12-15T12:00:00"))
    assert r["days"][0].yasno_err == 1
    assert 13 in r["days"][0].missing_hours
    assert "HTTP 503" in report.render(r)


def test_first_snapshot_is_not_a_change(conn):
    add_yasno(conn, "2026-12-15T10:00:00Z", changed=1)
    add_yasno(conn, "2026-12-15T10:30:00Z", changed=0)
    add_yasno(conn, "2026-12-15T11:00:00Z", changed=1)
    r = report.build(conn, now=utc("2026-12-15T12:00:00"))
    assert r["days"][0].changes == 1


def test_new_status_is_flagged(conn):
    add_yasno(conn, "2026-12-15T10:00:00Z")
    add_yasno(conn, "2026-12-15T10:30:00Z", today="ScheduleApplies,EmergencyShutdowns")
    r = report.build(conn, now=utc("2026-12-15T12:00:00"))
    assert [(k, v) for k, v, _ in r["new_values"]] == [("status", "EmergencyShutdowns")]
    text = report.render(r)
    assert "Нові значення" in text and "EmergencyShutdowns" in text


def test_no_warning_when_only_known_values(conn):
    add_yasno(conn, "2026-12-15T10:00:00Z")
    text = report.render(report.build(conn, now=utc("2026-12-15T11:00:00")))
    assert "Нові значення" not in text


def test_hour_ranges():
    assert report._hour_ranges([0, 1, 2, 5, 7, 8]) == "00–02, 05, 07–08"
    assert report._hour_ranges([]) == ""
