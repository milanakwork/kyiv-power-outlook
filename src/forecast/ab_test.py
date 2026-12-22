"""A/B-тест: чи покращують прогноз зовнішні фактори (тривоги, мороз, Укренерго, атаки)?

Для прогнозу «A/B» означає офлайн-експеримент на історії, а не розподіл
відвідувачів: обидві моделі роблять прогноз на ТІ САМІ дні в тих самих умовах
(walk-forward, без підглядання), і ми порівнюємо помилки попарно.

  A (контроль)  — лише історія відключень: екстрені сьогодні, днів з екстреними за
                  тиждень, днів від останніх. Модель на сайті = A + мороз.
  B (варіант)   — A + усі зовнішні фактори: тривоги за тиждень і за 24 год, червоні тривоги,
                  мороз завтра, черги Укренерго на завтра, атака на Київ,
                  новини медіа про удари по енергетиці (Київ/Київщина за 48 год,
                  Україна за добу).
  A+x           — A + один фактор (абляція): котрий із них дає ефект.

Метрики (для кожного горизонту 1–7 днів і разом):
  Brier — середній квадрат помилки ймовірності (головна, нижче — краще);
  log loss — штрафує впевнені промахи;
  BSS — Brier skill score проти кліматології (> 0 — корисніше за «звичайну частоту»);
  AUC — чи ставить модель екстрені дні вище за звичайні (0,5 — навмання);
  recall / хибні тривоги при порозі 25%.

Значущість: парний блоковий бутстреп різниці Brier (B − A) по тижневих блоках
(сусідні дні залежні), 2000 повторів → 95% інтервал і частка повторів, де B краща.
Різниця значуща, якщо 95% інтервал не містить нуля.

    python -m src.forecast.ab_test        # друкує таблиці й пише docs/ab_test.md
"""
from __future__ import annotations

import json
import logging
import math
import random
from datetime import date

from src import config, db
from src.forecast import backtest, horizon

log = logging.getLogger(__name__)
BASE = list(range(len(horizon.FEATURES)))                       # 0..2
EXT = {name: i for i, name in enumerate(horizon.ALL_FEATURES) if i >= len(horizon.FEATURES)}
VARIANTS = {"A": BASE, "B": BASE + list(EXT.values())}
ABLATIONS = {
    "A + тривоги за тиждень": BASE + [EXT["тривоги за тиждень, год/добу"]],
    "A + тривоги за добу": BASE + [EXT["тривоги за 24 год, год"], EXT["червоні тривоги за 24 год"]],
    "A + мороз": BASE + [EXT["мороз завтра, °"]],
    "A + Укренерго": BASE + [EXT["черги Укренерго на завтра"]],
    "A + атака": BASE + [EXT["атака на Київ за добу"]],
    "A + новини": BASE + [EXT["новини: удар по енергетиці Києва/Київщини за 48 год"],
                          EXT["новини: удари по енергетиці України за добу (log)"]],
    "A + мороз + тривоги за тиждень": BASE + [EXT["мороз завтра, °"], EXT["тривоги за тиждень, год/добу"]],
    "A + мороз + сезон": BASE + [EXT["мороз завтра, °"], EXT["сезон (косинус дня року)"], EXT["сезон (синус дня року)"]],
    "A + мороз + новини": BASE + [EXT["мороз завтра, °"], EXT["новини: удар по енергетиці Києва/Київщини за 48 год"],
                                  EXT["новини: удари по енергетиці України за добу (log)"]],
}
KEYS = horizon.KEYS
N_BOOT = 2000


def _auc(p, y):
    pos = [a for a, t in zip(p, y) if t]
    neg = [a for a, t in zip(p, y) if not t]
    if not pos or not neg:
        return None
    wins = sum((a > b) + 0.5 * (a == b) for a in pos for b in neg)
    return wins / (len(pos) * len(neg))


def metrics(p, clim, y) -> dict:
    n = len(y)
    if not n:
        return {"n": 0}
    eps = 1e-6
    brier = sum((a - t) ** 2 for a, t in zip(p, y)) / n
    bc = sum((a - t) ** 2 for a, t in zip(clim, y)) / n
    ll = -sum(t * math.log(max(a, eps)) + (1 - t) * math.log(max(1 - a, eps)) for a, t in zip(p, y)) / n
    caught = sum(1 for a, t in zip(p, y) if t and a >= 0.25)
    warned = sum(1 for a in p if a >= 0.25)
    auc = _auc(p, y)
    return {"n": n, "events": sum(y), "brier": round(brier, 4), "logloss": round(ll, 4),
            "bss": round(1 - brier / bc, 3) if bc else None, "auc": round(auc, 3) if auc is not None else None,
            "recall": round(caught / sum(y), 3) if sum(y) else None, "false_alarms": warned - caught}


def paired_bootstrap(d0s, pa, pb, y, n=N_BOOT, seed=7) -> dict:
    """95% інтервал різниці Brier (B − A) з тижневими блоками за датою прогнозу."""
    weeks: dict[str, list[int]] = {}
    for i, d in enumerate(d0s):
        iso = date.fromisoformat(d).isocalendar()
        weeks.setdefault(f"{iso[0]}-{iso[1]}", []).append(i)
    blocks = list(weeks.values())
    rnd = random.Random(seed)
    diffs = []
    for _ in range(n):
        idx = [i for _ in blocks for i in rnd.choice(blocks)]
        diffs.append(sum((pb[i] - y[i]) ** 2 - (pa[i] - y[i]) ** 2 for i in idx) / len(idx))
    diffs.sort()
    obs = sum((b - t) ** 2 - (a - t) ** 2 for a, b, t in zip(pa, pb, y)) / len(y)
    lo, hi = diffs[int(0.025 * n)], diffs[int(0.975 * n) - 1]
    return {"delta": round(obs, 5), "ci95": [round(lo, 5), round(hi, 5)],
            "p_b_better": round(sum(1 for x in diffs if x < 0) / n, 3),
            "significant": hi < 0 or lo > 0}


def _preds(conn, outcomes, hall, idx):
    feats = {d: [v[i] for i in idx] for d, v in hall.items()}
    pr: dict = {}
    horizon.run(conn, outcomes, feats, preds=pr)
    return pr


def _pool(pr):
    """Усі горизонти 1–7 разом (без «тижня»), з ключем (горизонт, дата)."""
    out = {"key": [], "d0": [], "p": [], "clim": [], "y": []}
    for k in KEYS[:-1]:
        for d, p, c, t in zip(pr[k]["d0"], pr[k]["p"], pr[k]["clim"], pr[k]["y"]):
            out["key"].append((k, d)); out["d0"].append(d); out["p"].append(p); out["clim"].append(c); out["y"].append(t)
    return out


def _align(a, b):
    """Лише спільні (горизонт, дата): варіанти мають однакові дні, але про всяк випадок."""
    kb = {k: i for i, k in enumerate(b["key"])}
    ia = [i for i, k in enumerate(a["key"]) if k in kb]
    ib = [kb[a["key"][i]] for i in ia]
    pick = lambda s, ii: {f: [s[f][i] for i in ii] for f in ("d0", "p", "clim", "y")}
    return pick(a, ia), pick(b, ib)


def run(conn) -> dict:
    trained: dict = {}
    backtest.run(conn, keep_model=trained)
    outcomes, hall = trained["ab_inputs"]
    pr = {name: _preds(conn, outcomes, hall, idx) for name, idx in {**VARIANTS, **ABLATIONS}.items()}
    res = {"features": {"A": [horizon.ALL_FEATURES[i] for i in VARIANTS["A"]],
                        "B_extra": [horizon.ALL_FEATURES[i] for i in VARIANTS["B"] if i not in BASE]},
           "by_horizon": {}, "pooled": {}, "ablation": {}}
    for k in KEYS:
        a, b = pr["A"][k], pr["B"][k]
        res["by_horizon"][k] = {"A": metrics(a["p"], a["clim"], a["y"]), "B": metrics(b["p"], b["clim"], b["y"]),
                                "test": paired_bootstrap(a["d0"], a["p"], b["p"], a["y"]) if a["y"] else None}
    A, B = _align(_pool(pr["A"]), _pool(pr["B"]))
    res["pooled"] = {"A": metrics(A["p"], A["clim"], A["y"]), "B": metrics(B["p"], B["clim"], B["y"]),
                     "test": paired_bootstrap(A["d0"], A["p"], B["p"], A["y"])}
    for name in ABLATIONS:
        A2, X = _align(_pool(pr["A"]), _pool(pr[name]))
        res["ablation"][name] = {"metrics": metrics(X["p"], X["clim"], X["y"]),
                                 "test": paired_bootstrap(A2["d0"], A2["p"], X["p"], A2["y"])}
    return res


def _f(x, nd=3):
    return "—" if x is None else (f"{x:.{nd}f}".replace(".", ",") if isinstance(x, float) else str(x))


def report(r: dict) -> str:
    L = ["# A/B-тест: чи покращують прогноз зовнішні фактори", "",
         "Згенеровано `python -m src.forecast.ab_test`. Методику описано в `src/forecast/ab_test.py`.", "",
         f"- **A (контроль; модель на сайті = A + мороз):** {', '.join(r['features']['A'])}.",
         f"- **B (варіант):** A + {', '.join(r['features']['B_extra'])}.",
         "- Обидва варіанти прогнозують ті самі дні, walk-forward без підглядання.",
         "- ΔBrier = Brier(B) − Brier(A): **від'ємна — B краща**. 95% інтервал — парний блоковий бутстреп по тижнях.",
         "", "## Разом, горизонти 1–7 днів", ""]
    p = r["pooled"]
    L += ["| | Brier | log loss | BSS | AUC | вчасно | хибні тривоги |", "|---|---|---|---|---|---|---|"]
    for v in ("A", "B"):
        m = p[v]
        L.append(f"| {v} | {_f(m['brier'], 4)} | {_f(m['logloss'], 4)} | {_f(m['bss'])} | {_f(m['auc'])} | "
                 f"{_f(m['recall'])} | {m['false_alarms']} |")
    t = p["test"]
    L += ["", f"ΔBrier = **{_f(t['delta'], 5)}**, 95% інтервал [{_f(t['ci95'][0], 5)}; {_f(t['ci95'][1], 5)}], "
              f"B краща в {round(t['p_b_better'] * 100)}% повторів бутстрепу → "
              f"**{'значуща різниця' if t['significant'] else 'різниця незначуща'}**.", "",
          "## По горизонтах", "",
          "| горизонт | подій | Brier A | Brier B | BSS A | BSS B | AUC A | AUC B | ΔBrier [95%] | значуща |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for k, h in r["by_horizon"].items():
        a, b, t = h["A"], h["B"], h["test"] or {}
        name = "тиждень" if k == "any7" else f"{k} д."
        L.append(f"| {name} | {a.get('events')} | {_f(a.get('brier'), 4)} | {_f(b.get('brier'), 4)} | {_f(a.get('bss'))} | "
                 f"{_f(b.get('bss'))} | {_f(a.get('auc'))} | {_f(b.get('auc'))} | {_f(t.get('delta'), 4)} "
                 f"[{_f((t.get('ci95') or [None])[0], 4)}; {_f((t.get('ci95') or [None, None])[1], 4)}] | "
                 f"{'так' if t.get('significant') else 'ні'} |")
    L += ["", "## Абляція: кожен зовнішній фактор окремо (разом 1–7 днів)", "",
          "| варіант | Brier | BSS | AUC | ΔBrier проти A [95%] | B краща в | значуща |", "|---|---|---|---|---|---|---|"]
    for name, x in r["ablation"].items():
        m, t = x["metrics"], x["test"]
        L.append(f"| {name} | {_f(m['brier'], 4)} | {_f(m['bss'])} | {_f(m['auc'])} | {_f(t['delta'], 5)} "
                 f"[{_f(t['ci95'][0], 5)}; {_f(t['ci95'][1], 5)}] | {round(t['p_b_better'] * 100)}% | "
                 f"{'так' if t['significant'] else 'ні'} |")
    return "\n".join(L) + "\n"


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    with db.connect() as conn:
        r = run(conn)
    text = report(r)
    print(text)
    (config.DATA_DIR / "ab_test.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    out = config.ROOT / "docs" / "ab_test.md" if hasattr(config, "ROOT") else None
    if out:
        out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
