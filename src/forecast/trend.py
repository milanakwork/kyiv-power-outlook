"""Факти для сповіщень «чого чекати»: стане краще чи гірше.

Три незалежні порівняння, від точного до орієнтовного:

- schedule — скільки хвилин без світла в кожній групі за графіком YASNO проти попереднього дня.
  Це опублікований графік, а не прогноз.
- plan — план Укренерго на завтра проти сьогоднішнього (у чергах, для більшості областей).
  Виходить раніше за графік YASNO; щойно є графік, план уже не потрібен.
- risk — рівень ризику екстрених завтра, якщо він інший, ніж був на сьогодні.

Графіка далі ніж на завтра ніхто не публікує, тому «на тиждень» говоримо лише про ризик екстрених
(він уже є в data.json → week). Текст складає сторінка: тільки вона знає обрану групу.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from datetime import date, datetime, timedelta, timezone

from src import config
from src.forecast import model

log = logging.getLogger("trend")
APPLIES = "ScheduleApplies"   # інші статуси («чекаємо на графік», екстрені) годинами не порівнюємо


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def off_minutes(payload: dict) -> dict[str, dict[str, int]]:
    """Сирий знімок YASNO → {дата: {група: хвилин без світла}}."""
    out: dict[str, dict[str, int]] = {}
    for name, g in payload.items():
        if not isinstance(g, dict):
            continue
        for key in ("today", "tomorrow"):
            day = g.get(key) or {}
            if day.get("status") != APPLIES or not day.get("date"):
                continue
            out.setdefault(day["date"][:10], {})[name] = sum(
                s["end"] - s["start"] for s in day.get("slots") or [] if s.get("type") == "Definite")
    return out


def _payload(raw_path: str) -> dict:
    try:
        return json.loads((config.DATA_DIR / raw_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.warning("немає сирого файла %s", raw_path)
        return {}


def schedule_change(conn: sqlite3.Connection, now: datetime) -> dict | None:
    """Графік на завтра проти сьогодні; доки завтрашнього немає — на сьогодні проти вчора."""
    today = now.astimezone(model.KYIV).date()
    start, _ = model.day_bounds_utc(today)
    q = "SELECT raw_path FROM schedule_snapshots WHERE ts_fetched < ? ORDER BY ts_fetched DESC LIMIT 1"
    last = conn.execute(q, (_iso(now + timedelta(seconds=1)),)).fetchone()
    if not last:
        return None
    payload = _payload(last[0])
    days = off_minutes(payload)
    before = conn.execute(q, (_iso(start),)).fetchone()
    for d, groups in (off_minutes(_payload(before[0])) if before else {}).items():
        days.setdefault(d, groups)      # новіший знімок важливіший: графік протягом дня міняють
    for target in (today + timedelta(days=1), today):
        cur, prev = days.get(target.isoformat()), days.get((target - timedelta(days=1)).isoformat())
        if not cur:
            continue
        groups = {k: [prev[k], cur[k]] for k in cur if k in prev} if prev else {}
        if not groups:
            return None
        updated = max((g.get("updatedOn") or "" for g in payload.values() if isinstance(g, dict)), default="")
        at = model.parse_utc(updated) if updated else now
        # Графік на сьогодні вийшов ще вчора, але новиною дня він стає опівночі
        return {"date": target.isoformat(), "at": _iso(min(max(at, start), now)), "groups": groups}
    return None


def plan_change(official: dict | None, today: date) -> dict | None:
    """План Укренерго на завтра проти сьогоднішнього, якщо в обох названо обсяг."""
    p, t = (official or {}).get("plan"), (official or {}).get("plan_today")
    if not p or not t or p["queues_max"] is None or t["queues_max"] is None:
        return None
    if p["date"] != (today + timedelta(days=1)).isoformat():
        return None
    return {"date": p["date"], "at": p["posted_at"], "now": [p["queues_min"], p["queues_max"]],
            "before": [t["queues_min"], t["queues_max"]]}


def risk_change(conn: sqlite3.Connection, fc: dict, now: datetime) -> dict | None:
    """Рівень на завтра проти останнього прогнозу на сьогодні, зробленого до початку дня."""
    today = now.astimezone(model.KYIV).date()
    start, _ = model.day_bounds_utc(today)
    prev = conn.execute("SELECT risk_level, probability FROM forecasts WHERE target_date = ? AND issued_at < ?"
                        " ORDER BY issued_at DESC LIMIT 1", (today.isoformat(), _iso(start))).fetchone()
    if not prev or prev[0] == fc["level"]:
        return None
    # Відколи на завтра тримається саме цей рівень (сайт перераховує прогноз кожні 10 хв)
    other = conn.execute("SELECT MAX(issued_at) FROM forecasts WHERE target_date = ? AND risk_level != ?",
                         (fc["target_date"], fc["level"])).fetchone()[0]
    since = conn.execute("SELECT MIN(issued_at) FROM forecasts WHERE target_date = ? AND issued_at > ?",
                         (fc["target_date"], other or "")).fetchone()[0]
    return {"date": fc["target_date"], "at": since or _iso(now), "level": fc["level"], "p": fc["probability"],
            "before": prev[0], "p_before": prev[1]}


def build(conn: sqlite3.Connection, now: datetime, fc: dict) -> dict:
    today = now.astimezone(model.KYIV).date()
    sched = schedule_change(conn, now)
    plan = plan_change(fc.get("official"), today)
    if sched and plan and sched["date"] == plan["date"]:
        plan = None
    return {"schedule": sched, "plan": plan, "risk": risk_change(conn, fc, now)}
