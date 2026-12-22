"""Мітка «чи були в Києві екстрені відключення» зі зведень Міненерго.

Правило (версія mev_rule_v2), до будь-якого навчання моделі:

1. Ділимо текст на речення й лишаємо ті, що про місто Київ
   («Київ», «Києві», «столиця»). Самі «Київська область» / «Київщина» не рахуються.
2. Речення ЕКСТРЕНЕ, якщо в ньому є «екстрені / аварійні відключення»,
   «аварійні графіки», «аварійні обмеження», «ГАВ» або «мережеві обмеження».
   (v2, 15.12.2026: «мережеві обмеження» в Києві теж екстрений режим —
   рішення авторки проєкту після перегляду зведень за січень 2026.)
3. Якщо в тому ж реченні сказано, що їх скасовано або місто повернулося
   до графіків, речення СКАСУВАННЯ.
4. День = 1 (екстрені), якщо є хоча б одне екстрене речення без скасування.
   День = 0, якщо про екстрені в Києві не сказано нічого.
   День = None (неясно), якщо є лише скасування: такі дні дивиться людина.

Правило свідомо просте: кожну його помилку видно й можна виправити. Перед
навчанням його перевіряють вручну на 30 днях (план: збіг ≥ 90%).

Ручні поправки людини лежать у docs/label_overrides.csv (source = 'manual')
і мають пріоритет над правилом: правило їх ніколи не перезаписує.

    python -m src.processing.outcomes_from_reports --review docs/label_review_2026.csv
"""
from __future__ import annotations

import argparse
import csv
import logging
import random
import re
import sqlite3
from pathlib import Path

from src import db

log = logging.getLogger(__name__)
RULE_VERSION = "mev_rule_v2"

KYIV = re.compile(r"\b(?:Ки[єї]в(?!ськ|щин)\w*|столиц\w*)", re.I)
EMERGENCY = re.compile(
    r"(?:екстрен\w*|аварійн\w*|мережев\w*)\s+(?:\w+\s+){0,2}?(?:відключен\w*|графік\w*|обмежен\w*|знеструмлен\w*)"
    r"|\bГАВ\b", re.I)
CANCEL = re.compile(
    r"скасова\w*|відмін\w*|повернул\w*\s+(?:\w+\s+){0,3}?до\s+(?:\w+\s+){0,2}?графік"
    r"|повернення\s+до\s+(?:\w+\s+){0,2}?графік\w*\s+відбул|не\s+застосову\w*", re.I)


def sentences(text: str) -> list[str]:
    flat = re.sub(r"\s*\n\s*", " ", text)
    # «м. Києві», «вул. Хрещатик», «обл.» — не кінець речення
    flat = re.sub(r"\b(м|вул|просп|обл|р-н|ст|пров)\.\s+", lambda m: m.group(1) + ".\u2060", flat)
    # нове речення може починатися з емодзі («❗️ Через…»), тому дозволяємо символи перед великою літерою
    parts = re.split(r"(?<=[.!?])\s+(?=[^\w\s]*\s*[А-ЯІЇЄҐA-Z«])", flat)
    return [s.replace("\u2060", " ").strip() for s in parts if s.strip()]


def label(text: str) -> dict:
    """→ {'emergency': 1|0|None, 'quote': речення-доказ, 'kind': emergency|cancel|none}"""
    emergency, cancel = [], []
    for s in sentences(text):
        if not KYIV.search(s) or not EMERGENCY.search(s):
            continue
        (cancel if CANCEL.search(s) else emergency).append(s)
    if emergency:
        return {"emergency": 1, "quote": emergency[0], "kind": "emergency"}
    if cancel:
        return {"emergency": None, "quote": cancel[0], "kind": "cancel"}
    kyiv = next((s for s in sentences(text) if KYIV.search(s)), "")
    return {"emergency": 0, "quote": kyiv, "kind": "none"}


def apply(conn: sqlite3.Connection) -> dict:
    """Мітки для всіх зведень → таблиця outcomes (source = версія правила).
    Дні, де є мітка з YASNO (наш власний збір), не перезаписуємо."""
    counts = {1: 0, 0: 0, None: 0}
    for d, text in conn.execute("SELECT report_date, text FROM reports_raw ORDER BY report_date").fetchall():
        lab = label(text or "")
        counts[lab["emergency"]] += 1
        conn.execute(
            "INSERT INTO outcomes (date, regime, emergency_flag, source, note) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(date) DO UPDATE SET regime=excluded.regime,"
            " emergency_flag=excluded.emergency_flag, source=excluded.source, note=excluded.note"
            " WHERE outcomes.source NOT IN ('yasno', 'manual', 'dtek_review', 'dtek_rule_v1')",
            (d, {1: "emergency", 0: "schedule", None: "unclear"}[lab["emergency"]],
             lab["emergency"], RULE_VERSION, lab["quote"][:500]),
        )
    conn.commit()
    return {"emergency": counts[1], "schedule": counts[0], "unclear": counts[None]}


OVERRIDES = Path(__file__).resolve().parents[2] / "docs" / "label_overrides.csv"


def apply_overrides(conn: sqlite3.Connection, path: Path = OVERRIDES) -> int:
    """Ручні мітки людини (дата, 1/0, коментар) → outcomes з source='manual'."""
    if not path.exists():
        return 0
    n = 0
    with path.open(encoding="utf-8") as f:
        reader = csv.reader(f)
        next(reader, None)
        for row in reader:
            if not row or not row[0].strip():
                continue
            d, flag, note = row[0].strip(), int(row[1]), (row[2] if len(row) > 2 else "")
            conn.execute(
                "INSERT INTO outcomes (date, regime, emergency_flag, source, note) VALUES (?, ?, ?, 'manual', ?)"
                " ON CONFLICT(date) DO UPDATE SET regime=excluded.regime, emergency_flag=excluded.emergency_flag,"
                " source='manual', note=excluded.note WHERE outcomes.source != 'yasno'",
                (d, "emergency" if flag else "schedule", flag, note),
            )
            n += 1
    conn.commit()
    return n


def review_sample(conn: sqlite3.Connection, n: int = 30, seed: int = 2026) -> list[dict]:
    """30 днів для ручної перевірки: усі «неясні», далі порівну екстрених і
    звичайних. Насіння фіксоване, тож вибірку можна відтворити."""
    rows = conn.execute(
        "SELECT o.date, o.emergency_flag, o.note, r.source_url FROM outcomes o"
        " JOIN reports_raw r ON r.report_date = o.date WHERE o.source = ? ORDER BY o.date",
        (RULE_VERSION,),
    ).fetchall()
    rows = [tuple(r) for r in rows]
    rnd = random.Random(seed)
    unclear = [r for r in rows if r[1] is None]
    pos = [r for r in rows if r[1] == 1]
    neg = [r for r in rows if r[1] == 0]
    rnd.shuffle(pos), rnd.shuffle(neg)
    left = max(0, n - len(unclear))
    pick = unclear[:n] + pos[: (left + 1) // 2] + neg[: left // 2]
    if len(pick) < n:  # якщо одного класу замало, добираємо іншим
        rest = [r for r in pos + neg if r not in pick]
        pick += rest[: n - len(pick)]
    return [{"date": r[0], "rule": {1: "екстрені", 0: "лише графіки", None: "неясно"}[r[1]],
             "quote": r[2], "pdf": r[3]} for r in sorted(pick)]


def write_review(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:  # -sig: Excel відкриє кирилицю
        w = csv.writer(f)
        w.writerow(["дата", "мітка правила", "речення зі зведення", "PDF",
                    "ваша мітка (екстрені / лише графіки)", "коментар"])
        for r in rows:
            w.writerow([r["date"], r["rule"], r["quote"], r["pdf"], "", ""])


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--review", type=Path, help="куди записати 30 днів для ручної перевірки")
    args = ap.parse_args()
    with db.connect() as conn:
        log.info("мітки за правилом: %s", apply(conn))
        log.info("ручних поправок: %d", apply_overrides(conn))
        if args.review:
            rows = review_sample(conn)
            write_review(rows, args.review)
            log.info("для перевірки: %d днів → %s", len(rows), args.review)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
