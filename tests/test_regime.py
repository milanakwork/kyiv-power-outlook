"""Два питання на сайті: «чи триватимуть» і «чи почнеться нова хвиля» — з точністю кожного."""
from src.forecast import regime


def day(d, prev, actual, p):
    return {"date": d, "inertia": float(prev), "actual": actual, "model": p}


DAYS = [
    day("2025-01-01", 1, 1, 0.6), day("2025-01-02", 1, 1, 0.3), day("2025-01-03", 1, 0, 0.4),   # тривали / ні
    day("2025-01-04", 0, 1, 0.1), day("2025-01-05", 0, 0, 0.05), day("2025-01-06", 0, 0, 0.3),  # нова хвиля / тихо
    day("2025-01-07", 0, 0, 0.02), day("2025-01-08", 0, 1, 0.3), {"date": "2025-01-09", "inertia": 0.0, "actual": 1, "model": None},
]


def test_summary_splits_by_yesterday_and_counts_warnings():
    s = regime.summary(DAYS)
    assert s["cont"] == {"n": 3, "events": 2, "base": 0.667, "caught": 2, "false_alarms": 1}
    # 5 тихих вечорів із прогнозом: 2 нові хвилі, одну попередили; даремна тривога одна
    assert s["new"] == {"n": 5, "events": 2, "base": 0.4, "caught": 1, "false_alarms": 1}
    assert s["period"] == ["2025-01-01", "2025-01-08"]          # день без прогнозу моделі не враховуємо


def test_mode_and_ratio_follow_today():
    cont = regime.build(DAYS, {"probability": 0.5, "signals": {"emergency_today": True}})
    assert cont["now"] == "cont" and cont["ratio"] is None
    new = regime.build(DAYS, {"probability": 0.8, "signals": {"emergency_today": False}})
    assert new["now"] == "new" and new["ratio"] == 2.0           # 80% проти звичайних 40%
    assert regime.build(DAYS, {"probability": 0.1, "signals": {"kyiv_emergency_announced": True}})["now"] == "cont"
    assert regime.build([], {"probability": 0.1}) is None
