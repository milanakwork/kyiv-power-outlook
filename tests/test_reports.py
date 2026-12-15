"""Тести збору зведень Міненерго й правила мітки mev_rule_v1."""
from __future__ import annotations

from datetime import date

import pytest

from src import db
from src.collectors import reports
from src.processing import outcomes_from_reports as rule

# Скорочений справжній текст зведення за 11.01.2026
JAN11 = """Ситуація в енергосистемі на 11 січня 2026 року
На Житомирщині без електропостачання залишаються понад 7 тисяч абонентів. У частині
області вимушено застосовані аварійні відключення.
У Києві та Київській області завершено ключовий етап аварійно-відновлювальних робіт. У
столиці діють екстрені відключення у частині Печерського, Голосіївського районів та на
Лівому березі. Триває поступовий перехід від аварійних обмежень до прогнозованих графіків."""


@pytest.mark.parametrize("url, expected", [
    ("https://www.mev.gov.ua/sites/default/files/2026-01/situaciya-v-energosistemi-na-11-sichnya-2026-roku.pdf",
     date(2026, 1, 11)),
    ("https://mev.gov.ua/sites/default/files/2026-12/situaciya-v-energosistemi-na-3-hrudnya-2026-roku_0.pdf",
     date(2026, 12, 3)),
    ("https://mev.gov.ua/sites/default/files/2026-02/sytuaciya-v-energosystemi-na-29-lyutoho-2026-roku.pdf", None),
    ("https://mev.gov.ua/sites/default/files/2026-02/other.pdf", None),
])
def test_date_from_url(url, expected):
    assert reports.date_from_url(url) == expected


def test_month_range_crosses_year():
    assert reports.month_range("2026-11", "2027-02") == ["2026-11", "2026-12", "2027-01", "2027-02"]


def test_rule_on_real_report():
    lab = rule.label(JAN11)
    assert lab["emergency"] == 1
    assert "столиці діють екстрені відключення" in lab["quote"]


@pytest.mark.parametrize("text, expected", [
    ("На Житомирщині застосовані аварійні відключення.", 0),           # не Київ
    ("У Київській області діють екстрені відключення.", 0),            # область ≠ місто
    ("Київ повернувся до прогнозованих графіків.", 0),                 # без слова «аварійні»
    ("У столиці застосовано ГАВ.", 1),
    ("У Києві діють аварійні графіки відключень.", 1),
    ("У Києві аварійні відключення скасовано, діють графіки.", None),  # лише скасування → людина
    # v2: «мережеві обмеження» — теж екстрений режим (рішення після ручного перегляду)
    ("У Києві та Київській області операторами систем розподілу застосовуються мережеві обмеження.", 1),
    ("У Києві зберігається значний дефіцит електроенергії.", 0),
    ("", 0),
])
def test_rule_edge_cases(text, expected):
    assert rule.label(text)["emergency"] == expected


def test_apply_and_review_sample(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    texts = {
        "2026-01-11": JAN11,
        "2026-01-12": "У Києві діють графіки погодинних відключень.",
        "2026-01-13": "У Києві аварійні відключення скасовано.",
    }
    for d, t in texts.items():
        conn.execute("INSERT INTO reports_raw (report_date, source_url, text) VALUES (?, ?, ?)",
                     (d, f"https://example/{d}.pdf", t))
    # день, де мітка вже є з нашого збору YASNO, правило не перезаписує
    conn.execute("INSERT INTO outcomes (date, regime, emergency_flag, source) VALUES"
                 " ('2026-01-12', 'emergency', 1, 'yasno')")
    assert rule.apply(conn) == {"emergency": 1, "schedule": 1, "unclear": 1}
    flags = dict(conn.execute("SELECT date, emergency_flag FROM outcomes").fetchall())
    assert flags == {"2026-01-11": 1, "2026-01-12": 1, "2026-01-13": None}

    sample = rule.review_sample(conn, n=30)
    assert [r["date"] for r in sample] == ["2026-01-11", "2026-01-13"]  # 12-те — з YASNO
    assert sample[1]["rule"] == "неясно"
    path = tmp_path / "review.csv"
    rule.write_review(sample, path)
    assert path.read_text(encoding="utf-8-sig").splitlines()[0].startswith("дата,")


def test_manual_overrides_win_over_rule(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    conn.execute("INSERT INTO reports_raw (report_date, text) VALUES"
                 " ('2026-01-15', 'Найскладнішою є ситуація у Києві.')")
    ov = tmp_path / "ov.csv"
    ov.write_text("дата,екстрені (1/0),коментар\n2026-01-15,1,епізод\n2026-01-17,1,вихідний без зведення\n",
                  encoding="utf-8")
    rule.apply(conn)
    assert rule.apply_overrides(conn, ov) == 2
    rule.apply(conn)  # повторний запуск правила не стирає рішення людини
    got = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT date, emergency_flag, source FROM outcomes")}
    assert got == {"2026-01-15": (1, "manual"), "2026-01-17": (1, "manual")}
