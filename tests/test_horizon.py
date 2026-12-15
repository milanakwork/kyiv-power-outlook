"""Прогноз на тиждень: мітки горизонтів, відсутність «підглядання», узгодженість."""
from __future__ import annotations

import random
from datetime import date, timedelta

from src.forecast import horizon, logreg


def test_labels():
    o = {"2026-11-02": 0, "2026-11-03": 1, "2026-11-04": 0}
    d0 = date(2026, 11, 1)
    assert horizon.label(o, d0, "1") == 0 and horizon.label(o, d0, "2") == 1
    assert horizon.label(o, d0, "5") is None            # результат ще невідомий
    assert horizon.label(o, d0, "any7") == 1            # є відомий екстрений день
    quiet = {(d0 + timedelta(days=i)).isoformat(): 0 for i in range(1, 6)}
    assert horizon.label(quiet, d0, "any7") == 0        # 5 з 7 відомі, жодного
    assert horizon.label({"2026-11-02": 0}, d0, "any7") is None


def test_newton_matches_known_solution():
    # симетричні дані: x=1 → 80% подій, x=0 → 20%; без регуляризації логіт = ±ln 4
    X = [[1.0]] * 50 + [[0.0]] * 50
    y = [1] * 40 + [0] * 10 + [1] * 10 + [0] * 40
    m = logreg.Model(l2=1e-6).fit(X, y)
    assert abs(m.predict([1.0]) - 0.8) < 1e-3 and abs(m.predict([0.0]) - 0.2) < 1e-3


def test_walk_forward_has_no_lookahead(tmp_path):
    """Якщо мітки — чистий шум, модель не може бути помітно кращою за кліматологію:
    інакше вона «бачила» майбутнє."""
    rnd = random.Random(1)
    start = date(2026, 1, 1)
    outcomes = {(start + timedelta(days=i)).isoformat(): int(rnd.random() < 0.15) for i in range(300)}
    feats = {d: [rnd.random(), rnd.random()] for d in list(outcomes)[:-8]}
    r = horizon.run(None, outcomes, feats)
    for key, h in r["horizons"].items():
        assert h["n"] > 100
        assert h["skill"] < 0.05, (key, h["skill"])
