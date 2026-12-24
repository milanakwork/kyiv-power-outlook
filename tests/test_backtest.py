"""Тести бектесту: метрики, walk-forward без підглядання, пропуск днів без «напередодні»."""
from __future__ import annotations

from src import db
from src.forecast import backtest, horizon


def test_metrics_counts():
    days = [
        {"actual": 1, "start": True, "p": 0.1},   # пропустили початок
        {"actual": 1, "start": False, "p": 0.9},  # упіймали
        {"actual": 0, "start": False, "p": 0.7},  # хибна тривога
        {"actual": 0, "start": False, "p": 0.0},
    ]
    m = backtest.metrics(days, "p")
    assert (m["events"], m["caught"], m["false_alarms"]) == (2, 1, 1)
    assert m["recall"] == 0.5 and m["precision"] == 0.5
    assert m["starts"] == 1 and m["starts_caught"] == 0
    assert m["brier"] == round((0.81 + 0.01 + 0.49 + 0) / 4, 3)


def test_run_walk_forward(tmp_path, monkeypatch):
    monkeypatch.setattr(backtest, "backfill_weather", lambda *a, **k: 0)  # без мережі
    conn = db.connect(tmp_path / "t.db")
    for d, flag in [("2026-01-07", 0), ("2026-01-08", 0), ("2026-01-09", 1), ("2026-01-10", 1),
                    ("2026-01-11", 0), ("2026-01-13", 1)]:  # 12-го немає → 13-те пропускаємо
        conn.execute("INSERT INTO outcomes (date, emergency_flag, source) VALUES (?, ?, 'manual')", (d, flag))
    r = backtest.run(conn)
    got = {d["date"]: d for d in r["days"]}
    assert set(got) == {"2026-01-08", "2026-01-09", "2026-01-10", "2026-01-11"}
    assert got["2026-01-09"]["start"] is True and got["2026-01-09"]["inertia"] == 0.0
    assert got["2026-01-10"]["inertia"] == 1.0
    # прогноз на 10-те робиться ввечері 9-го: формула знає, що 9-го були екстрені
    assert got["2026-01-10"]["formula"] > got["2026-01-09"]["formula"]
    assert r["inertia"]["recall"] == 0.5 and r["inertia"]["starts_caught"] == 0


def test_logreg_learns_a_clear_signal():
    from src.forecast import logreg
    X = [[1.0, 0.0]] * 20 + [[0.0, 0.0]] * 80
    y = [1] * 18 + [0] * 2 + [1] * 2 + [0] * 78
    m = logreg.Model().fit(X, y)
    assert m.predict([1.0, 0.0]) > 0.6 > 0.2 > m.predict([0.0, 0.0])


def test_provisional_labels_do_not_override_verified(tmp_path):
    from src.collectors import telegram
    from src.processing import outcomes_from_telegram as t
    conn = db.connect(tmp_path / "t.db")
    conn.execute("INSERT INTO outcomes (date, emergency_flag, source) VALUES ('2026-11-04', 0, 'manual')")
    telegram.store(conn, [
        {"channel": "Ukrenergo", "post_id": 1, "posted_at": "2026-11-03T14:45:00Z",
         "text": "У Києві вимушено застосовуються аварійні відключення."},
        {"channel": "Ukrenergo", "post_id": 2, "posted_at": "2026-11-04T10:00:00Z",
         "text": "У Києві скасовано аварійні відключення."},
        {"channel": "Ukrenergo", "post_id": 3, "posted_at": "2026-11-05T10:00:00Z", "text": "Ситуація стабільна."},
    ])
    assert t.apply(conn, "2026-11-03", "2026-11-06") == {"emergency": 2, "schedule": 1}
    got = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT date, emergency_flag, source FROM outcomes")}
    assert got == {"2026-11-03": (1, "ukrenergo_rule_v2"), "2026-11-04": (0, "manual"),
                   "2026-11-05": (0, "ukrenergo_rule_v2")}  # 6-го дописів не було — невідомо


def test_forecast_uses_trained_model_when_given(tmp_path):
    from datetime import datetime, timezone
    from src.forecast import logreg, model
    conn = db.connect(tmp_path / "t.db")
    m = logreg.Model().fit([[1, 0, 0, 0, 0]] * 10 + [[0, 0, 0, 0, 0]] * 90, [1] * 9 + [0] + [0] * 88 + [1] * 2)
    trained = {"model": m, "trained_on": {"after_quiet": [2, 90], "after_emergency": [9, 10]}}
    fc = model.make_forecast(conn, datetime(2026, 12, 15, 18, tzinfo=timezone.utc), trained=trained)
    assert fc["method"] == "model" and fc["model_version"] == model.LOGREG_VERSION
    assert fc["probability"] < 0.25 and fc["formula_probability"] > 0
    assert fc["reasons"][0]["title"] == "Сьогодні екстрених не було" and "2 з 90" in fc["reasons"][0]["detail"]
    fc2 = model.make_forecast(conn, datetime(2026, 12, 15, 18, tzinfo=timezone.utc))
    assert fc2["method"] == "formula"  # без навченої моделі — формула


def test_archived_weather_is_visible_at_forecast_time(tmp_path):
    """Регресія: прогноз з архіву («…T18:00:00Z-hist») має бути видимий о 18:00 UTC D−1."""
    from datetime import datetime, timezone
    from src.forecast import model
    conn = db.connect(tmp_path / "t.db")
    conn.execute("INSERT INTO weather_daily (date, forecast_issued_at, t_min, t_max) VALUES"
                 " ('2026-01-10', '2026-01-09T18:00:00Z-hist', -12, -5)")
    sig = model.signals(conn, datetime(2026, 1, 9, 18, 0, tzinfo=timezone.utc))
    assert sig.t_min == -12


def test_headline_uses_one_day_horizon_model(tmp_path):
    from datetime import datetime, timezone
    from src.forecast import horizon, logreg, model
    conn = db.connect(tmp_path / "t.db")
    k = len(horizon.model_idx("1"))
    X = [[1.0] + [0.0] * (k - 1)] * 10 + [[0.0] * k] * 90
    m = logreg.Model().fit(X, [1] * 9 + [0] + [0] * 88 + [1] * 2)
    trained = {"horizon": {"1": {"model": m, "boot": []}},
               "trained_on": {"after_quiet": [2, 90], "after_emergency": [9, 10]}}
    fc = model.make_forecast(conn, datetime(2026, 12, 15, 18, tzinfo=timezone.utc), trained=trained)
    assert fc["model_version"] == model.H1_VERSION and fc["method"] == "model"
    assert fc["probability"] < 0.25 and fc["reasons"][0]["title"] == "Сьогодні екстрених не було"


def test_logreg_reaches_the_minimum_even_when_newton_overshoots():
    """Рідкісні події з довгими спокійними відрізками: повний крок Ньютона тут
    перестрибував мінімум, і ваги лишались випадковими (діапазон прогнозу був зависокий)."""
    from src.forecast import logreg
    X = [[0, 0, 4.1, 1.5, 0]] * 200 + [[1, 7, 0, 2.5, 15]] * 19 + [[1, 2, 0, 0, 0]] * 5 + [[0, 1, 1, 0, 0]] * 9
    y = [0] * 199 + [1] + [1] * 19 + [1, 1, 1, 0, 0] + [0] * 8 + [1]
    for l2 in (0.3, 1.0, 3.0, 10.0):
        m = logreg.Model(l2=l2).fit(X, y)
        Z = [[1.0] + [(r[j] - m.mu[j]) / m.sd[j] for j in range(5)] for r in X]
        beta = [m.b] + m.w
        err = [logreg._sig(sum(b * v for b, v in zip(beta, z))) - t for z, t in zip(Z, y)]
        grad = [sum(e * z[c] for e, z in zip(err, Z)) + (l2 * beta[c] if c else 0) for c in range(6)]
        assert max(abs(g) for g in grad) < 1e-5, (l2, m.w)


def test_weekly_alerts_are_not_in_the_model():
    """Прибрано за A/B-тестом на повних даних (docs/ab_test.md); мороз лишається."""
    names = [horizon.ALL_FEATURES[i] for i in horizon.model_idx("1")]
    assert names == ["екстрені сьогодні", "днів з екстреними за тиждень",
                     "днів від останніх екстрених (log)", "мороз завтра, °",
                     "сезон (косинус дня року)", "сезон (синус дня року)", "екстрені днів поспіль (log)"]
    assert not any("тривоги" in horizon.ALL_FEATURES[i] for i in horizon.model_idx("any7"))
    assert horizon.STREAK not in horizon.model_idx("any7")   # для «тижня загалом» не перевіряли


def test_streak_counts_days_in_a_row():
    from datetime import date
    o = {"2026-12-20": 0, "2026-12-21": 1, "2026-12-22": 1, "2026-12-23": 1}
    assert horizon.streak(True, o, date(2026, 12, 24)) == 4     # сьогодні + 3 дні поспіль
    assert horizon.streak(True, o, date(2026, 12, 21)) == 1     # учора без екстрених
    assert horizon.streak(False, o, date(2026, 12, 24)) == 0    # сьогодні тихо — серії немає


def test_backtest_does_not_see_future_schedule_changes(tmp_path):
    from datetime import datetime, timezone
    from src.forecast import model
    conn = db.connect(tmp_path / "t.db")
    for ts in ("2026-12-15T10:00:00Z", "2026-12-20T10:00:00Z", "2026-12-20T12:00:00Z"):
        conn.execute("INSERT INTO schedule_snapshots (ts_fetched, changed, raw_path, content_hash) VALUES (?, 1, '', '')", (ts,))
    at = lambda *a: model.signals(conn, datetime(*a, tzinfo=timezone.utc)).schedule_changes_24h
    assert at(2026, 3, 1, 18) == 0
    assert at(2026, 12, 20, 18) == 2


def test_season_is_continuous_over_new_year():
    from datetime import date
    a, b = horizon.season(date(2026, 12, 31)), horizon.season(date(2027, 1, 1))
    assert abs(a[0] - b[0]) < 0.01 and abs(a[1] - b[1]) < 0.03
    assert horizon.season(date(2026, 7, 2))[0] < -0.99   # середина літа — протилежна точка кола
