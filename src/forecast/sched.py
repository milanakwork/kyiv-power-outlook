"""Прогноз «чи будуть у Києві графіки відключень» на 1–7 днів і на тиждень загалом.

Відповідь для дня — тип дня з таблиці day_types (src/processing/day_types.py):
1 — «графіки» або «екстрені» (світло вимикають понад звичайне), 0 — «без відключень»
або «тихо», «невідомо» — не враховуємо. Історія 2024–2026 — docs/day_types.csv.

Ознаки на вечір D0 (той самий підхід, що й у тижневому прогнозі екстрених, src/forecast/horizon.py):
  графіки сьогодні; скільки днів з графіками за тиждень; днів від останніх (log);
  мороз завтра (лише для окремих днів); пора року (косинус і синус);
  план Укренерго / ДТЕК на завтра, оголошений до вечора, і його вікно (частка доби).
Перевірка 22.12.2026 (walk-forward, 852 дні з 2024-05-23): похибка на завтра 0,040 проти
0,076 у правила «завтра як сьогодні» і 0,255 у звичайної частоти; план на завтра значуще
покращує прогноз на завтра. Для прогнозу екстрених ці ознаки не допомогли — туди їх не беремо.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta

from src.forecast import horizon, model

FEATURES = ["графіки сьогодні", "днів з графіками за тиждень", "днів від останніх графіків (log)",
            "мороз завтра, °", "сезон (косинус дня року)", "сезон (синус дня року)",
            "план на завтра оголошено", "вікно плану на завтра, частка доби"]
FROST = 3


def select(key: str) -> list[int]:
    idx = list(range(len(FEATURES)))
    return [i for i in idx if i != FROST] if key == "any7" else idx


def labels(conn) -> dict[str, int]:
    out = {}
    for d, t in conn.execute("SELECT date, type FROM day_types"):
        if t in ("графіки", "екстрені"):
            out[d] = 1
        elif t in ("без відключень", "тихо"):
            out[d] = 0
    return out


def _hist(y: dict[str, int], d0: date) -> tuple[float, float, float]:
    today = float(y.get(d0.isoformat(), 0))
    week = sum(y.get((d0 - timedelta(days=i)).isoformat(), 0) for i in range(7))
    since = 60
    for i in range(60):
        if y.get((d0 - timedelta(days=i)).isoformat()):
            since = i
            break
    return today, float(week), math.log1p(since)


def features(y: dict[str, int], d0: date, hall: list[float], plan_known: bool, plan_hours: float) -> list[float]:
    """hall — ознаки тижневого прогнозу на той самий вечір (мороз і сезон беремо звідти)."""
    return [*_hist(y, d0), hall[horizon.FROST], *[hall[i] for i in horizon.SEASON],
            1.0 if plan_known else 0.0, (plan_hours or 0.0) / 24]


def run(conn, hall: dict[str, list[float]], keep: dict | None = None) -> dict | None:
    """hall: D0 (iso) → ознаки horizon.features_all на вечір D0 (з бектесту)."""
    y = labels(conn)
    if not y:
        return None
    plans = {d: (bool(e), h or 0.0) for d, e, h in conn.execute("SELECT date, plan_eve, plan_hours FROM day_types")}
    feats = {}
    for d, h in hall.items():
        if d not in y:
            continue
        nxt = (date.fromisoformat(d) + timedelta(days=1)).isoformat()
        feats[d] = features(y, date.fromisoformat(d), h, *plans.get(nxt, (False, 0.0)))
    if len(feats) < horizon.MIN_TRAIN:
        return None
    res = horizon.run(conn, y, feats, keep=keep, select=select, refit=7)
    res["features"] = FEATURES
    return res


def level(p: float) -> str:
    return "sure" if p >= 0.8 else "likely" if p >= 0.5 else "maybe" if p >= 0.2 else "unlikely"


def outlook(conn, now: datetime, keep: dict | None, check: dict | None = None) -> dict | None:
    """Живий прогноз графіків з цього моменту: тип сьогоднішнього дня, план на завтра, 7 днів."""
    if not keep:
        return None
    from src.processing import day_types
    today = now.astimezone(model.KYIV).date()
    y = labels(conn)
    t = day_types.day(conn, today)
    if t["type"] in ("графіки", "екстрені"):
        y[today.isoformat()] = 1
    elif t["type"] in ("без відключень", "тихо"):
        y[today.isoformat()] = 0
    plan = day_types.plan_for(conn, today + timedelta(days=1), now)
    sig = model.signals(conn, now)
    rows = conn.execute("SELECT date, emergency_flag FROM outcomes WHERE emergency_flag IS NOT NULL").fetchall()
    hall = horizon.features_all(conn, sig, {r[0]: int(r[1]) for r in rows}, today, now)
    x = features(y, today, hall, plan["known"], plan["hours"])
    hz = (check or {}).get("horizons", {})

    def one(key):
        k = keep.get(key)
        if not k:
            return None
        xk = [x[i] for i in select(key)]
        p = k["model"].predict(xk)
        bs = sorted(b.predict(xk) for b in k["boot"])
        iv = [round(bs[int(0.05 * (len(bs) - 1))], 3), round(bs[int(0.95 * (len(bs) - 1))], 3)] if len(bs) >= 20 else None
        h = hz.get(key) or {}
        return {"p": round(p, 3), "interval": iv, "level": level(p), "base": round(k["base"], 3),
                "brier": h.get("brier"), "brier_inertia": h.get("brier_inertia"), "skill": h.get("skill")}

    days = []
    for h in range(1, horizon.H + 1):
        r = one(str(h))
        if r:
            r.update({"date": (today + timedelta(days=h)).isoformat(), "h": h})
            days.append(r)
    return {"from": today.isoformat(), "today": t["type"], "days": days, "week": one("any7"),
            "plan": {"known": plan["known"], "hours": plan["hours"] or None, "link": plan["link"],
                     "posted_at": plan["posted_at"]},
            "state": {"days_week": int(x[1]), "days_since": round(math.expm1(x[2])) if x[2] < math.log1p(60) else None}}
