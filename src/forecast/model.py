"""Прогноз ризику екстрених відключень на завтра.

Поки даних про сам результат (дні з екстреними відключеннями) майже немає,
навчати модель нема на чому. Тому версія heuristic-v0 — прозора формула з
трьох сигналів, ваги якої задані вручну й описані тут. Щойно накопичиться
~56 днів із відомим результатом, її замінить навчена логістична регресія,
а цю формулу перевірятимемо так само чесно, як і модель.

Ціль (як у плані): чи буде наступної доби в Києві хоча б одне екстрене
відключення, тобто відключення понад графік. Ознаку беремо з YASNO: статус
групи, у назві якого є «Emergency».
"""
from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from src import config

KYIV = ZoneInfo(config.TIMEZONE)
LOGREG_VERSION = "logreg-v1"  # навчена логістична регресія (src/forecast/logreg.py)
H1_VERSION = "horizon-h1-v7"  # модель на 1 день із тижневого прогнозу: історія + мороз; v6 — + 2022–2023; v7 — + днів поспіль
MODEL_VERSION = "heuristic-v1"  # v1: + офіційні джерела (Укренерго, КМДА)
DAYS_NEEDED = 56  # з оцінки проєкту: стільки днів, щоб порівняти модель з інерцією
EMERGENCY_MARKERS = ("emergency",)
LEVELS = [(0.25, "low"), (0.60, "medium"), (1.01, "high")]


def parse_utc(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def day_bounds_utc(d: date) -> tuple[datetime, datetime]:
    """Межі київської доби в UTC (з урахуванням переходу на літній час)."""
    start = datetime.combine(d, time(0), KYIV).astimezone(timezone.utc)
    end = datetime.combine(d + timedelta(days=1), time(0), KYIV).astimezone(timezone.utc)
    return start, end


def is_emergency(statuses: str | None) -> bool:
    return any(m in (statuses or "").lower() for m in EMERGENCY_MARKERS)


def level_of(p: float) -> str:
    return next(name for limit, name in LEVELS if p < limit)


# ---------- результат дня ----------

def outcome_for_day(conn: sqlite3.Connection, d: date) -> dict | None:
    """Чи було того дня хоча б одне екстрене відключення. None — даних немає."""
    a, b = (x.strftime("%Y-%m-%dT%H:%M:%SZ") for x in day_bounds_utc(d))
    rows = conn.execute(
        "SELECT statuses_today FROM schedule_snapshots WHERE ts_fetched >= ? AND ts_fetched < ?",
        (a, b),
    ).fetchall()
    if not rows:
        return None
    return {"date": d.isoformat(), "emergency": any(is_emergency(r[0]) for r in rows),
            "snapshots": len(rows)}


def update_outcomes(conn: sqlite3.Connection, today: date) -> None:
    """Записує результат для кожного завершеного дня, за який є знімки YASNO."""
    first = conn.execute("SELECT MIN(ts_fetched) FROM schedule_snapshots").fetchone()[0]
    if not first:
        return
    d = parse_utc(first).astimezone(KYIV).date()
    while d < today:
        o = outcome_for_day(conn, d)
        if o:
            conn.execute(
                "INSERT INTO outcomes (date, regime, emergency_flag, source, note) VALUES (?, ?, ?, 'yasno', ?)"
                " ON CONFLICT(date) DO UPDATE SET regime=excluded.regime, emergency_flag=excluded.emergency_flag,"
                " source=excluded.source, note=excluded.note"
                # YASNO ще жодного разу не показав статусу екстрених, тож його 0 не скасовує допису ДТЕК
                " WHERE outcomes.source NOT IN ('manual', 'dtek_review', 'dtek_rule_v1')",
                (o["date"], "emergency" if o["emergency"] else "schedule", int(o["emergency"]),
                 f"знімків: {o['snapshots']}"),
            )
        d += timedelta(days=1)
    conn.commit()


# ---------- ознаки ----------

@dataclass
class Signals:
    alerts_day: str | None = None       # київська дата, за яку рахували тривоги
    alerts_count: int = 0
    alerts_minutes: int = 0
    alerts_red: int = 0
    alerts_avg_minutes: float = 0.0     # середнє за 30 днів до того
    t_min: float | None = None
    t_max: float | None = None
    weather_issued_at: str | None = None
    schedule_changes_24h: int = 0
    emergency_today: bool = False
    # Офіційні джерела (Укренерго, КМДА): план на завтра й новини Києва за 24 год
    plan_outages: bool | None = None       # Укренерго: чи будуть завтра погодинні відключення
    plan_queues_max: float | None = None   # … і до скількох черг
    kyiv_damage: bool = False              # після атаки частина Києва знеструмлена
    kyiv_emergency_announced: bool = False # оголошено екстрені / аварійні відключення в Києві
    extra: dict = field(default_factory=dict)


def _alerts_on(conn, d: date) -> tuple[int, int, int]:
    a, b = day_bounds_utc(d)
    rows = conn.execute(
        "SELECT started_at, finished_at, alert_level FROM sirens"
        " WHERE started_at < ? AND COALESCE(finished_at, started_at) > ?",
        (b.strftime("%Y-%m-%dT%H:%M:%SZ"), a.strftime("%Y-%m-%dT%H:%M:%SZ")),
    ).fetchall()
    minutes = 0
    for s, f, _ in rows:
        start = max(parse_utc(s), a)
        end = min(parse_utc(f) if f else parse_utc(s) + timedelta(minutes=30), b)
        minutes += max(0, int((end - start).total_seconds() // 60))
    return len(rows), minutes, sum(1 for r in rows if r[2] == "red")


def signals(conn: sqlite3.Connection, now: datetime) -> Signals:
    sig = Signals()
    today = now.astimezone(KYIV).date()

    # Тривоги за 24 години до моменту прогнозу: історія — відкритий датасет,
    # останні години (яких у датасеті ще немає) — офіційний канал КМДА.
    from src.processing import live_alerts  # тут, щоб уникнути циклічного імпорту
    if conn.execute("SELECT 1 FROM sirens LIMIT 1").fetchone():
        sig.alerts_day = "24h"
        sig.alerts_count, sig.alerts_minutes, sig.alerts_red = live_alerts.summary(conn, now)
        hist = [live_alerts.summary(conn, now - timedelta(days=i))[1] for i in range(1, 31)]
        sig.alerts_avg_minutes = sum(hist) / len(hist)
    sig.extra["alert_now"] = live_alerts.current(conn, now)

    # Погода на завтра: останній прогноз, випущений не пізніше now (без «підглядання»).
    tomorrow = (today + timedelta(days=1)).isoformat()
    w = conn.execute(
        "SELECT t_min, t_max, forecast_issued_at FROM weather_daily"
        # substr: архівні прогнози мають мітку «…T18:00:00Z-hist», а рядок із суфіксом
        # завжди «більший» за «…T18:00:00Z» — без обрізання мороз ніколи не потрапляв у бектест
        " WHERE date = ? AND substr(forecast_issued_at, 1, 20) <= ? ORDER BY forecast_issued_at DESC LIMIT 1",
        (tomorrow, now.strftime("%Y-%m-%dT%H:%M:%SZ")),
    ).fetchone()
    if w:
        sig.t_min, sig.t_max, sig.weather_issued_at = w[0], w[1], w[2]

    # Зміни графіка за 24 год. Перший знімок узагалі завжди «змінений» — не рахуємо.
    since = (now - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    first_id = conn.execute("SELECT MIN(id) FROM schedule_snapshots").fetchone()[0]
    sig.schedule_changes_24h = conn.execute(
        "SELECT COUNT(*) FROM schedule_snapshots WHERE changed = 1 AND ts_fetched >= ? AND ts_fetched <= ? AND id != ?",
        (since, now.strftime("%Y-%m-%dT%H:%M:%SZ"), first_id or -1),  # верхня межа: бектест не бачить майбутніх змін
    ).fetchone()[0]

    # Екстрені сьогодні: наш збір YASNO, а для минулих днів — таблиця outcomes
    # (зведення Міненерго й ручні мітки). Так бектест бачить те саме, що й наживо.
    o = outcome_for_day(conn, today)
    row = conn.execute("SELECT emergency_flag FROM outcomes WHERE date = ?",
                       (today.isoformat(),)).fetchone()
    from src.processing import outcomes_from_dtek  # тут, щоб уникнути циклічного імпорту
    sig.extra["dtek_emergency"] = outcomes_from_dtek.on_day(conn, today, now)
    sig.emergency_today = bool((o and o["emergency"]) or (row and row[0]) or sig.extra["dtek_emergency"])

    from src.processing import announcements  # тут, щоб уникнути циклічного імпорту
    off = announcements.official(conn, now, today + timedelta(days=1))
    if off["plan"]:
        sig.plan_outages = off["plan"]["outages"]
        sig.plan_queues_max = off["plan"]["queues_max"]
    sig.kyiv_damage = off["damage"] is not None
    sig.kyiv_emergency_announced = off["emergency"] is not None
    sig.extra["official"] = off
    return sig


# ---------- формула ----------

def score(sig: Signals) -> tuple[float, dict]:
    """Повертає імовірність і внесок кожного сигналу (у логітах), щоб пояснення
    показувало саме те, що вплинуло на число."""
    parts = {
        "alerts": 0.35 * min(sig.alerts_minutes / 60, 8) + (0.5 if sig.alerts_red else 0.0),
        "weather": 0.12 * max(0.0, -(sig.t_min if sig.t_min is not None else 0.0)),
        "schedule": 0.6 * max(0, sig.schedule_changes_24h - 1),
        "emergency": 2.0 if (sig.emergency_today or sig.kyiv_emergency_announced) else 0.0,
        # Більше черг у плані Укренерго = більший дефіцит у системі
        "official": 0.35 * max(0.0, (sig.plan_queues_max or 0.0) - 1),
        "damage": 0.9 if sig.kyiv_damage else 0.0,
    }
    z = -1.5 + sum(parts.values())
    return 1 / (1 + math.exp(-z)), parts


def _hm(minutes: int) -> str:
    h, m = divmod(int(minutes), 60)
    return f"{h} год {m:02d} хв" if h else f"{m} хв"


def temp(t: float) -> str:
    """−8° з типографським мінусом; 0° і +3° як пишуть у прогнозах."""
    t = round(t)
    return f"−{-t}°" if t < 0 else f"+{t}°" if t > 0 else "0°"


def _plural(n: int, one: str, few: str, many: str) -> str:
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return one
    if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
        return few
    return many


def _short(s: str, n: int = 160) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def _q(x: float) -> str:
    return (f"{x:.1f}".rstrip("0").rstrip(".")).replace(".", ",")


def reasons(sig: Signals, parts: dict) -> list[dict]:
    """Три причини простою мовою, від найвпливовішої. Лише з чисел, без ШІ."""
    out = []
    if sig.alerts_day:
        n = sig.alerts_count
        title = (f"{n} {_plural(n, 'тривога', 'тривоги', 'тривог')}, {_hm(sig.alerts_minutes)}"
                 if n else "Тривог не було")
        avg = sig.alerts_avg_minutes
        cmp = ("більше, ніж зазвичай" if sig.alerts_minutes > avg * 1.3 else
               "менше, ніж зазвичай" if sig.alerts_minutes < avg * 0.7 else "як зазвичай")
        red = f" Серед них червоних: {sig.alerts_red}." if sig.alerts_red else ""
        out.append({"kind": "alerts", "weight": parts["alerts"], "title": title,
                    "detail": f"За останні 24 години — {cmp} (у середньому {_hm(avg)} на добу).{red}"})
    if sig.t_min is not None:
        t = round(sig.t_min)
        detail = ("Мороз збільшує споживання." if t <= -5 else
                  "Холодно, але без сильного морозу." if t <= 0 else "Тепло: споживання нижче.")
        out.append({"kind": "weather", "weight": parts["weather"],
                    "title": f"Уночі до {temp(t)}",
                    "detail": f"Прогноз Open-Meteo на завтра. {detail}"})
    c = sig.schedule_changes_24h
    out.append({"kind": "schedule", "weight": parts["schedule"],
                "title": (f"Графік змінювали {c} {_plural(c, 'раз', 'рази', 'разів')}" if c
                          else "Графік не змінювали"),
                "detail": "За останні 24 години в YASNO. Часті зміни — ознака напруги в мережі."})
    off = sig.extra.get("official") or {}
    if sig.emergency_today or sig.kyiv_emergency_announced:
        src = off.get("emergency") or {}
        out.append({"kind": "emergency", "weight": parts["emergency"],
                    "title": "Сьогодні в Києві екстрені відключення",
                    "detail": (f"Повідомлення {src['source']}: «{_short(src['quote'])}»" if src
                               else "YASNO показує екстрений статус хоча б для однієї групи."),
                    "link": src.get("link")})
    if sig.plan_queues_max:
        q = _q(sig.plan_queues_max)
        out.append({"kind": "official", "weight": parts["official"],
                    "title": f"Укренерго: завтра до {q} черг",
                    "detail": "Офіційний план на завтра: графіки погодинних відключень у більшості областей. "
                              "Що більше черг, то більший дефіцит.",
                    "link": (off.get("plan") or {}).get("link")})
    if sig.kyiv_damage:
        src = off["damage"]
        out.append({"kind": "damage", "weight": parts["damage"],
                    "title": "Атака: частина Києва без світла",
                    "detail": f"Повідомлення {src['source']}: «{_short(src['quote'])}»", "link": src.get("link")})
    out.sort(key=lambda r: -r["weight"])
    return out[:3]


def model_reasons(sig: Signals, parts: dict, trained: dict) -> list[dict]:
    """Причини для навченої моделі: перша — те, на що вона зважає найбільше
    (чи були екстрені сьогодні), з частотою з історії; далі — решта сигналів."""
    t = trained.get("trained_on") or {}
    emerg = sig.emergency_today or sig.kyiv_emergency_announced
    hit, n = t.get("after_emergency" if emerg else "after_quiet", [0, 0])
    share = f"{round(100 * hit / n)}%" if n else "—"
    off = sig.extra.get("official") or {}
    src = off.get("emergency") or {}
    first = {
        "kind": "emergency" if emerg else "schedule",
        "weight": 99.0,
        "title": "Сьогодні в Києві екстрені відключення" if emerg else "Сьогодні екстрених не було",
        "detail": (f"Модель зважає на це найбільше. За історією, після такого дня екстрені наступного дня були "
                   f"в {share} випадків ({hit} з {n})."),
        "link": src.get("link") or sig.extra.get("dtek_emergency"),
    }
    rest = [r for r in reasons(sig, parts) if r["kind"] != "emergency"]
    if abs(parts.get("season", 0.0)) >= 0.05:
        up = parts["season"] > 0
        month = MONTHS_NOM[(sig.extra.get("target") or date.today()).month]
        rest.append({"kind": "season", "weight": parts["season"],
                     "title": f"{month}: у цю пору екстрені " + ("частіші" if up else "рідші"),
                     "detail": "За 2024–2026 роками восени й узимку екстрені відключення бувають частіше, "
                               "навесні й на початку літа — рідше. Пора року трохи зсуває прогноз, "
                               "але головне — що відбувається зараз."})
    in_model = trained.get("in_model")  # для моделі на 1 день: які типи сигналів у ній є
    for r in rest:
        if in_model is not None and r["kind"] in ("official", "damage", "alerts"):
            r["detail"] += " У прогноз не входить: A/B-тест не довів, що це його покращує."
            r["weight"] = -1.0
        elif abs(r["weight"]) < 0.05:
            r["detail"] += " На прогноз моделі майже не впливає."
    if in_model is not None:
        rest.sort(key=lambda r: -abs(r["weight"]) if r["weight"] != -1.0 else 1)
    return [first] + rest[:2]


MONTHS_NOM = [None, "Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень", "Липень",
              "Серпень", "Вересень", "Жовтень", "Листопад", "Грудень"]
MONTHS = [None, "січня", "лютого", "березня", "квітня", "травня", "червня", "липня",
          "серпня", "вересня", "жовтня", "листопада", "грудня"]

ADVICE = {
    "low": "Плануйте день за своїм графіком. Тримайте павербанк зарядженим про запас.",
    "medium": "Зарядіть телефон і павербанк сьогодні ввечері. Плануйте день за графіком, але із запасом часу.",
    "high": "Зарядіть усі пристрої сьогодні ввечері. Не розраховуйте на графік: важливе зробіть заздалегідь.",
}
HINT = {
    "low": "Графік, найімовірніше, втримається: сильних сигналів немає.",
    "medium": "Є кілька тривожних сигналів, але не всі разом.",
    "high": "Кілька сильних сигналів збіглися одночасно.",
}


# Внесок ознаки моделі → тип причини на сайті
MODEL_KINDS = ["emergency", "alerts", "weather", "official", "damage"]


def make_forecast(conn: sqlite3.Connection, now: datetime, trained: dict | None = None) -> dict:
    """Головний прогноз — навчена модель (logreg), якщо вона є; інакше формула.
    Формулу рахуємо завжди: її показуємо для порівняння."""
    from src.forecast import logreg  # тут, щоб уникнути циклічного імпорту

    sig = signals(conn, now)
    sig.extra["target"] = now.astimezone(KYIV).date() + timedelta(days=1)
    p_formula, parts = score(sig)
    m = (trained or {}).get("model")
    version, p, interval = MODEL_VERSION, p_formula, None
    h1 = ((trained or {}).get("horizon") or {}).get("1")
    if h1 is not None:
        # Головна модель: та сама, що прогнозує тиждень (горизонт 1 день)
        from src.forecast import horizon
        rows = conn.execute("SELECT date, emergency_flag FROM outcomes WHERE emergency_flag IS NOT NULL").fetchall()
        outs = {r[0]: int(r[1]) for r in rows}
        today = now.astimezone(KYIV).date()
        if sig.emergency_today:
            outs[today.isoformat()] = 1
        x_all = horizon.features_all(conn, sig, outs, today, now)
        idx = horizon.model_idx("1")
        x = [x_all[i] for i in idx]
        hm = h1["model"]
        p = hm.predict(x)
        boot = sorted(b.predict(x) for b in h1.get("boot", []))
        if len(boot) >= 20:
            interval = [round(boot[int(0.05 * (len(boot) - 1))], 3), round(boot[int(0.95 * (len(boot) - 1))], 3)]
        version = H1_VERSION
        contrib = [w * (xi - mu) / sd for w, xi, mu, sd in zip(hm.w, x, hm.mu, hm.sd)]
        parts = {k: 0.0 for k in ("alerts", "weather", "schedule", "emergency", "official", "damage", "season")}
        kinds = {0: "emergency", 1: "emergency", 2: "emergency", horizon.STREAK: "emergency", horizon.FROST: "weather",
                 **{i: "season" for i in horizon.SEASON}}
        for i, c in zip(idx, contrib):
            parts[kinds[i]] += c
        trained = dict(trained or {}, in_model={"emergency", "weather", "season"})
    elif m is not None:
        x = logreg.features(sig)
        p = m.predict(x)
        boot = sorted(b.predict(x) for b in (trained or {}).get("boot", []))
        if len(boot) >= 20:  # 90%-й інтервал: 5-й і 95-й перцентилі
            interval = [round(boot[int(0.05 * (len(boot) - 1))], 3), round(boot[int(0.95 * (len(boot) - 1))], 3)]
        version = LOGREG_VERSION
        # Внесок кожної ознаки у логітах: вага × (значення − середнє) / розкид.
        # Причини показуємо в порядку того, що найбільше ПІДНЯЛО ризик.
        contrib = [w * (xi - mu) / sd for w, xi, mu, sd in zip(m.w, x, m.mu, m.sd)]
        parts = {k: 0.0 for k in ("alerts", "weather", "schedule", "emergency", "official", "damage")}
        for k, c in zip(MODEL_KINDS, contrib):
            parts[k] = c
    lvl = level_of(p)
    target = now.astimezone(KYIV).date() + timedelta(days=1)
    return {
        "target_date": target.isoformat(),
        "probability": round(p, 3),
        "method": "model" if version in (LOGREG_VERSION, H1_VERSION) else "formula",
        "interval": interval,
        "level": lvl,
        "hint": HINT[lvl],
        "advice": ADVICE[lvl],
        "reasons": model_reasons(sig, parts, trained) if version in (LOGREG_VERSION, H1_VERSION) else reasons(sig, parts),
        "official": sig.extra.get("official"),
        "alert_now": sig.extra.get("alert_now"),
        "signals": {k: v for k, v in sig.__dict__.items() if k != "extra"},
        "model_version": version,
        "formula_probability": round(p_formula, 3),
        "trained_on": {k: v for k, v in ((trained or {}).get("trained_on") or {}).items() if k != "weights"} or None,
    }


def save_forecast(conn: sqlite3.Connection, fc: dict, now: datetime) -> None:
    conn.execute(
        "INSERT INTO forecasts (issued_at, target_date, risk_level, probability, explanation,"
        " model_version) VALUES (?, ?, ?, ?, ?, ?)",
        (now.strftime("%Y-%m-%dT%H:%M:%SZ"), fc["target_date"], fc["level"], fc["probability"],
         json.dumps(fc["reasons"], ensure_ascii=False), fc["model_version"]),
    )
    conn.commit()


# ---------- перевірка ----------

def track_record(conn: sqlite3.Connection, today: date, days: int = 30) -> dict:
    """Останній прогноз, зроблений ДО початку цільового дня, проти результату.
    Інерція: «завтра екстрені будуть, якщо вони були сьогодні»."""
    out_days = []
    caught = events = false_alarms = inertia_caught = 0
    for i in range(days, 0, -1):
        d = today - timedelta(days=i)
        start, _ = day_bounds_utc(d)
        f = conn.execute(
            "SELECT risk_level, probability FROM forecasts WHERE target_date = ? AND issued_at < ?"
            " ORDER BY issued_at DESC LIMIT 1",
            (d.isoformat(), start.strftime("%Y-%m-%dT%H:%M:%SZ")),
        ).fetchone()
        o = conn.execute("SELECT emergency_flag FROM outcomes WHERE date = ?",
                         (d.isoformat(),)).fetchone()
        prev = conn.execute("SELECT emergency_flag FROM outcomes WHERE date = ?",
                            ((d - timedelta(days=1)).isoformat(),)).fetchone()
        level = f[0] if f else None
        actual = None if o is None else bool(o[0])
        out_days.append({"date": d.isoformat(), "level": level, "actual": actual,
                         "probability": f[1] if f else None})
        if level is None or actual is None:
            continue
        warned = level in ("medium", "high")
        if actual:
            events += 1
            caught += warned
            inertia_caught += bool(prev and prev[0])
        elif level == "high":
            false_alarms += 1
    checked = sum(1 for x in out_days if x["level"] and x["actual"] is not None)
    collected = conn.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0]
    # Сьогодні й завтра: живий прогноз уже є, результату ще немає. У метрики не входять.
    upcoming = []
    for d in (today, today + timedelta(days=1)):
        start, _ = day_bounds_utc(d)
        f = conn.execute(
            "SELECT risk_level, probability FROM forecasts WHERE target_date = ? AND issued_at < ?"
            " ORDER BY issued_at DESC LIMIT 1",
            (d.isoformat(), start.strftime("%Y-%m-%dT%H:%M:%SZ")),
        ).fetchone()
        if d > today:   # завтра ще не почалося — беремо останній прогноз, який є зараз
            f = conn.execute("SELECT risk_level, probability FROM forecasts WHERE target_date = ?"
                             " ORDER BY issued_at DESC LIMIT 1", (d.isoformat(),)).fetchone()
        if f:
            upcoming.append({"date": d.isoformat(), "level": f[0], "probability": f[1],
                             "actual": None, "pending": "today" if d == today else "tomorrow"})
    return {"days": out_days, "upcoming": upcoming, "checked": checked, "events": events, "caught": caught,
            "false_alarms": false_alarms, "inertia_caught": inertia_caught,
            "collected_days": collected, "days_needed": DAYS_NEEDED}
