"""Тести пошуку кандидатів в «екстрені доби» з дописів Укренерго."""
from __future__ import annotations

from src import db
from src.collectors import telegram
from src.processing import outcomes_from_telegram as t
from src.processing.outcomes_from_reports import sentences


def test_sentence_split_after_emoji():
    text = ("Знеструмлена частина споживачів у м. Києві, Київській областях. "
            "❗ Через пошкодження на Харківщині застосовуються аварійні відключення.")
    ss = sentences(text)
    assert len(ss) == 2 and "м. Києві" in ss[0]
    assert t.kind(ss[0]) is None and t.kind(ss[1]) is None  # аварійні — не в Києві


def test_kind():
    assert t.kind("У частині районів Києва та області застосовуються аварійні відключення.") == "emergency"
    assert t.kind("У більшості регіонів, зокрема й у Києві, скасовано аварійні відключення.") == "end"
    assert t.kind("У Київській області застосовуються аварійні відключення.") is None


def test_candidates_include_next_day(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    telegram.store(conn, [
        {"channel": "Ukrenergo", "post_id": 1, "posted_at": "2026-11-03T14:45:00Z",
         "text": "Внаслідок атак у Києві вимушено застосовуються аварійні відключення."},
        {"channel": "Ukrenergo", "post_id": 2, "posted_at": "2026-11-04T10:47:00Z",
         "text": "У Києві скасовано аварійні відключення та стало можливим повернення до графіків."},
    ])
    rows = t.candidates(conn, "2026-11-01")
    assert [(r["date"], r["rule"]) for r in rows] == [
        ("2026-11-03", "екстрені"), ("2026-11-04", "кінець епізоду"), ("2026-11-05", "немає згадок")]
    path = tmp_path / "r.csv"
    t.write_review(rows, path)
    assert "https://t.me/Ukrenergo/1" in path.read_text(encoding="utf-8-sig")
