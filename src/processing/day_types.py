"""Тип дня в Києві з дописів Укренерго, ДТЕК і КМДА — для прогнозу графіків.

Типи (у порядку пріоритету):
- «екстрені» — мітка з таблиці outcomes (src/processing/outcomes_from_dtek.py);
- «графіки» — ДТЕК пише «Київ: графіки відключень на …» (або КМДА про Київ),
  чи Укренерго — план на день «в усіх регіонах»;
- «без відключень» — прямо написали, що відключення не прогнозуються / не плануються;
- «невідомо» — Укренерго пише «у частині / більшості регіонів», а про Київ ніхто;
- «тихо» — ніхто нічого не писав (найімовірніше, відключень не було — це припущення).

hours — вікно, коли графіки можуть діяти (з плану Укренерго, по країні), а не години
без світла для групи: ті є лише на картинках ДТЕК. queues — найбільша названа кількість черг.

Історія 2024–2026 звірена й лежить у docs/day_types.csv (source='history'); нові дні
після неї правило рахує з дописів у базі під час кожного збору.

    python -m src.processing.day_types
"""
from __future__ import annotations

import csv
import logging
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from src import db
from src.processing.announcements import MONTHS

log = logging.getLogger(__name__)
KYIV_TZ = ZoneInfo("Europe/Kyiv")
HISTORY = Path(__file__).resolve().parents[2] / "docs" / "day_types.csv"
TYPES = ("екстрені", "графіки", "без відключень", "невідомо", "тихо")
RULE_VERSION = "daytype_rule_v1"

DATE = re.compile(r"\b(\d{1,2})\s+(" + "|".join(MONTHS) + r")\b", re.I)
KYIV = re.compile(r"\bКи[їє]в(?!ськ|щин)\w*|\bстолиц\w*", re.I)
NEG = re.compile(
    r"відключен\w*\s+(?:\w+\s+){0,4}?не\s+(?:прогнозу|плану|застосов|передбача)"
    r"|обмежен\w*\s+(?:\w+\s+){0,3}?не\s+плану|без\s+відключен|не\s+застосовуються\s+у\s+жодному", re.I)
POS_UA = re.compile(
    r"черг\w*\s+відключен|графік\w*\s+погодинн\w*\s+відключен"
    r"|погодинн\w*\s+відключен\w*\s+(?:\w+\s+){0,3}?(?:застосов|діятим|будуть)"
    r"|обмежен\w*\s+(?:\w+\s+){0,4}?(?:діятимуть|застосов\w*|будуть)|\bчерг[аи]\b", re.I)
POS_KYIV = re.compile(
    r"графік\w*\s+(?:стабілізаційн\w*\s+)?відключен|стабілізаційн\w*\s+відключен"
    r"|світло\s+буде\s+відсутн|відключення\s+(?:\w+\s+){0,2}?почнуться|груп\w*\s+світло", re.I)
ALL = re.compile(r"(?:в|у)\s+(?:усіх|всіх)\s+регіон|по\s+всій\s+країні|в\s+усіх\s+областях", re.I)
PART = re.compile(r"(?:в|у)\s+(?:частині|більшості|окремих|деяких|кількох)\s+(?:\w+\s+)?регіон", re.I)
WORDQ = {"одна": 1, "одну": 1, "дві": 2, "три": 3, "чотири": 4, "п’ять": 5, "півтори": 1.5}
QNUM = re.compile(r"від\s*([\d.,]+)\s*до\s*([\d.,]+)\s*черг"
                  r"|(\d(?:[.,]5)?|одна|одну|дві|три|чотири|п[’']ять|півтори)\s+(?:\w+\s+)?черг", re.I)
SPAN = re.compile(r"(\d{1,2})[:.](\d{2})\s*(?:–|-|—|до)\s*(?:(\d{1,2})[:.](\d{2})|(кінця\s+доби))", re.I)


def target(text: str, posted: datetime) -> date | None:
    """Про який день допис: дата в заголовку, інакше «завтра» / «сьогодні»."""
    head = text[:160]
    m = DATE.search(head)
    if m:
        mo = MONTHS[m.group(2).lower()]
        year = posted.year + (1 if mo < posted.month - 6 else 0) - (1 if mo > posted.month + 6 else 0)
        try:
            d = date(year, mo, int(m.group(1)))
        except ValueError:
            return None
        return d if -1 <= (d - posted.date()).days <= 2 else None
    if re.search(r"\bзавтра\b", head, re.I):
        return posted.date() + timedelta(days=1)
    if re.search(r"\bсьогодні\b|\bнаразі\b", head, re.I):
        return posted.date()
    return None


def hours(text: str) -> float | None:
    """Вікно графіків, год. У дописах 2024 року — частина «для побутових споживачів»."""
    s = text
    if "ПОБУТОВИХ" in s:
        s = s[s.find("ПОБУТОВИХ"):]
        s = s[:s.find("ПРОМИСЛ")] if "ПРОМИСЛ" in s else s
    if re.search(r"(?:протягом|впродовж)\s+(?:всієї|усієї)\s+доби|цілодобово", s, re.I):
        return 24.0
    total, seen = 0.0, set()
    for a, b, c, d, end in SPAN.findall(s):
        st = int(a) + int(b) / 60
        en = 24.0 if end else int(c) + int(d) / 60
        if en <= st:
            en += 24
        if (st, en) in seen or en - st > 24:
            continue
        seen.add((st, en))
        total += en - st
    return round(min(total, 24.0), 1) if total else None


def queues(text: str) -> float | None:
    best = None
    for _a, b, w in QNUM.findall(text):
        if b:
            v = float(b.replace(",", "."))
        elif w[0].isdigit():
            v = float(w.replace(",", "."))
        else:
            v = WORDQ.get(w.lower().replace("'", "’"))
        if v and v <= 8:
            best = max(best or 0.0, v)
    return best


def classify(channel: str, text: str) -> str | None:
    """Що допис каже про Київ: 'sched' | 'part' | 'none' | None (нічого)."""
    x = " ".join(text.split())
    if NEG.search(x[:400]) and not POS_KYIV.search(x[:200]):
        return "none" if channel != "dtek_ua" or KYIV.search(x) else None
    if channel in ("dtek_ua", "KyivCityOfficial") and KYIV.search(x[:250]) and POS_KYIV.search(x):
        return "sched"
    if channel == "Ukrenergo" and POS_UA.search(x) and re.search(r"ВІДКЛЮЧЕНН|ОБМЕЖЕНН|черг", x):
        return "part" if PART.search(x) and not ALL.search(x) else "sched"
    return None


def _utc(d: date) -> str:
    return datetime(d.year, d.month, d.day, tzinfo=KYIV_TZ).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def plan_for(conn: sqlite3.Connection, d: date, until: datetime) -> dict:
    """Чи оголосили графіки на день d до моменту until (Укренерго / ДТЕК / КМДА)."""
    best = None
    for ch, pid, ts, text in conn.execute(
            "SELECT channel, post_id, posted_at, text FROM tg_posts WHERE channel IN ('Ukrenergo', 'dtek_ua', 'KyivCityOfficial')"
            " AND posted_at >= ? AND posted_at <= ? ORDER BY posted_at",
            (_utc(d - timedelta(days=2)), until.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))):
        x = " ".join(text.split())
        posted = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(KYIV_TZ)
        if classify(ch, x) == "sched" and target(x, posted) == d:
            h = hours(x) or 0.0
            if best is None or h > best["hours"]:
                best = {"hours": h, "link": f"https://t.me/{ch}/{pid}", "posted_at": ts, "channel": ch}
    return {"known": best is not None, **(best or {"hours": 0.0, "link": None, "posted_at": None, "channel": None})}


def day(conn: sqlite3.Connection, d: date) -> dict:
    """Тип дня d з того, що є в базі (дописи за d−1 … d і мітка екстрених)."""
    ev = []
    for ch, pid, ts, text in conn.execute(
            "SELECT channel, post_id, posted_at, text FROM tg_posts WHERE channel IN ('Ukrenergo', 'dtek_ua', 'KyivCityOfficial')"
            " AND posted_at >= ? AND posted_at < ? ORDER BY posted_at",
            (_utc(d - timedelta(days=1)), _utc(d + timedelta(days=1)))):
        x = " ".join(text.split())
        posted = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(KYIV_TZ)
        k = classify(ch, x)
        if k and target(x, posted) == d:
            ev.append((k, f"https://t.me/{ch}/{pid}", hours(x) if k != "none" else None, queues(x) if k != "none" else None))
    kinds = {e[0] for e in ev}
    em = conn.execute("SELECT emergency_flag FROM outcomes WHERE date = ?", (d.isoformat(),)).fetchone()
    if em and em[0] == 1:
        t = "екстрені"
    elif "sched" in kinds:
        t = "графіки"
    elif "none" in kinds:
        t = "без відключень"
    elif "part" in kinds:
        t = "невідомо"
    else:
        t = "тихо"
    hs = [e[2] for e in ev if e[2]]
    qs = [e[3] for e in ev if e[3]]
    first = next((e[1] for e in ev if e[0] != "none"), ev[0][1] if ev else None)
    eve = plan_for(conn, d, datetime(d.year, d.month, d.day, 20, tzinfo=KYIV_TZ) - timedelta(days=1))
    return {"type": t, "hours": max(hs) if hs else None, "queues": max(qs) if qs else None, "link": first,
            "plan_eve": int(eve["known"]), "plan_hours": eve["hours"] or None}


def _put(conn, d: str, r: dict, source: str) -> None:
    conn.execute("INSERT OR REPLACE INTO day_types (date, type, hours, queues, source, link, plan_eve, plan_hours)"
                 " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (d, r["type"], r["hours"], r["queues"], source, r["link"], r.get("plan_eve"), r.get("plan_hours")))


def apply_history(conn: sqlite3.Connection, path: Path = HISTORY) -> str | None:
    """Звірена історія з файлу. Повертає останню дату в ній."""
    last = None
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            _put(conn, r["дата"], {"type": r["тип"], "hours": float(r["вікно_год"]) if r["вікно_год"] else None,
                                   "queues": float(r["черги"]) if r["черги"] else None, "link": r["джерело"] or None,
                                   "plan_eve": int(r["план_звечора"] or 0),
                                   "plan_hours": float(r["план_год"]) if r["план_год"] else None},
                 "history")
            last = max(last or r["дата"], r["дата"])
    conn.commit()
    return last


def apply_rule(conn: sqlite3.Connection, start: date, until: date) -> dict:
    """Нові дні після історії: щоразу рахуємо заново з дописів, тож сьогоднішній день уточнюється."""
    counts: dict[str, int] = {}
    d = start
    while d <= until:
        r = day(conn, d)
        _put(conn, d.isoformat(), r, RULE_VERSION)
        counts[r["type"]] = counts.get(r["type"], 0) + 1
        d += timedelta(days=1)
    conn.commit()
    return counts


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with db.connect() as conn:
        last = apply_history(conn)
        today = datetime.now(KYIV_TZ).date()
        start = date.fromisoformat(last) + timedelta(days=1) if last else today - timedelta(days=30)
        log.info("тип дня, історія до %s; нові дні: %s", last, apply_rule(conn, start, today))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
