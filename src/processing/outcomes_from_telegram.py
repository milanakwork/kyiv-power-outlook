"""Кандидати в «екстрені доби» з дописів Укренерго й КМДА — для ручної перевірки.

Зведення Міненерго є лише за січень–лютий 2026. Укренерго ж протягом року
окремо повідомляє, коли «у Києві застосовані аварійні відключення» і коли їх
«скасовано». Правило лише ЗНАХОДИТЬ такі дні; у таблицю outcomes вони потрапляють
тільки після перевірки людиною (через docs/label_overrides.csv).

    python -m src.processing.outcomes_from_telegram --since 2026-02-20 --review docs/label_review_ukrenergo.csv
"""
from __future__ import annotations

import argparse
import csv
import logging
import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from src import db
from src.processing.announcements import KYIV_CITY, RETURN_RE
from src.processing.outcomes_from_reports import CANCEL, EMERGENCY, KYIV, sentences

log = logging.getLogger(__name__)
KYIV_TZ = ZoneInfo("Europe/Kyiv")
SOURCES = {"Ukrenergo": "Укренерго", "KyivCityOfficial": "КМДА"}


def kind(sentence: str) -> str | None:
    """'emergency' — оголосили аварійні в Києві; 'end' — скасували / повернулися до графіків."""
    if not (KYIV_CITY.search(sentence) and KYIV.search(sentence)):
        return None
    if EMERGENCY.search(sentence) and (CANCEL.search(sentence) or RETURN_RE.search(sentence)):
        return "end"
    if EMERGENCY.search(sentence):
        return "emergency"
    return None


def candidates(conn: sqlite3.Connection, since: str, until: str | None = None) -> list[dict]:
    """Дні (за київським часом), коли офіційні канали писали про аварійні відключення в Києві,
    і наступний день після кожного — щоб перевірити, коли епізод закінчився."""
    hits: dict[str, list[dict]] = {}
    rows = conn.execute("SELECT channel, post_id, posted_at, text FROM tg_posts WHERE posted_at >= ?"
                        " ORDER BY posted_at", (since,)).fetchall()
    for ch, pid, posted, text in rows:
        d = datetime.fromisoformat(posted.replace("Z", "+00:00")).astimezone(KYIV_TZ)
        if until and d.date().isoformat() > until:
            continue
        for s in sentences(text):
            k = kind(s)
            if k:
                hits.setdefault(d.date().isoformat(), []).append({
                    "kind": k, "time": d.strftime("%H:%M"), "quote": " ".join(s.split())[:300],
                    "link": f"https://t.me/{ch}/{pid}", "source": SOURCES.get(ch, ch)})
                break
    days = set(hits)
    days |= {(date.fromisoformat(d) + timedelta(days=1)).isoformat() for d in hits}
    out = []
    for d in sorted(days):
        h = hits.get(d, [])
        kinds = {x["kind"] for x in h}
        rule = ("екстрені" if "emergency" in kinds and "end" not in kinds else
                "кінець епізоду" if "end" in kinds else "немає згадок")
        out.append({"date": d, "rule": rule, "hits": h})
    return out


def write_review(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:  # -sig: Excel відкриє кирилицю
        w = csv.writer(f)
        w.writerow(["дата", "мітка правила", "що написали (час, джерело)", "посилання",
                    "ваша мітка (екстрені / лише графіки)", "коментар"])
        for r in rows:
            quotes = " | ".join(f"{h['time']}, {h['source']}: «{h['quote']}»" for h in r["hits"])
            links = " ".join(h["link"] for h in r["hits"])
            w.writerow([r["date"], r["rule"], quotes or "у цей день про Київ нічого", links, "", ""])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2026-02-20")
    ap.add_argument("--until")
    ap.add_argument("--review", type=Path, required=True)
    a = ap.parse_args()
    with db.connect() as c:
        rows = candidates(c, a.since, a.until)
    write_review(rows, a.review)
    log.info("для перевірки: %d днів → %s", len(rows), a.review)
