"""Тести колектора тривог.

Приклад відповіді (fixtures/alerts_history_from_docs.json) складено за
документацією devs.alerts.in.ua: справжньої відповіді ще немає, бо немає
токена. Коли токен з'явиться, сюди треба додати справжню відповідь.
"""
import copy
import gzip
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src import collect, config, db
from src.collectors import alerts, common

FIX = Path(__file__).parent / "fixtures"
HIST = json.loads((FIX / "alerts_history_from_docs.json").read_text())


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
    c = db.connect(tmp_path / "a.db")
    yield c
    c.close()


# ---------- розбір ----------

def test_parse_doc_example():
    p = alerts.parse(HIST)
    assert [a["alert_id"] for a in p["alerts"]] == [1001, 1002]
    a = p["alerts"][0]
    assert a["started_at"] == "2026-12-14T21:10:05Z"  # мілісекунди прибрано
    assert a["finished_at"] == "2026-12-14T23:42:51Z"
    assert p["alerts"][1]["finished_at"] is None      # ще активна
    assert len(p["threats"]) == 3
    assert len(p["levels"]) == 3


def test_missing_optional_fields_do_not_crash():
    p = alerts.parse({"alerts": [{"id": 5}, {"no_id": True}, None]})
    assert [a["alert_id"] for a in p["alerts"]] == [5]
    assert p["threats"] == [] and p["levels"] == []
    with pytest.raises(ValueError):
        alerts.parse({"message": "Error occured"})


def test_norm_ts():
    assert common.norm_ts("2026-12-14T21:10:05.681Z") == "2026-12-14T21:10:05Z"
    assert common.norm_ts("2026-12-14T23:10:05+02:00") == "2026-12-14T21:10:05Z"
    assert common.norm_ts(None) is None


# ---------- збереження ----------

def test_store_upserts_and_fills_finished_at_later(conn):
    p = alerts.parse(HIST)
    assert alerts.store(conn, p, "2026-12-15T10:00:00Z") == (2, 0)

    later = copy.deepcopy(HIST)
    later["alerts"][1]["finished_at"] = "2026-12-15T10:15:00.000Z"
    assert alerts.store(conn, alerts.parse(later), "2026-12-15T16:00:00Z") == (0, 2)

    row = conn.execute(
        "SELECT finished_at, first_seen, last_seen FROM alerts WHERE alert_id=1002"
    ).fetchone()
    assert row["finished_at"] == "2026-12-15T10:15:00Z"
    assert row["first_seen"] == "2026-12-15T10:00:00Z"  # не перезаписується
    assert row["last_seen"] == "2026-12-15T16:00:00Z"
    assert conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0] == 2


def test_kyiv_threat_per_district_is_kept(conn):
    """Одна загроза 48213 у двох районах — два рядки, не один."""
    alerts.store(conn, alerts.parse(HIST), "2026-12-15T10:00:00Z")
    n = conn.execute("SELECT COUNT(*) FROM alert_threats WHERE threat_id=48213").fetchone()[0]
    assert n == 2


# ---------- колектор цілком, без мережі ----------

def test_no_token_skips_without_logging(conn, monkeypatch):
    monkeypatch.setattr(config, "ALERTS_TOKEN", None)
    assert alerts.collect(conn) is None
    assert conn.execute("SELECT COUNT(*) FROM fetch_log").fetchone()[0] == 0


def test_collect_sends_token_in_header_and_saves_gzip(conn, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ALERTS_TOKEN", "test-token")
    monkeypatch.setattr(config, "ALERTS_UIDS", ["31"])
    seen = {}

    def fake_fetch(url, headers=None, params=None):
        seen["url"], seen["headers"] = url, headers
        return FakeResp(HIST)

    monkeypatch.setattr(alerts, "fetch", fake_fetch)
    assert alerts.collect(conn) is True

    assert seen["url"].endswith("/v1/regions/31/alerts/month_ago.json")
    assert "token" not in seen["url"]  # токен не в URL, тож не потрапить у логи
    assert seen["headers"] == {"Authorization": "Bearer test-token"}

    (raw,) = list((tmp_path / "raw" / "alerts" / "31").rglob("*.json.gz"))
    assert json.loads(gzip.decompress(raw.read_bytes())) == HIST


def test_401_is_logged_with_hint_and_without_token(conn, monkeypatch):
    monkeypatch.setattr(config, "ALERTS_TOKEN", "secret-value")
    monkeypatch.setattr(config, "ALERTS_UIDS", ["31"])

    def boom(url, headers=None, params=None):
        raise common.FetchError("HTTP 401", 401)

    monkeypatch.setattr(alerts, "fetch", boom)
    assert alerts.collect(conn) is False
    err = conn.execute("SELECT error FROM fetch_log").fetchone()["error"]
    assert "відкликаний" in err
    assert "secret-value" not in err


# ---------- планування в collect.py ----------

def test_due(conn, monkeypatch):
    fixed = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(collect, "utc_now", lambda: fixed)
    assert collect.due(conn, "alerts", 6)                       # ще не було
    db.log_fetch(conn, "alerts", "2026-12-15T07:00:00Z", ok=True)
    assert not collect.due(conn, "alerts", 6)                   # минуло 5 год
    db.log_fetch(conn, "alerts", "2026-12-15T05:58:00Z", ok=True)
    assert not collect.due(conn, "alerts", 6)                   # береться останній
    db.log_fetch(conn, "alerts", "2026-12-15T11:00:00Z", ok=False)
    assert not collect.due(conn, "alerts", 6)                   # помилки не рахуються


def test_old_empty_alerts_table_is_migrated(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE alerts (id INTEGER PRIMARY KEY, ts_fetched TEXT, region TEXT)")
    c.commit()
    c.close()
    conn = db.connect(path)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(alerts)")}
    assert "alert_id" in cols
    conn.close()
