"""Календар групи (.ics): час у UTC, нічні відключення — одна подія, рядки за RFC 5545."""
from datetime import datetime, timezone

from src import calendar_feed as cf

NOW = datetime(2026, 12, 24, 14, 0, tzinfo=timezone.utc)


def test_spans_are_utc_and_merge_across_midnight():
    s = cf.spans({"2026-12-24": [[960, 1200], [1320, 1440]], "2026-12-25": [[0, 120], [600, 660]]})
    assert [(a.strftime("%d %H:%M"), b.strftime("%d %H:%M")) for a, b in s] == [
        ("24 14:00", "24 18:00"),          # 16:00–20:00 за Києвом (UTC+2)
        ("24 20:00", "25 00:00"),          # 22:00 → 02:00 наступного дня — одна подія
        ("25 08:00", "25 09:00")]


def test_ics_is_valid_and_stable():
    text = cf.ics("3.1", {"2026-12-24": [[960, 1200]], "2026-12-25": []}, NOW)
    lines = text.split("\r\n")
    assert text.endswith("\r\n") and "\n" not in text.replace("\r\n", "")
    assert lines[0] == "BEGIN:VCALENDAR" and "END:VCALENDAR" in lines
    assert text.count("BEGIN:VEVENT") == 1                       # завтра без відключень — без подій
    assert "DTSTART:20261224T140000Z" in lines and "DTEND:20261224T180000Z" in lines
    assert "UID:kpo-3-1-20261224T140000Z@milanakwork.github.io" in lines   # стабільний: оновлення, а не дубль
    assert all(len(l.encode("utf-8")) <= 75 for l in lines)      # згорнуті рядки, кирилиця — 2 байти
    unfolded = text.replace("\r\n ", "")
    assert "SUMMARY:Без світла за графіком · група 3.1" in unfolded
    assert "неофіційний" in unfolded.lower() or "Неофіційний" in unfolded


def test_empty_schedule_gives_calendar_without_events():
    text = cf.ics("1.1", {}, NOW)
    assert "BEGIN:VEVENT" not in text and "X-WR-CALNAME:Світло · група 1.1" in text.replace("\r\n ", "")
