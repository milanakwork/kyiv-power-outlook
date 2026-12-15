"""Логістична регресія без зовнішніх бібліотек: навчена модель із плану (етап 4).

Чому своя, а не scikit-learn: даних — сотні рядків і кілька ознак, тож
кількадесят рядків коду повністю прозорі й не тягнуть залежностей у CI.
L2-регуляризація стримує ваги, бо подій мало (план: «~10 подій на ознаку»).
"""
from __future__ import annotations

import math

FEATURES = ["емергенція сьогодні", "тривоги за 24 год, год", "мороз, °", "черги Укренерго", "атака на Київ"]


def features(sig) -> list[float]:
    """Ті самі сигнали, що й у формулі, але ваги підбирає навчання."""
    return [
        1.0 if (sig.emergency_today or sig.kyiv_emergency_announced) else 0.0,
        min(sig.alerts_minutes / 60, 8.0),
        max(0.0, -(sig.t_min if sig.t_min is not None else 0.0)),
        sig.plan_queues_max or 0.0,
        1.0 if sig.kyiv_damage else 0.0,
    ]


def _sig(z: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


class Model:
    def __init__(self, l2: float = 1.0, iters: int = 1500, lr: float = 0.2):
        self.l2, self.iters, self.lr = l2, iters, lr
        self.mu: list[float] = []
        self.sd: list[float] = []
        self.w: list[float] = []
        self.b = 0.0

    def fit(self, X: list[list[float]], y: list[int]) -> "Model":
        n, k = len(X), len(X[0])
        self.mu = [sum(r[j] for r in X) / n for j in range(k)]
        self.sd = [max(1e-6, math.sqrt(sum((r[j] - self.mu[j]) ** 2 for r in X) / n)) for j in range(k)]
        Z = [[(r[j] - self.mu[j]) / self.sd[j] for j in range(k)] for r in X]
        self.w, base = [0.0] * k, sum(y) / n
        self.b = math.log(max(base, 1e-3) / max(1 - base, 1e-3))
        for _ in range(self.iters):  # звичайний градієнтний спуск
            gw, gb = [0.0] * k, 0.0
            for z, t in zip(Z, y):
                e = _sig(self.b + sum(wi * zi for wi, zi in zip(self.w, z))) - t
                gb += e
                for j in range(k):
                    gw[j] += e * z[j]
            self.b -= self.lr * gb / n
            self.w = [wj - self.lr * (gw[j] / n + self.l2 * wj / n) for j, wj in enumerate(self.w)]
        return self

    def predict(self, x: list[float]) -> float:
        z = [(x[j] - self.mu[j]) / self.sd[j] for j in range(len(x))]
        return _sig(self.b + sum(wi * zi for wi, zi in zip(self.w, z)))

    def weights(self) -> dict[str, float]:
        return {name: round(w, 2) for name, w in zip(FEATURES, self.w)}
