"""Тести на справжніх відповідях, збережених 15.12.2026 (tests/fixtures/)."""
import copy
import json
from pathlib import Path

import pytest

from src import config, db
from src.collectors import common, weather, yasno

FIX = Path(__file__).parent / "fixtures"
YASNO = json.loads((FIX / "yasno_2026-12-15.json").read_text())
METEO = json.loads((FIX / "open_meteo_2026-12-15.json").read_text())


# ---------- YASNO: розбір ----------

def test_yasno_summary_on_real_response():
    s = yasno.summarize(YASNO)
    assert s["n_groups"] == 60
    assert s["statuses_today"] == "ScheduleApplies"
    assert s["statuses_tomorrow"] == "WaitingForSchedule"
    assert s["slot_types"] == "Definite,NotPlanned"


def test_hash_ignores_updated_on_but_sees_slot_change():
    base = yasno.summarize(YASNO)["content_hash"]

    only_time = copy.deepcopy(YASNO)
    only_time["1.1"]["updatedOn"] = "2030-01-01T00:00:00+00:00"
    assert yasno.summarize(only_time)["content_hash"] == base

    new_slot = copy.deepcopy(YASNO)
    new_slot["1.1"]["today"]["slots"][0]["end"] += 30
    assert yasno.summarize(new_slot)["content_hash"] != base


def test_unknown_status_is_kept_as_is():
    """Значення для екстрених ми ще не бачили: воно має з'явитися в базі без змін."""
    p = copy.deepcopy(YASNO)
    p["7.1"]["today"]["status"] = "SomethingNew"
    assert "SomethingNew" in yasno.summarize(p)["statuses_today"]


def test_broken_shapes_do_not_crash():
    s = yasno.summarize({"1.1": None, "2.1": {"today": {"slots": [None]}}})
    assert s["n_groups"] == 1
    assert s["statuses_today"] is None
    with pytest.raises(ValueError):
        yasno.summarize([1, 2, 3])


# ---------- Open-Meteo: розбір ----------

def test_weather_parse_real_response():
    rows = weather.parse(METEO)
    assert [r["date"] for r in rows] == ["2026-12-15", "2026-12-16"]
    assert rows[0]["t_min"] == -4.2
    assert rows[1]["cloud_cover_mean"] == 98


def test_weather_missing_variable_gives_none():
    p = copy.deepcopy(METEO)
    del p["daily"]["wind_speed_10m_max"]
    assert weather.parse(p)[0]["wind_speed_max"] is None
    with pytest.raises(ValueError):
        weather.parse({"error": True})


# ---------- Колектор цілком, без мережі ----------

class FakeResp:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status
        self.content = json.dumps(payload).encode()

    def json(self):
        return self._payload


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    c = db.connect(tmp_path / "test.db")
    yield c
    c.close()


def test_yasno_saves_raw_only_when_changed(conn, monkeypatch, tmp_path):
    payloads = [YASNO, YASNO, copy.deepcopy(YASNO)]
    payloads[2]["1.1"]["today"]["slots"][0]["end"] += 30
    it = iter(payloads)
    monkeypatch.setattr(yasno, "fetch", lambda url: FakeResp(next(it)))
    # три запити в різні секунди, щоб імена файлів не збіглися
    times = iter(["2026-12-15T10:00:00", "2026-12-15T10:30:00", "2026-12-15T11:00:00"])
    from datetime import datetime, timezone
    monkeypatch.setattr(
        yasno, "utc_now",
        lambda: datetime.fromisoformat(next(times)).replace(tzinfo=timezone.utc),
    )

    assert all(yasno.collect(conn) for _ in range(3))

    rows = conn.execute("SELECT changed FROM schedule_snapshots ORDER BY id").fetchall()
    assert [r["changed"] for r in rows] == [1, 0, 1]
    assert len(list((tmp_path / "raw" / "yasno").rglob("*.json"))) == 2
    assert conn.execute("SELECT COUNT(*) FROM fetch_log WHERE ok=1").fetchone()[0] == 3


def test_yasno_error_is_logged_not_raised(conn, monkeypatch):
    def boom(url):
        raise common.FetchError("HTTP 503", 503)

    monkeypatch.setattr(yasno, "fetch", boom)
    assert yasno.collect(conn) is False
    row = conn.execute("SELECT ok, http_status FROM fetch_log").fetchone()
    assert (row["ok"], row["http_status"]) == (0, 503)
