"""Два різні питання замість одного відсотка.

A/B-тест 24.12.2026 (docs/ab_test.md) показав: модель добре оцінює, чи ТРИВАТИМУТЬ екстрені
відключення, коли вони вже йдуть, і майже не бачить ПОЧАТКУ нової хвилі (3 з 40 на історії).
Тож на сайті кажемо, яке з двох питань зараз актуальне, і для кожного — його власну точність:

  «тривають» — сьогодні в Києві були екстрені: чи будуть вони й завтра;
  «тихо»     — сьогодні екстрених не було: чи почнеться завтра нова хвиля. Тут, крім відсотка,
               порівнюємо зі звичайним тихим днем: відносний ризик чесніший за голий відсоток,
               бо нові хвилі рідкісні (~5% днів) і навіть сильний сигнал рідко сягає 25%.

Усе рахуємо з тих самих walk-forward прогнозів моделі на сайті (backtest.run → days[].model).
"""
from __future__ import annotations

WARN = 0.25   # поріг попередження: рівень «середній»


def _block(rows: list[dict]) -> dict:
    n = len(rows)
    ev = sum(1 for x in rows if x["actual"])
    warned = [x for x in rows if x["model"] >= WARN]
    caught = sum(1 for x in warned if x["actual"])
    return {"n": n, "events": ev, "base": round(ev / n, 3) if n else None,
            "caught": caught, "false_alarms": len(warned) - caught}


def summary(days: list[dict]) -> dict | None:
    """{"cont": …, "new": …} з днів бектесту: inertia — чи були екстрені напередодні."""
    scored = [x for x in days if x.get("model") is not None and x.get("inertia") is not None]
    if not scored:
        return None
    first = min(x["date"] for x in scored)
    last = max(x["date"] for x in scored)
    return {"period": [first, last],
            "cont": _block([x for x in scored if x["inertia"] >= 0.5]),
            "new": _block([x for x in scored if x["inertia"] < 0.5])}


def mode(signals: dict) -> str:
    """Яке питання зараз актуальне — так само, як ознака «екстрені сьогодні» в моделі."""
    s = signals or {}
    return "cont" if (s.get("emergency_today") or s.get("kyiv_emergency_announced")) else "new"


def build(days: list[dict], fc: dict) -> dict | None:
    s = summary(days)
    if not s:
        return None
    s["now"] = mode(fc.get("signals") or {})
    base = s["new"]["base"]
    # Відносний ризик лише для «тихо»: у скільки разів шанс нової хвилі вищий за звичайний тихий день
    s["ratio"] = round(fc["probability"] / base, 1) if s["now"] == "new" and base else None
    return s
