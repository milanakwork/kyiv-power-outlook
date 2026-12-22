"""Мітки «екстрені в Києві» з дописів ДТЕК (публічний канал t.me/s/dtek_ua).

Чому окремо від Укренерго: Укренерго часто пише «у більшості регіонів», не
називаючи Києва, і правило ukrenergo_rule_v2 ставило таким дням 0. Звірка
22.12.2026 знайшла так 22 пропущені екстрені дні 2026 року. ДТЕК називає місто
прямо й повідомляє і про початок, і про скасування.

Два джерела міток:
- docs/label_dtek.csv (source='dtek_review') — історія 2025–2026, звірена за дописами
  ДТЕК, КМДА, КМВА, Суспільного Київ і Укренерго. Порожня мітка = невідомо.
- правило dtek_rule_v1 — для нових днів. Лише додає екстрені дні (мітка 1):
  мовчання ДТЕК саме по собі не доводить, що їх не було.

Рішення авторки (22.12.2026): екстрені лише в частині міста — теж екстрений день.
Мітки 'manual' (docs/label_overrides.csv) головніші й ніколи не перезаписуються.

    python -m src.processing.outcomes_from_dtek
"""
from __future__ import annotations

import csv
import logging
import re
import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from src import db
from src.processing.outcomes_from_reports import sentences

log = logging.getLogger(__name__)
KYIV_TZ = ZoneInfo("Europe/Kyiv")
CHANNEL = "dtek_ua"
RULE_VERSION = "dtek_rule_v1"
REVIEWED = Path(__file__).resolve().parents[2] / "docs" / "label_dtek.csv"

CITY = re.compile(r"\bКи[єї]в(?!ськ|щин)\w*|\bстолиц\w*", re.I)
EMERG = re.compile(r"екстрен\w*\s+(?:\w+\s+){0,2}?відключен\w*", re.I)
# «застосовуються», «введені», «розпорядження дає Укренерго» (2024: заголовок без дієслова)
ACTIVE = re.compile(r"застосов(?:ан|ує|ую)\w*|запровадж\w*|введен\w*|розпорядж\w*|трива(?:є|ють)\b|ді(?:ють|яти)\b", re.I)
NOT = re.compile(r"\bне\s+(?:\w+\s+)?(?:застосов|запровадж|вводит|діят)", re.I)
END = re.compile(r"скасован\w*|поверта\w*\s+(?:\w+\s+){0,2}?до\s+(?:\w+\s+){0,2}?графік", re.I)


def kind(text: str) -> str | None:
    """'emergency' — екстрені в Києві діють; 'end' — їх скасували (отже, цього дня вони діяли)."""
    found = None
    for s in sentences(text):
        if not CITY.search(s) or not EMERG.search(s):
            continue
        if END.search(s):
            found = found or "end"
        elif ACTIVE.search(s) and not NOT.search(s):
            return "emergency"
    return found


def _utc(d: date) -> str:
    return datetime.combine(d, time(0), KYIV_TZ).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def on_day(conn: sqlite3.Connection, d: date, now: datetime | None = None) -> str | None:
    """Посилання на допис, за яким день d у Києві екстрений; None — таких дописів немає.
    now — не заглядати далі цього моменту (для прогнозу)."""
    until = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if now else "9999"
    for pid, text in conn.execute(
            "SELECT post_id, text FROM tg_posts WHERE channel = ? AND posted_at >= ? AND posted_at < ?"
            " AND posted_at <= ? ORDER BY posted_at", (CHANNEL, _utc(d), _utc(d + timedelta(days=1)), until)):
        if kind(text):
            return f"https://t.me/{CHANNEL}/{pid}"
    return None


def _put(conn, d: str, flag: int | None, source: str, note: str, keep: tuple[str, ...]) -> None:
    conn.execute(
        "INSERT INTO outcomes (date, regime, emergency_flag, source, note) VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT(date) DO UPDATE SET regime=excluded.regime, emergency_flag=excluded.emergency_flag,"
        f" source=excluded.source, note=excluded.note WHERE outcomes.source NOT IN ({','.join('?' * len(keep))})",
        (d, {1: "emergency", 0: "schedule", None: "unclear"}[flag], flag, source, note, *keep))


def apply_reviewed(conn: sqlite3.Connection, path: Path = REVIEWED) -> int:
    n = 0
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            _put(conn, r["дата"], int(r["екстрені"]) if r["екстрені"] else None, "dtek_review",
                 " · ".join(x for x in (r["масштаб"], r["джерело"]) if x), ("manual",))
            n += 1
    conn.commit()
    return n


def apply_rule(conn: sqlite3.Connection, until: date) -> int:
    """Екстрені дні до `until` включно за дописами, які вже є в базі."""
    first = conn.execute("SELECT MIN(posted_at) FROM tg_posts WHERE channel = ?", (CHANNEL,)).fetchone()[0]
    if not first:
        return 0
    d, n = datetime.fromisoformat(first.replace("Z", "+00:00")).astimezone(KYIV_TZ).date(), 0
    while d <= until:
        link = on_day(conn, d)
        if link:
            _put(conn, d.isoformat(), 1, RULE_VERSION, link, ("manual", "dtek_review"))
            n += 1
        d += timedelta(days=1)
    conn.commit()
    return n


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with db.connect() as c:
        log.info("звірених міток: %d", apply_reviewed(c))
        log.info("екстрених днів за правилом ДТЕК: %d", apply_rule(c, datetime.now(KYIV_TZ).date() - timedelta(days=1)))
