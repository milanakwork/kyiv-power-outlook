"""Тести тривог з відкритого датасету, формули прогнозу, перевірки точності й збирання сайту."""
from __future__ import annotations

import json
import shutil
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from src import config, db
from src.collectors import sirens
from src.forecast import model

FIX = Path(__file__).parent / "fixtures"

CSV = """oblast,raion,hromada,level,started_at,finished_at,source,alert_level,alert_level_source
Kyiv City,,,oblast,2026-12-13 20:00:00+00:00,2026-12-13 21:30:00+00:00,official,red,official
Kyivska oblast,Buchanskyi raion,,raion,2026-12-14 08:00:00+00:00,2026-12-14 08:20:00+00:00,official,yellow,official
Kyiv City,,,oblast,2026-12-14 09:55:27+00:00,2026-12-14 10:25:41+00:00,official,red,official
Kyiv City,,,oblast,2026-12-14 21:50:00+00:00,,official,,
"""


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    c = db.connect(tmp_path / "t.db")
    yield c
    c.close()


def snap(conn, ts, today="ScheduleApplies", changed=0):
    conn.execute(
        "INSERT INTO schedule_snapshots (ts_fetched, raw_path, content_hash, changed, n_groups,"
        " statuses_today, statuses_tomorrow, slot_types, updated_on_max)"
        " VALUES (?, 'raw/yasno/x.json', 'h', ?, 60, ?, 'WaitingForSchedule', 'Definite', NULL)",
        (ts, changed, today),
    )


# ---------- тривоги ----------

def test_parse_keeps_only_kyiv_city_in_utc():
    rows = sirens.parse(CSV)
    assert [r["started_at"] for r in rows] == [
        "2026-12-13T20:00:00Z", "2026-12-14T09:55:27Z", "2026-12-14T21:50:00Z"]
    assert rows[0]["alert_level"] == "red"
    assert rows[2]["finished_at"] is None and rows[2]["alert_level"] is None


def test_parse_rejects_wrong_columns():
    with pytest.raises(ValueError):
        sirens.parse("a,b\n1,2\n")


def test_store_upserts_finished_at(conn):
    rows = sirens.parse(CSV)
    sirens.store(conn, rows)
    rows[2]["finished_at"] = "2026-12-14T22:10:00Z"
    sirens.store(conn, rows)
    assert conn.execute("SELECT COUNT(*) FROM sirens").fetchone()[0] == 3
    assert conn.execute("SELECT finished_at FROM sirens WHERE started_at='2026-12-14T21:50:00Z'"
                        ).fetchone()[0] == "2026-12-14T22:10:00Z"


# ---------- ознаки й формула ----------

def test_alerts_are_clipped_to_kyiv_day(conn):
    sirens.store(conn, sirens.parse(CSV))
    # 13.12 20:00–21:30 UTC = 22:00–23:30 за Києвом → лише 13 грудня, 90 хв
    assert model._alerts_on(conn, date(2026, 12, 13)) == (1, 90, 1)
    # 14.12: 30 хв удень + тривога з 23:50 без кінця (рахуємо 30 хв, обрізаємо до 10 хв доби)
    n, minutes, red = model._alerts_on(conn, date(2026, 12, 14))
    assert (n, red) == (2, 1) and minutes == 30 + 10


def test_signals_use_yesterday_and_no_future_weather(conn):
    sirens.store(conn, sirens.parse(CSV))
    conn.execute("INSERT INTO weather_daily (date, forecast_issued_at, t_min, t_max)"
                 " VALUES ('2026-12-16', '2026-12-15T10:00:00Z', -9, -2)")
    conn.execute("INSERT INTO weather_daily (date, forecast_issued_at, t_min, t_max)"
                 " VALUES ('2026-12-16', '2026-12-15T20:00:00Z', 5, 8)")  # ще «не випущений»
    now = datetime(2026, 12, 15, 16, 0, tzinfo=timezone.utc)
    sig = model.signals(conn, now)
    assert sig.alerts_day == "24h"
    # 15.12 16:00 UTC: за 24 год — лише тривога 14.12 21:50 UTC без кінця; датасет покриває
    # київську добу 14.12 (до 22:00 UTC), далі — КМДА, де дописів немає → 10 хв
    assert (sig.alerts_count, sig.alerts_minutes) == (1, 10)
    assert sig.t_min == -9


def test_score_grows_with_each_signal():
    base = model.Signals(t_min=0)
    p0, _ = model.score(base)
    for kw in ({"alerts_minutes": 240}, {"t_min": -12}, {"schedule_changes_24h": 4},
               {"emergency_today": True}):
        p, _ = model.score(model.Signals(**{"t_min": 0, **kw}))
        assert p > p0, kw
    assert model.level_of(0.1) == "low" and model.level_of(0.4) == "medium" and model.level_of(0.7) == "high"


def test_reasons_are_plain_ukrainian():
    sig = model.Signals(alerts_day="2026-12-14", alerts_count=3, alerts_minutes=250,
                        alerts_avg_minutes=60, alerts_red=2, t_min=-8.4, schedule_changes_24h=2)
    _, parts = model.score(sig)
    rs = model.reasons(sig, parts)
    titles = [r["title"] for r in rs]
    assert "3 тривоги, 4 год 10 хв" in titles
    assert "Уночі до −8°" in titles
    assert "Графік змінювали 2 рази" in titles
    assert "більше, ніж зазвичай" in rs[0]["detail"]


# ---------- результат і перевірка ----------

def test_emergency_outcome_and_track_record(conn):
    # 14.12 — звичайний день, 15.12 — екстрені (статус з «Emergency»)
    snap(conn, "2026-12-14T08:00:00Z")
    snap(conn, "2026-12-15T09:00:00Z", today="EmergencyShutdowns")
    model.update_outcomes(conn, date(2026, 12, 16))
    out = dict(conn.execute("SELECT date, emergency_flag FROM outcomes").fetchall())
    assert out == {"2026-12-14": 0, "2026-12-15": 1}

    # прогноз на 15.12, зроблений напередодні, і «прогноз» уже під час дня — його не рахуємо
    conn.execute("INSERT INTO forecasts (issued_at, target_date, risk_level, probability, model_version)"
                 " VALUES ('2026-12-14T18:00:00Z', '2026-12-15', 'high', 0.7, 'x')")
    conn.execute("INSERT INTO forecasts (issued_at, target_date, risk_level, probability, model_version)"
                 " VALUES ('2026-12-15T12:00:00Z', '2026-12-15', 'low', 0.1, 'x')")
    t = model.track_record(conn, date(2026, 12, 16), days=3)
    assert t["checked"] == 1 and t["events"] == 1 and t["caught"] == 1
    assert t["inertia_caught"] == 0  # учора екстрених не було
    assert t["collected_days"] == 2
    assert t["upcoming"] == []   # на 16–17.12 прогнозів немає

    # сьогодні: лише прогноз, зроблений до початку дня; завтра — останній наявний
    conn.execute("INSERT INTO forecasts (issued_at, target_date, risk_level, probability, model_version)"
                 " VALUES ('2026-12-15T20:00:00Z', '2026-12-16', 'low', 0.04, 'x')")
    conn.execute("INSERT INTO forecasts (issued_at, target_date, risk_level, probability, model_version)"
                 " VALUES ('2026-12-16T09:00:00Z', '2026-12-16', 'high', 0.9, 'x')")
    conn.execute("INSERT INTO forecasts (issued_at, target_date, risk_level, probability, model_version)"
                 " VALUES ('2026-12-16T09:00:00Z', '2026-12-17', 'medium', 0.3, 'x')")
    up = model.track_record(conn, date(2026, 12, 16), days=3)["upcoming"]
    assert [(u["date"], u["level"], u["pending"]) for u in up] == [
        ("2026-12-16", "low", "today"), ("2026-12-17", "medium", "tomorrow")]


# ---------- збирання сайту ----------

def test_build_site_writes_data_json(conn, tmp_path, monkeypatch):
    from src import build_site
    raw = tmp_path / "raw" / "yasno"
    raw.mkdir(parents=True)
    shutil.copy(FIX / "yasno_2026-12-15.json", raw / "x.json")
    snap(conn, "2026-12-15T09:00:00Z", changed=1)
    conn.execute("UPDATE schedule_snapshots SET raw_path='raw/yasno/x.json'")
    log_ts = "2026-12-15T09:00:00Z"
    db.log_fetch(conn, "yasno", log_ts, ok=True)
    conn.commit()
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    out = tmp_path / "_site"
    data = build_site.build(out, save=True)
    assert (out / "index.html").exists() and (out / "app.js").exists()
    saved = json.loads((out / "data.json").read_text(encoding="utf-8"))
    assert saved["forecast"]["level"] in ("low", "medium", "high")
    g = saved["schedule"]["groups"][0]
    assert g["name"] == "1.1" and g["off"] and all(a < b for a, b in g["off"])
    assert data["track"]["days_needed"] == 56
    assert conn.execute("SELECT COUNT(*) FROM forecasts").fetchone()[0] == 1
