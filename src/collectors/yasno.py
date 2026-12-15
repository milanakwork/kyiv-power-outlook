"""Колектор графіків YASNO для Києва.

Що відомо про відповідь (перевірено 15.12.2026, приклад у tests/fixtures/):
  { "1.1": {"today": {...}, "tomorrow": {...}, "updatedOn": "..."}, ... "60.1": {...} }
  день: {"slots": [{"start": хв, "end": хв, "type": "..."}], "date": "...", "status": "..."}
  бачені status: ScheduleApplies, WaitingForSchedule; type: Definite, NotPlanned.

Значення для екстрених відключень ми ще НЕ бачили. Тому статуси й типи
записуємо як є, нічого не перекладаємо в planned/emergency. Мітку «екстрена доба»
визначимо окремим правилом (рекомендація 2 з оцінки), коли побачимо такий день.

Сиру відповідь зберігаємо, лише коли графік змінився: інакше за 56 днів було б
~70 МБ однакових файлів. Кожен запит усе одно записується в schedule_snapshots
і fetch_log, тож хронологія повна.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3

from src import config, db
from src.collectors.common import FetchError, fetch, iso, rel, save_raw, utc_now

log = logging.getLogger(__name__)
SOURCE = "yasno"


def summarize(payload: dict) -> dict:
    """Чиста функція: з відповіді YASNO робить короткий опис знімка.
    Невідомі або відсутні поля не ламають розбір, а просто пропускаються."""
    if not isinstance(payload, dict):
        raise ValueError(f"очікував JSON-об'єкт, отримав {type(payload).__name__}")

    statuses = {"today": set(), "tomorrow": set()}
    slot_types: set[str] = set()
    updated: list[str] = []
    stable_view = {}  # те саме без updatedOn, для хешу змін

    for group, info in payload.items():
        if not isinstance(info, dict):
            continue
        if info.get("updatedOn"):
            updated.append(info["updatedOn"])
        stable_view[group] = {k: v for k, v in info.items() if k != "updatedOn"}
        for day in ("today", "tomorrow"):
            d = info.get(day)
            if not isinstance(d, dict):
                continue
            if d.get("status") is not None:
                statuses[day].add(str(d["status"]))
            for slot in d.get("slots") or []:
                if isinstance(slot, dict) and slot.get("type") is not None:
                    slot_types.add(str(slot["type"]))

    canonical = json.dumps(stable_view, sort_keys=True, ensure_ascii=False)
    return {
        "content_hash": hashlib.sha256(canonical.encode()).hexdigest()[:16],
        "n_groups": len(stable_view),
        "statuses_today": ",".join(sorted(statuses["today"])) or None,
        "statuses_tomorrow": ",".join(sorted(statuses["tomorrow"])) or None,
        "slot_types": ",".join(sorted(slot_types)) or None,
        "updated_on_max": max(updated) if updated else None,
    }


def _last_snapshot(conn: sqlite3.Connection):
    return conn.execute(
        "SELECT content_hash, raw_path FROM schedule_snapshots ORDER BY id DESC LIMIT 1"
    ).fetchone()


def collect(conn: sqlite3.Connection) -> bool:
    ts = utc_now()
    try:
        resp = fetch(config.YASNO_URL)
        payload = resp.json()
        summary = summarize(payload)
    except (FetchError, ValueError) as exc:
        status = getattr(exc, "http_status", None)
        log.error("YASNO: %s", exc)
        db.log_fetch(conn, SOURCE, iso(ts), ok=False, http_status=status, error=str(exc))
        return False

    prev = _last_snapshot(conn)
    changed = prev is None or prev["content_hash"] != summary["content_hash"]
    raw_path = rel(save_raw(SOURCE, ts, resp.content)) if changed else prev["raw_path"]

    conn.execute(
        "INSERT INTO schedule_snapshots (ts_fetched, raw_path, content_hash, changed,"
        " n_groups, statuses_today, statuses_tomorrow, slot_types, updated_on_max)"
        " VALUES (:ts, :raw, :content_hash, :changed, :n_groups, :statuses_today,"
        " :statuses_tomorrow, :slot_types, :updated_on_max)",
        {"ts": iso(ts), "raw": raw_path, "changed": int(changed), **summary},
    )
    db.log_fetch(conn, SOURCE, iso(ts), ok=True, http_status=resp.status_code, raw_path=raw_path)
    log.info(
        "YASNO: %d груп, сьогодні=%s, завтра=%s, %s",
        summary["n_groups"], summary["statuses_today"], summary["statuses_tomorrow"],
        "ЗМІНИВСЯ" if changed else "без змін",
    )
    return True


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with db.connect() as c:
        raise SystemExit(0 if collect(c) else 1)
