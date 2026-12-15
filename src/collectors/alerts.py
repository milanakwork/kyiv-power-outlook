"""Колектор повітряних тривог alerts.in.ua для Києва.

Чому історія, а не «активні тривоги»
------------------------------------
Якщо раз на 30 хв питати /v1/alerts/active.json, тривога, що почалася й
закінчилася між двома запусками, не потрапить у дані зовсім, а початок і кінець
решти будуть відомі з точністю ±30 хв. Ендпоінт історії
/v1/regions/{uid}/alerts/month_ago.json віддає всі тривоги за місяць із точним
started_at / finished_at, загрозами й зміною рівня. Тому беремо лише його,
кілька разів на добу (ALERTS_EVERY_HOURS у collect.py), і оновлюємо рядки за id.
Бонус: перший же запуск дасть місяць історії до початку нашого збору.

Документація: https://devs.alerts.in.ua/ (прочитано 15.12.2026)
  - токен у заголовку Authorization: Bearer (не в URL, щоб не потрапив у логи);
  - історія має окремий ліміт 2 запити на хвилину;
  - 401 — токен неправильний або відкликаний, 429 — перевищено ліміт.

Структуру відповіді взято з документації, справжню відповідь ще не бачили.
Тому сиру відповідь зберігаємо завжди (стиснуту), а розбір не падає на
відсутніх полях.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import time

from src import config, db
from src.collectors.common import FetchError, fetch, iso, norm_ts, rel, save_raw, utc_now

log = logging.getLogger(__name__)
SOURCE = "alerts"
HISTORY_LIMIT_PAUSE = 31  # секунд між запитами історії: ліміт 2 на хвилину


def parse(payload: dict) -> dict[str, list[dict]]:
    """Чиста функція: відповідь історії → рядки для трьох таблиць."""
    if not isinstance(payload, dict) or not isinstance(payload.get("alerts"), list):
        raise ValueError("у відповіді немає списку alerts")

    alerts, threats, levels = [], [], []
    for a in payload["alerts"]:
        if not isinstance(a, dict) or a.get("id") is None:
            continue
        aid = int(a["id"])
        alerts.append({
            "alert_id": aid,
            "location_uid": _s(a.get("location_uid")),
            "location_title": a.get("location_title"),
            "location_type": a.get("location_type"),
            "location_oblast": a.get("location_oblast"),
            "alert_type": a.get("alert_type"),
            "alert_level": a.get("alert_level"),
            "started_at": norm_ts(a.get("started_at")),
            "finished_at": norm_ts(a.get("finished_at")),
            "updated_at": norm_ts(a.get("updated_at")),
            "notes": a.get("notes") or None,
        })
        for t in a.get("threats") or []:
            if not isinstance(t, dict) or t.get("id") is None:
                continue
            threats.append({
                "threat_id": int(t["id"]),
                # у Києві загроза дублюється по районах: якщо району немає, беремо uid тривоги
                "location_uid": _s(t.get("location_uid")) or _s(a.get("location_uid")) or "",
                "alert_id": aid,
                "threat_type": t.get("threat_type"),
                "level": t.get("level"),
                "started_at": norm_ts(t.get("started_at")),
                "finished_at": norm_ts(t.get("finished_at")),
                "source_message": t.get("source_message"),
            })
        for lv in a.get("alert_level_history") or []:
            if isinstance(lv, dict) and lv.get("started_at"):
                levels.append({
                    "alert_id": aid,
                    "level": lv.get("level"),
                    "started_at": norm_ts(lv["started_at"]),
                    "finished_at": norm_ts(lv.get("finished_at")),
                })
    return {"alerts": alerts, "threats": threats, "levels": levels}


def _s(v) -> str | None:
    return None if v is None else str(v)


def store(conn: sqlite3.Connection, parsed: dict, ts: str) -> tuple[int, int]:
    """Upsert за id. Повертає (нових тривог, оновлених тривог)."""
    known = {
        r[0] for r in conn.execute(
            f"SELECT alert_id FROM alerts WHERE alert_id IN "
            f"({','.join('?' * len(parsed['alerts']))})",
            [a["alert_id"] for a in parsed["alerts"]],
        )
    } if parsed["alerts"] else set()

    conn.executemany(
        """INSERT INTO alerts (alert_id, location_uid, location_title, location_type,
               location_oblast, alert_type, alert_level, started_at, finished_at,
               updated_at, notes, first_seen, last_seen)
           VALUES (:alert_id, :location_uid, :location_title, :location_type,
               :location_oblast, :alert_type, :alert_level, :started_at, :finished_at,
               :updated_at, :notes, :ts, :ts)
           ON CONFLICT(alert_id) DO UPDATE SET
               location_uid=excluded.location_uid, location_title=excluded.location_title,
               location_type=excluded.location_type, location_oblast=excluded.location_oblast,
               alert_type=excluded.alert_type, alert_level=excluded.alert_level,
               started_at=excluded.started_at, finished_at=excluded.finished_at,
               updated_at=excluded.updated_at, notes=excluded.notes,
               last_seen=excluded.last_seen""",
        [{**a, "ts": ts} for a in parsed["alerts"]],
    )
    conn.executemany(
        """INSERT INTO alert_threats (threat_id, location_uid, alert_id, threat_type, level,
               started_at, finished_at, source_message)
           VALUES (:threat_id, :location_uid, :alert_id, :threat_type, :level,
               :started_at, :finished_at, :source_message)
           ON CONFLICT(threat_id, location_uid) DO UPDATE SET
               level=excluded.level, finished_at=excluded.finished_at,
               source_message=excluded.source_message""",
        parsed["threats"],
    )
    conn.executemany(
        """INSERT INTO alert_level_history (alert_id, level, started_at, finished_at)
           VALUES (:alert_id, :level, :started_at, :finished_at)
           ON CONFLICT(alert_id, started_at) DO UPDATE SET
               level=excluded.level, finished_at=excluded.finished_at""",
        parsed["levels"],
    )
    conn.commit()
    new = sum(1 for a in parsed["alerts"] if a["alert_id"] not in known)
    return new, len(parsed["alerts"]) - new


def collect(conn: sqlite3.Connection) -> bool | None:
    """True — успіх, False — помилка, None — пропущено (немає токена)."""
    if not config.ALERTS_TOKEN:
        log.info("alerts.in.ua: ALERTS_TOKEN не задано, пропускаю")
        return None

    ok_all = True
    for i, uid in enumerate(config.ALERTS_UIDS):
        if i:
            time.sleep(HISTORY_LIMIT_PAUSE)
        ts = utc_now()
        url = f"{config.ALERTS_API}/v1/regions/{uid}/alerts/month_ago.json"
        try:
            resp = fetch(url, headers={"Authorization": f"Bearer {config.ALERTS_TOKEN}"})
            parsed = parse(resp.json())
        except (FetchError, ValueError) as exc:
            status = getattr(exc, "http_status", None)
            hint = {401: " (токен неправильний або відкликаний)",
                    403: " (IP заблоковано або недоступно з цієї країни)",
                    429: " (перевищено ліміт запитів)"}.get(status, "")
            log.error("alerts.in.ua uid=%s: %s%s", uid, exc, hint)
            db.log_fetch(conn, SOURCE, iso(ts), ok=False, http_status=status,
                         error=f"uid={uid}: {exc}{hint}")
            ok_all = False
            continue

        raw_path = rel(save_raw(f"{SOURCE}/{uid}", ts, resp.content, compress=True))
        new, updated = store(conn, parsed, iso(ts))
        db.log_fetch(conn, SOURCE, iso(ts), ok=True, http_status=resp.status_code,
                     raw_path=raw_path)
        log.info("alerts.in.ua uid=%s: %d тривог у відповіді, нових %d, загроз %d",
                 uid, len(parsed["alerts"]), new, len(parsed["threats"]))
    return ok_all


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with db.connect() as c:
        result = collect(c)
        raise SystemExit(0 if result is not False else 1)
