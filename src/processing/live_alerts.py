"""Тривоги в Києві: історія з відкритого датасету + реальний час з каналу КМДА.

Датасет тривог оновлюється раз на добу, тож останні години в ньому відсутні.
Офіційний канал КМДА пише про кожну тривогу в момент оголошення («УВАГА! У Києві
оголошена ракетна загроза / дронова небезпека / повітряна тривога») і відбою
(«Відбій повітряної тривоги»). Перевірено: часи збігаються з датасетом до хвилини.

Правило: до кінця останньої доби, яку покриває датасет, — датасет; після — КМДА.
Так одна й та сама ознака («тривоги за 24 години до моменту прогнозу») однакова
в бектесті й наживо.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

KYIV = ZoneInfo("Europe/Kyiv")
START_RE = re.compile(r"У\s+Києві\s+оголошен\w*|Повітряна\s+тривога\s+в\s+(?:м\.\s*)?Києві", re.I)
END_RE = re.compile(r"Відбій\s+(?:повітряної\s+)?тривоги", re.I)
RED_RE = re.compile(r"ракетн|балістичн|🔴")


def _utc(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def from_posts(posts: list[tuple[str, str]]) -> list[dict]:
    """[(posted_at, text)] у порядку часу → інтервали тривог. Нове оголошення під час
    тривоги («нова загроза») — та сама тривога; відкрита тривога має end=None."""
    out: list[dict] = []
    for posted, text in posts:
        t = _utc(posted)
        if END_RE.search(text):
            if out and out[-1]["end"] is None:
                out[-1]["end"] = t
        elif START_RE.search(text):
            red = bool(RED_RE.search(text))
            if out and out[-1]["end"] is None:
                out[-1]["red"] = out[-1]["red"] or red
            else:
                out.append({"start": t, "end": None, "red": red})
    return out


def coverage_end(conn: sqlite3.Connection) -> datetime | None:
    """Кінець останньої київської доби, яку покриває датасет."""
    last = conn.execute("SELECT MAX(started_at) FROM sirens").fetchone()[0]
    if not last:
        return None
    d = _utc(last).astimezone(KYIV).date() + timedelta(days=1)
    return datetime(d.year, d.month, d.day, tzinfo=KYIV).astimezone(timezone.utc)


def intervals(conn: sqlite3.Connection, a: datetime, b: datetime, now: datetime) -> list[dict]:
    """Тривоги, що перетинають [a, b], обрізані до вікна; нічого з-після `now`."""
    b = min(b, now)
    cov = coverage_end(conn)
    out = []
    if cov is not None and a < cov:
        for s, f, lvl in conn.execute(
            "SELECT started_at, finished_at, alert_level FROM sirens"
            " WHERE started_at < ? AND COALESCE(finished_at, started_at) > ?",
            (_iso(min(b, cov)), _iso(a)),
        ):
            st = _utc(s)
            en = _utc(f) if f else st + timedelta(minutes=30)
            out.append({"start": max(st, a), "end": min(en, b, cov), "red": lvl == "red", "src": "dataset"})
    live_from = max(a, cov) if cov is not None else a
    if live_from < b:
        posts = conn.execute(
            "SELECT posted_at, text FROM tg_posts WHERE channel = 'KyivCityOfficial'"
            " AND posted_at >= ? AND posted_at <= ? ORDER BY posted_at",
            (_iso(live_from - timedelta(hours=12)), _iso(b)),  # 12 год запасу: тривога могла початися раніше
        ).fetchall()
        for iv in from_posts(posts):
            st, en = iv["start"], iv["end"] or now
            if en > live_from and st < b:
                out.append({"start": max(st, live_from), "end": min(en, b), "red": iv["red"], "src": "kmda",
                            "open": iv["end"] is None})
    return [x for x in out if x["end"] > x["start"]]


def summary(conn: sqlite3.Connection, now: datetime, hours: int = 24) -> tuple[int, int, int]:
    """(кількість, хвилин, червоних) за `hours` годин до `now`."""
    ivs = intervals(conn, now - timedelta(hours=hours), now, now)
    minutes = sum(int((x["end"] - x["start"]).total_seconds() // 60) for x in ivs)
    return len(ivs), minutes, sum(1 for x in ivs if x["red"])


def current(conn: sqlite3.Connection, now: datetime) -> dict | None:
    """Тривога, що триває просто зараз (за КМДА), або None."""
    posts = conn.execute(
        "SELECT posted_at, text FROM tg_posts WHERE channel = 'KyivCityOfficial'"
        " AND posted_at >= ? AND posted_at <= ? ORDER BY posted_at",
        (_iso(now - timedelta(hours=12)), _iso(now)),
    ).fetchall()
    ivs = from_posts(posts)
    if ivs and ivs[-1]["end"] is None:
        return {"since": _iso(ivs[-1]["start"]), "red": ivs[-1]["red"]}
    return None
