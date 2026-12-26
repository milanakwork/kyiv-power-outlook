"""Що кажуть офіційні джерела: дописи Укренерго й КМДА → прозорі ознаки.

Правила, а не мовна модель (без ключів, кожну помилку видно):

- «Завтра, 16 грудня … графіки погодинних відключень (від 0,5 до 3,5 черг)» →
  офіційний план на 16.12: погодинні відключення, до 3,5 черг.
- «… відключення не застосовуватимуться / не прогнозуються» → план без відключень.
- Речення про місто Київ + «знеструмлен…» → після атаки частина Києва без світла.
- Речення про місто Київ + «екстрені / аварійні відключення» (те саме правило,
  що й для зведень Міненерго) → у Києві оголосили екстрені відключення.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timedelta, timezone

from src.processing import news
from src.processing.outcomes_from_reports import CANCEL, EMERGENCY, KYIV, sentences

MONTHS = {"січня": 1, "лютого": 2, "березня": 3, "квітня": 4, "травня": 5, "червня": 6, "липня": 7,
          "серпня": 8, "вересня": 9, "жовтня": 10, "листопада": 11, "грудня": 12}
TOMORROW_RE = re.compile(r"Завтра,?\s+(\d{1,2})\s+(" + "|".join(MONTHS) + r")", re.I)
# Без «Завтра,»: «25 грудня у більшості областей … діятимуть» (так Укренерго написало 24.12.2026).
DATE_RE = re.compile(r"\b(\d{1,2})\s+(" + "|".join(MONTHS) + r")", re.I)
PLAN_WORDS = re.compile(r"діятимуть|застосовуватиму", re.I)
QUEUES_RE = re.compile(r"від\s*([\d.,]+)\s*до\s*([\d.,]+)\s*черг", re.I)
NONE_RE = re.compile(r"відключен\w*\s+(?:\w+\s+){0,3}?не\s+(?:застосовуват|прогнозу|плану)", re.I)
DAMAGE_RE = re.compile(r"знеструмлен\w*", re.I)
# «у м. Києві», «столиці» — але не «Київській області» / «Київщині»
RETURN_RE = re.compile(r"поверта\w*\s+(?:\w+\s+){0,3}?до\s+(?:\w+\s+){0,2}?(?:графік|знеструмлен)", re.I)
KYIV_CITY = re.compile(r"(?:м\.\s*)?\bКи[єї]в(?!ськ|щин)\w*|\bстолиц\w*", re.I)


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def plan_for_tomorrow(text: str, posted_at: str) -> dict | None:
    """Офіційний план Укренерго на завтра з допису або None, якщо допис не про це."""
    posted = datetime.fromisoformat(posted_at.replace("Z", "+00:00")).date()

    def day(m) -> date | None:
        month = MONTHS[m.group(2).lower()]
        year = posted.year + (1 if month < posted.month else 0)  # «Завтра, 1 січня» у грудні
        try:
            return date(year, month, int(m.group(1)))
        except ValueError:
            return None

    m = TOMORROW_RE.search(text)
    target = day(m) if m else None
    if target is None:
        # Запасне правило: дата саме на завтра (за київським часом) і слова про графіки.
        kyiv = (datetime.fromisoformat(posted_at.replace("Z", "+00:00")) + timedelta(hours=2)).date()
        if not PLAN_WORDS.search(text):
            return None
        target = next((t for t in map(day, DATE_RE.finditer(text)) if t == kyiv + timedelta(days=1)), None)
        if target is None:
            return None
    q = QUEUES_RE.search(text)
    if q:
        return {"date": target.isoformat(), "outages": True, "queues_min": _num(q.group(1)),
                "queues_max": _num(q.group(2))}
    if NONE_RE.search(text):
        return {"date": target.isoformat(), "outages": False, "queues_min": 0.0, "queues_max": 0.0}
    return {"date": target.isoformat(), "outages": None, "queues_min": None, "queues_max": None}


def kyiv_facts(text: str) -> dict:
    """Що допис каже саме про місто Київ: знеструмлення після атаки, екстрені відключення."""
    damage = emergency = None
    for s in sentences(text):
        if not KYIV_CITY.search(s) or not KYIV.search(s):
            continue
        if DAMAGE_RE.search(s) and damage is None:
            damage = s
        if EMERGENCY.search(s) and not CANCEL.search(s) and not RETURN_RE.search(s) and emergency is None:
            emergency = s
    return {"damage": damage, "emergency": emergency}


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def official(conn: sqlite3.Connection, now: datetime, target: date) -> dict:
    """Усе, що офіційні джерела сказали до `now`: план на `target` і факти про Київ за 24 год."""
    out = {"plan": None, "plan_today": None, "damage": None, "emergency": None}
    rows = conn.execute(
        # Лише офіційні канали: новини медіа (src/processing/news.py) — окремий сигнал
        "SELECT channel, post_id, posted_at, text FROM tg_posts WHERE channel IN ('Ukrenergo', 'KyivCityOfficial')"
        " AND posted_at <= ? AND posted_at >= ? ORDER BY posted_at DESC",
        (_iso(now), _iso(now - timedelta(days=2))),
    ).fetchall()
    day_ago = _iso(now - timedelta(hours=24))
    for ch, pid, posted, text in rows:
        link = f"https://t.me/{ch}/{pid}"
        src = {"Ukrenergo": "Укренерго", "KyivCityOfficial": "КМДА"}.get(ch, ch)
        if out["plan"] is None and ch == "Ukrenergo":
            p = plan_for_tomorrow(text, posted)
            if p and p["date"] == target.isoformat():
                out["plan"] = {**p, "posted_at": posted, "link": link, "source": src}
        if out["plan_today"] is None and ch == "Ukrenergo":
            p = plan_for_tomorrow(text, posted)
            if p and p["date"] == (target - timedelta(days=1)).isoformat():
                out["plan_today"] = {**p, "posted_at": posted, "link": link, "source": src}
        if posted < day_ago:
            continue
        f = kyiv_facts(text)
        for k in ("damage", "emergency"):
            if f[k] and out[k] is None:
                # Назви об'єктів і адреси на сайт не виносимо (розділ 10 плану): тоді — загальний опис
                q = news.safe_quote(f[k][:280]) or (news.summary(f[k]) + " у Києві" if k == "damage"
                                                     else "У Києві застосовують екстрені відключення")
                out[k] = {"quote": q, "posted_at": posted, "link": link, "source": src}
    return out
