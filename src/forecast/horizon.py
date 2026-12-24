"""Прогноз на тиждень наперед: окрема модель на кожен горизонт h = 1…7 днів.

Підхід — «прямий» (direct multi-horizon): для кожного h навчаємо свою логістичну
регресію P(екстрені в день D0+h | що відомо ввечері D0). Не множимо прогноз «на
завтра» сам на себе: помилки так накопичуються, а дні в епізодах залежні.

Додатково — модель «хоча б один день з екстреними за 7 днів» (any7): саме це
питання людина ставить, плануючи тиждень, і його не можна отримати з окремих днів
множенням, бо дні залежні.

Ознаки — лише те, що відомо ввечері D0 (однакові для всіх h):
  екстрені сьогодні; скільки днів з екстреними за останній тиждень;
  скільки днів від останніх екстрених (log); для окремих днів ще мороз завтра.
Чому так мало: екстрених днів лише кілька десятків, і більші набори перенавчались.
Тривоги за тиждень були в моделі до 22.12.2026. У датасеті тоді бракувало записів
за 6.09–1.11.2026, і модель бачила там нулі. З повними даними тривоги на завтра
нічого не дають, а на 2–7 днів збільшують помилку, тож їх прибрано (docs/ab_test.md).
З 22.12.2026 у моделі ще й плавний сезон (косинус і синус дня року): на 2024–2026
роках він значуще покращив прогноз «хоча б один день за тиждень» (docs/ab_test.md).
З 24.12.2026 модель вчиться й на історії осені 2022 — 2023 (src/processing/history_2022.py):
+18 нових хвиль. На тих самих днях 2024–2026 вона попередила про 47 з 83 екстрених днів замість 41
і про 5 з 40 перших днів хвиль замість 3; даремних тривог 49 замість 33; похибка Brier 0,0659 проти 0,0662.
Погоду на дальні дні в модель не беремо: архіву прогнозів із заблаговременністю
2–7 днів немає, тож бектест був би нечесним. На сайті вона показана як контекст.

Перевірка (walk-forward): прогноз з вечора D0 на D0+h навчається лише на парах,
чий результат уже відомий того вечора (D0' + h ≤ D0 − 1). Порівнюємо з
- кліматологією: частка екстрених днів у тій самій навчальній історії;
- інерцією: «буде як сьогодні».
Brier skill score = 1 − Brier(модель) / Brier(кліматологія): > 0 — модель
корисніша за «середню погоду», ≈ 0 — нічого не додає.
"""
from __future__ import annotations

import math
import random
from datetime import date, datetime, time, timedelta, timezone

from src.forecast import logreg, model

H = 7
KEYS = [str(h) for h in range(1, H + 1)] + ["any7"]
FEATURES = ["екстрені сьогодні", "днів з екстреними за тиждень", "днів від останніх екстрених (log)"]
MIN_TRAIN, MIN_EVENTS, BOOT = 60, 6, 40


def _hist(outcomes: dict[str, int], d0: date) -> tuple[float, float]:
    week = sum(outcomes.get((d0 - timedelta(days=i)).isoformat(), 0) for i in range(7))
    since = 60
    for i in range(60):
        if outcomes.get((d0 - timedelta(days=i)).isoformat()):
            since = i
            break
    return float(week), math.log1p(since)


# Усі ознаки, які ми вміємо порахувати на вечір D0. Перші 3 — модель на сайті;
# решта — зовнішні фактори, які перевіряє A/B-тест (src/forecast/ab_test.py).
ALL_FEATURES = FEATURES + ["тривоги за тиждень, год/добу", "тривоги за 24 год, год", "червоні тривоги за 24 год", "мороз завтра, °",
                           "черги Укренерго на завтра", "атака на Київ за добу",
                           "новини: удар по енергетиці Києва/Київщини за 48 год",
                           "новини: удари по енергетиці України за добу (log)",
                           "сезон (косинус дня року)", "сезон (синус дня року)",
                           "екстрені днів поспіль (log)"]


def streak(today: bool, outcomes: dict[str, int], d0: date) -> int:
    """Скільки днів поспіль, до D0 включно, тривають екстрені. Сьогодні — з того самого сигналу,
    що й «екстрені сьогодні» (наживо мітки дня ще може не бути); минулі дні — з outcomes."""
    if not today:
        return 0
    k = 1
    while outcomes.get((d0 - timedelta(days=k)).isoformat()) == 1:
        k += 1
    return k


def season(d: date) -> list[float]:
    """Пора року як точка на колі: 31 грудня й 1 січня поруч, стрибка немає."""
    a = 2 * math.pi * d.timetuple().tm_yday / 365.25
    return [math.cos(a), math.sin(a)]


def features_all(conn, sig, outcomes: dict[str, int], d0: date, now: datetime) -> list[float]:
    from src.processing import live_alerts, news
    week, since = _hist(outcomes, d0)
    alerts_week = live_alerts.summary(conn, now, hours=168)[1] / 60 / 7
    today = bool(sig.emergency_today or sig.kyiv_emergency_announced)
    return [
        1.0 if today else 0.0,
        week, since,
        min(alerts_week, 8.0),
        min(sig.alerts_minutes / 60, 8.0),
        float(min(sig.alerts_red, 3)),
        max(0.0, -(sig.t_min if sig.t_min is not None else 0.0)),
        sig.plan_queues_max or 0.0,
        1.0 if sig.kyiv_damage else 0.0,
        *news.features(conn, now),
        *season(d0 + timedelta(days=1)),  # для всіх горизонтів — завтрашній день: так перевірено в бектесті
        math.log1p(streak(today, outcomes, d0)),
    ]


# Модель на сайті (рішення за A/B-тестом, docs/ab_test.md): денні горизонти — історія
# + мороз завтра (значуще краще на 2–7 днів); «тиждень загалом» — лише історія
# (мороз там нічого не дав). Сезон — в усіх горизонтах.
# З 24.12.2026 денні горизонти бачать і «днів поспіль» (log): на 2022–2026 прогноз на завтра значуще
# точніший (Brier 0,0587 проти 0,0596), у хвилях від 5 днів — 81% проти факту 81% (було 72%).
FROST = 6
SEASON = [ALL_FEATURES.index("сезон (косинус дня року)"), ALL_FEATURES.index("сезон (синус дня року)")]
STREAK = ALL_FEATURES.index("екстрені днів поспіль (log)")


def model_idx(key: str) -> list[int]:
    base = list(range(len(FEATURES)))
    return base + SEASON if key == "any7" else base + [FROST] + SEASON + [STREAK]


def features(conn, sig, outcomes: dict[str, int], d0: date, now: datetime) -> list[float]:
    return features_all(conn, sig, outcomes, d0, now)[:len(FEATURES)]


def evening(d0: date) -> datetime:
    return datetime.combine(d0, time(20), model.KYIV).astimezone(timezone.utc)


def label(outcomes: dict[str, int], d0: date, key: str) -> int | None:
    """Відповідь для пари (D0, горизонт); None — результат ще невідомий."""
    if key == "any7":
        # Дні без дописів Укренерго — невідомі. Тиждень з відомим екстреним днем = 1;
        # без жодного — 0, якщо відомо хоча б 5 із 7 днів (Укренерго майже завжди
        # пише в дні екстрених, тож мовчання ймовірніше означає «їх не було»).
        vals = [outcomes.get((d0 + timedelta(days=i)).isoformat()) for i in range(1, 8)]
        if any(vals):
            return 1
        return 0 if sum(v is not None for v in vals) >= 5 else None
    v = outcomes.get((d0 + timedelta(days=int(key))).isoformat())
    return None if v is None else int(v)


def _span(key: str) -> int:
    return 7 if key == "any7" else int(key)


def _brier(ps, ys):
    return sum((p - y) ** 2 for p, y in zip(ps, ys)) / len(ys) if ys else None


def _boot(X, y, n=BOOT, block=7, seed=2026):
    rnd = random.Random(seed)
    blocks = [list(range(i, min(i + block, len(X)))) for i in range(0, len(X), block)]
    out = []
    for _ in range(n):
        idx = [j for _ in blocks for j in rnd.choice(blocks)]
        yy = [y[j] for j in idx]
        if 0 < sum(yy) < len(yy):
            out.append(logreg.Model().fit([X[j] for j in idx], yy))
    return out


def run(conn, outcomes: dict[str, int], feats_in: dict[str, list[float]], keep: dict | None = None,
        preds: dict | None = None, select=None, refit: int = 1) -> dict:
    """feats: D0 (iso) → ознаки на вечір D0. Повертає перевірку по горизонтах;
    у keep кладе моделі, навчені на всій історії (для живого прогнозу).
    refit — раз на скільки днів перевчати модель у перевірці (між цим — попередня,
    навчена лише на ще старіших днях: так само чесно, але швидше)."""
    d0s = sorted(feats_in)
    res = {"features": FEATURES, "horizons": {}}
    for key in KEYS:
        feats = feats_in if select is None else {d: [v[i] for i in select(key)] for d, v in feats_in.items()}
        span = _span(key)
        pairs = [(d, label(outcomes, date.fromisoformat(d), key)) for d in d0s]
        pairs = [(d, y) for d, y in pairs if y is not None]
        ps, cs, ins, ys, tested = [], [], [], [], []
        m, m_at = None, None
        for d, y in pairs:
            cut = (date.fromisoformat(d) - timedelta(days=span + 1)).isoformat()  # ціль ≤ D0−1
            train = [(dd, yy) for dd, yy in pairs if dd <= cut]
            ev = sum(yy for _, yy in train)
            if len(train) < MIN_TRAIN or ev < MIN_EVENTS or ev == len(train):
                continue
            if m is None or (date.fromisoformat(d) - m_at).days >= refit:
                m, m_at = logreg.Model().fit([feats[dd] for dd, _ in train], [yy for _, yy in train]), date.fromisoformat(d)
            ps.append(m.predict(feats[d]))
            tested.append(d)
            cs.append(ev / len(train))
            ins.append(feats[d][0] if key != "any7" else float(feats[d][1] > 0))
            ys.append(y)
        if preds is not None:
            preds[key] = {"d0": tested, "p": ps, "clim": cs, "y": ys}
        b_m, b_c, b_i = _brier(ps, ys), _brier(cs, ys), _brier(ins, ys)
        ev = sum(ys)
        caught = sum(1 for p, y in zip(ps, ys) if y and p >= 0.25)
        warned = sum(1 for p in ps if p >= 0.25)
        res["horizons"][key] = {
            "n": len(ys), "events": ev,
            "brier": round(b_m, 4) if b_m is not None else None,
            "brier_clim": round(b_c, 4) if b_c is not None else None,
            "brier_inertia": round(b_i, 4) if b_i is not None else None,
            "skill": round(1 - b_m / b_c, 3) if b_m is not None and b_c else None,
            "caught": caught, "false_alarms": warned - caught,
        }
        if keep is not None and len(pairs) >= MIN_TRAIN and 0 < sum(y for _, y in pairs) < len(pairs):
            X, y = [feats[d] for d, _ in pairs], [yy for _, yy in pairs]
            keep[key] = {"model": logreg.Model().fit(X, y), "boot": _boot(X, y),
                         "base": sum(y) / len(y), "n": len(y)}
    return res


def outlook(conn, now: datetime, keep: dict, check: dict | None = None) -> dict | None:
    """Живий прогноз на 7 днів з вечора сьогодні (за Києвом)."""
    if not keep:
        return None
    today = now.astimezone(model.KYIV).date()
    rows = conn.execute("SELECT date, emergency_flag FROM outcomes WHERE emergency_flag IS NOT NULL").fetchall()
    outcomes = {r[0]: int(r[1]) for r in rows}
    sig = model.signals(conn, now)
    if sig.emergency_today:
        outcomes[today.isoformat()] = 1
    x_all = features_all(conn, sig, outcomes, today, now)
    x = x_all[:len(FEATURES)]
    hz = (check or {}).get("horizons", {})

    def one(key):
        k = keep.get(key)
        if not k:
            return None
        xk = [x_all[i] for i in model_idx(key)]
        p = k["model"].predict(xk)
        bs = sorted(b.predict(xk) for b in k["boot"])
        iv = [round(bs[int(0.05 * (len(bs) - 1))], 3), round(bs[int(0.95 * (len(bs) - 1))], 3)] if len(bs) >= 20 else None
        h = hz.get(key) or {}
        return {"p": round(p, 3), "interval": iv, "level": model.level_of(p), "base": round(k["base"], 3),
                "skill": h.get("skill")}

    days = []
    for h in range(1, H + 1):
        d = today + timedelta(days=h)
        r = one(str(h))
        if r is None:
            continue
        w = conn.execute("SELECT t_min, t_max FROM weather_daily WHERE date = ? AND forecast_issued_at <= ?"
                         " AND forecast_issued_at NOT LIKE '%hist%' ORDER BY forecast_issued_at DESC LIMIT 1",
                         (d.isoformat(), now.strftime("%Y-%m-%dT%H:%M:%SZ"))).fetchone()
        r.update({"date": d.isoformat(), "h": h, "t_min": w[0] if w else None, "t_max": w[1] if w else None})
        days.append(r)
    return {"from": today.isoformat(), "days": days, "week": one("any7"),
            "state": {"emergency_today": bool(x[0]), "emergency_days_week": int(x[1]),
                      "days_since": round(math.expm1(x[2])) if x[2] < math.log1p(60) else None}}
