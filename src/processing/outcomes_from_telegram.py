"""Кандидати в «екстрені доби» з дописів Укренерго й КМДА — для ручної перевірки.

Зведення Міненерго є лише за січень–лютий 2026. Укренерго ж протягом року
окремо повідомляє, коли «у Києві застосовані аварійні відключення» і коли їх
«скасовано».

Правило ukrenergo_rule_v2 (ПОПЕРЕДНІ мітки, доки людина не перевірить таблицю):
- у день є допис про аварійні в Києві (або про їх скасування — отже, зранку вони діяли) → 1;
- або про масштабне знеструмлення районів Києва після атаки (v2: v1 такі дні пропускало,
  бо в тексті немає слова «аварійні», хоча світла не було понад графік) → 1;
- у день Укренерго щось публікував, але про аварійні в Києві нічого → 0
  (ПРИПУЩЕННЯ: про екстрені в столиці Укренерго повідомляє завжди);
- у день дописів не було → невідомо, день пропускаємо.
Перевірені людиною мітки (manual), зведення Міненерго й наш збір YASNO правило не перезаписує.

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


# «масштабне знеструмлення», «значна частина споживачів … знеструмлена» — не локальна аварія
MASS_OFF = re.compile(
    r"масштабн\w*\s+(?:\w+\s+){0,2}?знеструмлен\w*"
    r"|значн\w*\s+частин\w*\s+(?:\w+\s+){0,4}?знеструмлен\w*"
    r"|знеструмлен\w*\s+(?:\w+\s+){0,3}?значн\w*\s+частин\w*", re.I)
OFF = re.compile(r"знеструмл\w*", re.I)


def kind(sentence: str, following: str = "") -> str | None:
    """'emergency' — оголосили аварійні в Києві; 'end' — скасували / повернулися до графіків;
    'blackout' — масштабне знеструмлення в Києві після атаки. following — наступне речення:
    Укренерго часто пише «…живлення частини м. Київ. Внаслідок цього значна частина споживачів знеструмлена»."""
    if not (KYIV_CITY.search(sentence) and KYIV.search(sentence)):
        return None
    if EMERGENCY.search(sentence) and (CANCEL.search(sentence) or RETURN_RE.search(sentence)):
        return "end"
    if EMERGENCY.search(sentence):
        return "emergency"
    if OFF.search(sentence) and MASS_OFF.search(sentence + " " + following):
        return "blackout"
    return None


def candidates(conn: sqlite3.Connection, since: str, until: str | None = None) -> list[dict]:
    """Дні (за київським часом), коли офіційні канали писали про аварійні відключення в Києві,
    і наступний день після кожного — щоб перевірити, коли епізод закінчився."""
    hits: dict[str, list[dict]] = {}
    # Мітки — лише з офіційних каналів, не з новин медіа
    rows = conn.execute("SELECT channel, post_id, posted_at, text FROM tg_posts WHERE posted_at >= ?"
                        " AND channel IN ('Ukrenergo', 'KyivCityOfficial') ORDER BY posted_at", (since,)).fetchall()
    for ch, pid, posted, text in rows:
        d = datetime.fromisoformat(posted.replace("Z", "+00:00")).astimezone(KYIV_TZ)
        if until and d.date().isoformat() > until:
            continue
        ss = sentences(text)
        for i, s in enumerate(ss):
            k = kind(s, ss[i + 1] if i + 1 < len(ss) else "")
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
        rule = ("екстрені" if kinds & {"emergency", "blackout"} and "end" not in kinds else
                "кінець епізоду" if "end" in kinds else "немає згадок")
        out.append({"date": d, "rule": rule, "hits": h})
    return out


RULE_VERSION = "ukrenergo_rule_v2"


def apply(conn: sqlite3.Connection, since: str, until: str) -> dict:
    found = {r["date"]: r for r in candidates(conn, since, until) if r["hits"]}
    posted = set()
    for (ts,) in conn.execute("SELECT posted_at FROM tg_posts WHERE channel = 'Ukrenergo' AND posted_at >= ?", (since,)):
        posted.add(datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(KYIV_TZ).date().isoformat())
    counts = {1: 0, 0: 0}
    d, end = date.fromisoformat(since), date.fromisoformat(until)
    while d <= end:
        key = d.isoformat()
        d += timedelta(days=1)
        if key in found:
            flag, note = 1, found[key]["hits"][0]["quote"]
        elif key in posted:
            flag, note = 0, "Укренерго публікував дописи, про аварійні в Києві — нічого"
        else:
            continue
        counts[flag] += 1
        conn.execute(
            "INSERT INTO outcomes (date, regime, emergency_flag, source, note) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(date) DO UPDATE SET regime=excluded.regime, emergency_flag=excluded.emergency_flag,"
            " source=excluded.source, note=excluded.note"
            " WHERE outcomes.source NOT IN ('yasno', 'manual', 'mev_rule_v1', 'mev_rule_v2',"
            " 'dtek_review', 'dtek_rule_v1')",
            (key, "emergency" if flag else "schedule", flag, RULE_VERSION, note[:500]),
        )
    conn.commit()
    return {"emergency": counts[1], "schedule": counts[0]}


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
    ap.add_argument("--review", type=Path)
    ap.add_argument("--apply", action="store_true", help="записати попередні мітки в outcomes")
    a = ap.parse_args()
    until = a.until or (datetime.now(KYIV_TZ).date() - timedelta(days=1)).isoformat()
    with db.connect() as c:
        if a.apply:
            log.info("попередні мітки (%s): %s", RULE_VERSION, apply(c, a.since, until))
        if a.review:
            rows = candidates(c, a.since, until)
            write_review(rows, a.review)
            log.info("для перевірки: %d днів → %s", len(rows), a.review)
