"""Тести міток із дописів ДТЕК і їхнього пріоритету над іншими джерелами."""
from __future__ import annotations

from datetime import date, datetime, timezone

from src import db
from src.collectors import telegram
from src.processing import outcomes_from_dtek as d
from src.processing import outcomes_from_telegram as t


def _post(pid, at, text, ch="dtek_ua"):
    return {"channel": ch, "post_id": pid, "posted_at": at, "text": text}


def test_kind():
    assert d.kind("У Києві застосовані екстрені відключення.") == "emergency"
    assert d.kind("Київ: екстрені відключення скасовано.") == "end"
    assert d.kind("На Київщині застосовані екстрені відключення.") is None
    assert d.kind("У Києві діють графіки погодинних відключень.") is None
    # формулювання 2024 року
    assert d.kind("Київ, Київщина: за вказівкою Укренерго застосовуються екстрені відключення світла.") == "emergency"
    assert d.kind("‼️Київ, Київщина, Донеччина: екстрені відключення Відповідне розпорядження дає Укренерго.") == "emergency"
    assert d.kind("У Києві екстрені відключення сьогодні не застосовуватимуться.") is None


def test_rule_uses_kyiv_days_and_never_looks_ahead(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    telegram.store(conn, [_post(1, "2026-12-20T22:30:00Z", "У Києві застосовані екстрені відключення.")])  # 00:30 21-го
    assert d.on_day(conn, date(2026, 12, 20)) is None
    assert d.on_day(conn, date(2026, 12, 21)) == "https://t.me/dtek_ua/1"
    assert d.on_day(conn, date(2026, 12, 21), datetime(2026, 12, 20, 22, 0, tzinfo=timezone.utc)) is None


def test_priority_manual_over_dtek_over_ukrenergo(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    conn.execute("INSERT INTO outcomes (date, emergency_flag, source) VALUES ('2026-12-10', 0, 'manual')")
    telegram.store(conn, [
        _post(1, "2026-12-10T10:00:00Z", "У Києві застосовані екстрені відключення."),
        _post(2, "2026-12-11T10:00:00Z", "У Києві застосовані екстрені відключення."),
        _post(3, "2026-12-11T10:00:00Z", "Ситуація стабільна.", "Ukrenergo"),
    ])
    d.apply_rule(conn, date(2026, 12, 12))
    t.apply(conn, "2026-12-11", "2026-12-12")  # мовчання Укренерго не стирає мітку ДТЕК
    got = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT date, emergency_flag, source FROM outcomes")}
    assert got == {"2026-12-10": (0, "manual"), "2026-12-11": (1, "dtek_rule_v1")}


def test_reviewed_file_is_valid(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    n = d.apply_reviewed(conn)
    rows = conn.execute("SELECT date, emergency_flag FROM outcomes").fetchall()
    assert n == len(rows)  # дати не повторюються
    assert all(date.fromisoformat(r[0]) and r[1] in (0, 1, None) for r in rows)
