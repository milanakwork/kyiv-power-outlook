"""Логістична регресія без зовнішніх бібліотек: навчена модель із плану (етап 4).

Чому своя, а не scikit-learn: даних — сотні рядків і кілька ознак, тож
кількадесят рядків коду повністю прозорі й не тягнуть залежностей у CI.
L2-регуляризація стримує ваги, бо подій мало (план: «~10 подій на ознаку»).
Сила L2 = 10 обрана з сітки 3 / 10 / 30 / 100 на бектесті: 10 трохи краща за 3 і 30,
при 100 модель недонавчена. Це єдиний підібраний на історії параметр.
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


def _solve(A: list[list[float]], b: list[float]) -> list[float]:
    """Розв'язок A·x = b методом Гаусса з вибором головного елемента."""
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[piv] = M[piv], M[c]
        d = M[c][c] if abs(M[c][c]) > 1e-12 else 1e-12
        for r in range(c + 1, n):
            f = M[r][c] / d
            if f:
                for cc in range(c, n + 1):
                    M[r][cc] -= f * M[c][cc]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        d = M[r][r] if abs(M[r][r]) > 1e-12 else 1e-12
        x[r] = (M[r][n] - sum(M[r][cc] * x[cc] for cc in range(r + 1, n))) / d
    return x


def _sig(z: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


def _loss(beta: list[float], Z: list[list[float]], y: list[int], l2: float) -> float:
    """Σ logloss + l2/2·‖w‖² — те, що мінімізує fit (вільний член не штрафуємо)."""
    s = 0.0
    for z, t in zip(Z, y):
        v = sum(bi * zi for bi, zi in zip(beta, z))
        s += math.log1p(math.exp(-abs(v))) + max(v, 0.0) - t * v
    return s + l2 / 2 * sum(b * b for b in beta[1:])


class Model:
    def __init__(self, l2: float = 10.0, iters: int = 1500, lr: float = 0.2):
        self.l2, self.iters, self.lr = l2, iters, lr
        self.mu: list[float] = []
        self.sd: list[float] = []
        self.w: list[float] = []
        self.b = 0.0

    def fit(self, X: list[list[float]], y: list[int]) -> "Model":
        """Метод Ньютона (IRLS) для L2-логістичної регресії: мінімізує
        Σ logloss + l2/2·‖w‖² (вільний член не штрафуємо). Сходиться за ~10 кроків,
        тож можна перенавчати модель на кожен день бектесту. Повний крок Ньютона може
        «перестрибнути» мінімум і вже не повернутися (так було в частини бутстреп-вибірок),
        тому крок ділимо навпіл, доки помилка справді не зменшиться. `iters`/`lr` лишено
        для сумісності: це той самий оптимум, що й у градієнтного спуску."""
        n, k = len(X), len(X[0])
        self.mu = [sum(r[j] for r in X) / n for j in range(k)]
        self.sd = [max(1e-6, math.sqrt(sum((r[j] - self.mu[j]) ** 2 for r in X) / n)) for j in range(k)]
        Z = [[1.0] + [(r[j] - self.mu[j]) / self.sd[j] for j in range(k)] for r in X]
        base = min(max(sum(y) / n, 1e-3), 1 - 1e-3)
        beta = [math.log(base / (1 - base))] + [0.0] * k
        loss = _loss(beta, Z, y, self.l2)
        for _ in range(100):
            g = [0.0] * (k + 1)
            H = [[0.0] * (k + 1) for _ in range(k + 1)]
            for z, t in zip(Z, y):
                p = _sig(sum(bi * zi for bi, zi in zip(beta, z)))
                e, w = p - t, max(p * (1 - p), 1e-9)
                for a in range(k + 1):
                    g[a] += e * z[a]
                    za = w * z[a]
                    Ha = H[a]
                    for c in range(a, k + 1):
                        Ha[c] += za * z[c]
            for a in range(1, k + 1):
                g[a] += self.l2 * beta[a]
                H[a][a] += self.l2
            for a in range(k + 1):
                for c in range(a):
                    H[a][c] = H[c][a]
            step = _solve(H, g)
            slope = sum(gi * si for gi, si in zip(g, step))
            t = 1.0
            while True:
                new = [b - t * s for b, s in zip(beta, step)]
                new_loss = _loss(new, Z, y, self.l2)
                # 1e-9 — запас на похибку округлення біля самого мінімуму
                if new_loss <= loss - 1e-4 * t * slope + 1e-9 or t < 1e-6:
                    break
                t /= 2
            beta, loss = new, new_loss
            if max(abs(s) for s in step) < 1e-7:
                break
        self.b, self.w = beta[0], beta[1:]
        return self

    def predict(self, x: list[float]) -> float:
        z = [(x[j] - self.mu[j]) / self.sd[j] for j in range(len(x))]
        return _sig(self.b + sum(wi * zi for wi, zi in zip(self.w, z)))

    def weights(self) -> dict[str, float]:
        return {name: round(w, 2) for name, w in zip(FEATURES, self.w)}

    def weights_named(self, names: list[str]) -> dict[str, float]:
        return {name: round(w, 2) for name, w in zip(names, self.w)}
