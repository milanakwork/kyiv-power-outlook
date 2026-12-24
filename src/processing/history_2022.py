"""Історія екстрених відключень у Києві за осінь 2022 — 2023 (для навчання моделі).

Чому: модель на сайті бачила лише ~40 початків хвиль (2024–2026) і майже їх не передбачає.
Зима 2022–2023 дала багато нових хвиль після ударів — це вдвічі більше прикладів.

Джерела — публічні канали без ключа (t.me/s/…): ДТЕК (dtek_ua, з 4.11.2022) і Укренерго.
Тоді писали інакше, ніж зараз («📆 2 грудня 💡 Київ та Одеса ⚡️ Екстрені відключення»,
«30 листопада в Києві застосовуються…»), тож правило для 2024–2026 (outcomes_from_dtek) їх
пропускає. Тут:
- допис згадує Київ і екстрені / аварійні відключення, що діють або вводяться → екстрений день;
- день — дата із заголовка («30 листопада», «завтра»), інакше день допису;
- «скасовано» теж означає, що зранку вони діяли → екстрений день (як у правилі ДТЕК);
- день, коли ДТЕК чи Укренерго щось писали, а про екстрені в Києві ні → 0;
- день без жодного допису → невідомо, не враховуємо.
Мітки — docs/label_history_2022.csv (source='history_2022'), переглянуті людиною вибірково.

    python -m src.processing.history_2022 --write docs/label_history_2022.csv   # з дописів у базі
    python -m src.processing.history_2022                                       # CSV → outcomes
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
from src.processing.day_types import target
from src.processing.outcomes_from_reports import EMERGENCY, KYIV

log = logging.getLogger(__name__)
KYIV_TZ = ZoneInfo("Europe/Kyiv")
CHANNELS = ("dtek_ua", "Ukrenergo")
START, END = date(2022, 9, 20), date(2023, 12, 31)
CSV = Path(__file__).resolve().parents[2] / "docs" / "label_history_2022.csv"
SOURCE = "history_2022"

ACTIVE = re.compile(r"застосов\w*|застосув\w*|запровадж\w*|вводит\w*|вводят\w*|введен\w*|ді(?:ють|ятимуть)\b|продовжу\w*|"
                    r"трива\w*|скасова\w*|📆", re.I)
NOT = re.compile(r"\bне\s+(?:\w+\s+)?(?:застосов|запровадж|вводит|діят|плану|прогноз|передбача)|без\s+(?:додаткових\s+)?аварійн|можлив", re.I)
# Пояснення правил і підсумки («під час екстрених…», «повернули світло…») — не про цей день
GENERIC = re.compile(r"повернули\s+світло|відновили\s+електропостачання|під\s+час\s+екстрен|у\s+разі\s+екстрен|якщо\s+.{0,40}екстрен|фейк|не\s+відповіда\w*\s+дійсн|неправдив|немає\s+(?:масових|дефіцит)", re.I)
# 2022: Укренерго часто писало про всю країну — тоді й про Київ
NATION = re.compile(r"(?:в|у)\s+(?:усіх|всіх)\s+(?:регіонах|областях)|по\s+всій\s+(?:Україні|території)", re.I)
# Речення про інші області (без Києва) — не про Київ, навіть якщо Київ є деінде в дописі
OTHER = re.compile(r"Одес|Одещин|Харк|Дніпр|Житомир|Сум[иса]|Полтав|Черніг|Черкас|Запоріж|Львів|Миколаїв|Херсон", re.I)
MASS = re.compile(r"системн\w*\s+аварі\w*|масов\w*\s+знеструмлен\w*|блекаут", re.I)

# Дні після блекауту 23.11.2022: дописів про Київ немає, але Укренерго щодня описує відновлення
# після «системної аварії та масових знеструмлень» (t.me/Ukrenergo, 24–27.11.2022) — світло
# вимикали понад графік. Вписано вручну, з причиною.
OVERRIDES = {d: "після блекауту 23.11: відновлення системи, аварійні відключення (Укренерго, 24–27.11.2022)"
             for d in ("2022-11-24", "2022-11-25", "2022-11-26", "2022-11-27")}
OVERRIDES.update({
    # Жовтень 2022: графіків ще не було, будь-яке обмеження — понад звичайне
    "2022-10-20": "Укренерго ввело контрольовані обмеження в центральних областях, зокрема Київ (t.me/Ukrenergo/1572)",
    "2022-10-21": "Укренерго ввело контрольовані обмеження в Києві й області (t.me/Ukrenergo/1578)",
    # 15.11.2022 — найбільша атака; Укренерго вранці 16.11 підсумовує аварійні відключення по країні
    "2022-11-15": "масована атака 15.11, аварійні відключення по всій країні (t.me/Ukrenergo, 15–16.11.2022)",
})


def is_emergency(text: str) -> bool:
    head = text[:700]
    if GENERIC.search(head):
        return False
    lines = [x.strip() for x in head.split("\n") if x.strip()][:4]
    # Заголовок 2022: «📆 2 грудня / 💡 Київ та Одеса / ⚡️ Екстрені відключення електроенергії»
    if any(KYIV.search(x) for x in lines) and any(EMERGENCY.match(re.sub(r"^\W+", "", x)) for x in lines):
        return True
    for s in re.split(r"(?<=[.!?\n])\s+", head):
        if not (EMERGENCY.search(s) or MASS.search(s)) or NOT.search(s):
            continue
        if KYIV.search(s) or NATION.search(s) or (ACTIVE.search(s) and KYIV.search(head) and not OTHER.search(s)):
            return True
    return False


def label(conn: sqlite3.Connection) -> list[dict]:
    posted, flagged = set(), {}
    for ch, pid, ts, text in conn.execute(
            f"SELECT channel, post_id, posted_at, text FROM tg_posts WHERE channel IN ({','.join('?' * len(CHANNELS))})"
            " AND posted_at >= ? AND posted_at < ? ORDER BY posted_at",
            (*CHANNELS, START.isoformat(), (END + timedelta(days=2)).isoformat())):
        at = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(KYIV_TZ)
        posted.add(at.date())
        if is_emergency(text):
            d = target(text, at) or at.date()
            flagged.setdefault(d, f"https://t.me/{ch}/{pid} · " + " ".join(text[:140].split()))
    out, d = [], START
    while d <= END:
        if d.isoformat() in OVERRIDES and d not in flagged:
            out.append({"дата": d.isoformat(), "екстрені": 1, "джерело": OVERRIDES[d.isoformat()]})
        elif d in flagged:
            out.append({"дата": d.isoformat(), "екстрені": 1, "джерело": flagged[d]})
        elif d in posted:
            out.append({"дата": d.isoformat(), "екстрені": 0, "джерело": "дописи цього дня без екстрених у Києві"})
        d += timedelta(days=1)
    return out


def write(rows: list[dict], path: Path = CSV) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["дата", "екстрені", "джерело"])
        w.writeheader()
        w.writerows(rows)


def apply(conn: sqlite3.Connection, path: Path = CSV) -> int:
    n = 0
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            flag = int(r["екстрені"]) if r["екстрені"] else None
            conn.execute(
                "INSERT INTO outcomes (date, regime, emergency_flag, source, note) VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT(date) DO UPDATE SET regime=excluded.regime, emergency_flag=excluded.emergency_flag,"
                " source=excluded.source, note=excluded.note WHERE outcomes.source NOT IN ('manual', 'dtek_review')",
                (r["дата"], {1: "emergency", 0: "schedule", None: "unclear"}[flag], flag, SOURCE, r["джерело"]))
            n += 1
    conn.commit()
    return n


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", metavar="CSV")
    a = ap.parse_args()
    with db.connect() as c:
        if a.write:
            rows = label(c)
            write(rows, Path(a.write))
            log.info("днів: %d, екстрених: %d", len(rows), sum(r["екстрені"] for r in rows))
        else:
            log.info("історія 2022–2023: %d днів у outcomes", apply(c))
