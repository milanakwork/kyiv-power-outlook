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

# ---------- Нові сигнали «система під навантаженням» (24.12.2026) ----------
# Модель на сайті майже не бачить ПЕРШИХ днів нових хвиль екстрених (3 з 40 на історії): усі її
# ознаки — про те, що вже сталося. Тут перевіряємо сигнали, що могли б передувати новій хвилі.
# Усі — лише те, що відомо ввечері D0 (без підглядання в майбутнє):
NEW = ["графіки сьогодні", "днів з графіками за тиждень", "план відключень на завтра оголошено",
       "похолодання завтра, °"]


def stress_features(conn, d0s) -> dict[str, list[float]]:
    """{D0: [графіки сьогодні, днів з графіками за 7 днів, план на завтра, похолодання]}.
    Графіки — тип дня «графіки» або «екстрені» з docs/day_types.csv (src/processing/day_types.py);
    план на завтра — графіки на D0+1 оголосили до 20:00 D0 (plan_eve);
    похолодання — наскільки нічна температура завтра нижча за середню трьох останніх ночей."""
    from datetime import timedelta
    kinds, plan = {}, {}
    try:
        for d, t, pe in conn.execute("SELECT date, type, plan_eve FROM day_types"):
            kinds[d] = 1.0 if t in ("графіки", "екстрені") else 0.0
            plan[d] = float(pe or 0)
    except Exception:   # таблиці ще немає — ознаки нульові, тест не падає
        pass
    tmin = {}
    for d, t in conn.execute("SELECT date, t_min FROM weather_daily w WHERE forecast_issued_at ="
                             " (SELECT MAX(forecast_issued_at) FROM weather_daily x WHERE x.date = w.date)"):
        if t is not None:
            tmin[d] = t
    out = {}
    for iso in d0s:
        d0 = date.fromisoformat(iso)
        day = lambda i: (d0 + timedelta(days=i)).isoformat()
        past = [tmin[day(-i)] for i in range(3) if day(-i) in tmin]
        drop = max(0.0, sum(past) / len(past) - tmin[day(1)]) if past and day(1) in tmin else 0.0
        out[iso] = [kinds.get(iso, 0.0), sum(kinds.get(day(-i), 0.0) for i in range(7)),
                    plan.get(day(1), 0.0), min(drop, 12.0)]
    return out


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


def starts_of(outcomes: dict[str, int]):
    """Перший день хвилі: екстрені того дня, а напередодні — точно без них."""
    from datetime import timedelta
    return lambda target: bool(outcomes.get(target)) and outcomes.get(
        (date.fromisoformat(target) - timedelta(days=1)).isoformat()) == 0


def start_metrics(pool, is_start) -> dict:
    """Скільки перших днів хвиль модель попередила (поріг 25%) і скільки всього даремних тривог."""
    st = [i for i, t in enumerate(pool["target"]) if is_start(t)]
    caught = sum(1 for i in st if pool["p"][i] >= 0.25)
    warned = sum(1 for p in pool["p"] if p >= 0.25)
    ev_caught = sum(1 for p, y in zip(pool["p"], pool["y"]) if y and p >= 0.25)
    return {"starts": len(st), "starts_caught": caught, "events": sum(pool["y"]), "caught": ev_caught,
            "false_alarms": warned - ev_caught,
            "start_p_mean": round(sum(pool["p"][i] for i in st) / len(st), 3) if st else None}


def _preds(conn, outcomes, hall, idx):
    feats = {d: [v[i] for i in idx] for d, v in hall.items()}
    pr: dict = {}
    horizon.run(conn, outcomes, feats, preds=pr)
    return pr


def _pool(pr):
    """Усі горизонти 1–7 разом (без «тижня»), з ключем (горизонт, дата)."""
    from datetime import timedelta
    out = {"key": [], "d0": [], "p": [], "clim": [], "y": [], "target": []}
    for k in KEYS[:-1]:
        for d, p, c, t in zip(pr[k]["d0"], pr[k]["p"], pr[k]["clim"], pr[k]["y"]):
            out["key"].append((k, d)); out["d0"].append(d); out["p"].append(p); out["clim"].append(c); out["y"].append(t)
            out["target"].append((date.fromisoformat(d) + timedelta(days=int(k))).isoformat())
    return out


def _one(pr, k="1"):
    """Лише горизонт k (за замовчуванням — завтра), у форматі _pool."""
    from datetime import timedelta
    x = pr[k]
    return {"key": [(k, d) for d in x["d0"]], "d0": list(x["d0"]), "p": list(x["p"]), "clim": list(x["clim"]),
            "y": list(x["y"]), "target": [(date.fromisoformat(d) + timedelta(days=int(k))).isoformat() for d in x["d0"]]}


def _align(a, b):
    """Лише спільні (горизонт, дата): варіанти мають однакові дні, але про всяк випадок."""
    kb = {k: i for i, k in enumerate(b["key"])}
    ia = [i for i, k in enumerate(a["key"]) if k in kb]
    ib = [kb[a["key"][i]] for i in ia]
    pick = lambda s, ii: {f: [s[f][i] for i in ii] for f in ("d0", "p", "clim", "y", "target") if f in s}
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
    res["stress"] = stress_test(conn, outcomes, hall)
    return res


def stress_test(conn, outcomes, hall) -> dict:
    """Нові сигнали проти моделі, що вже на сайті (S = історія + мороз + сезон), — завтра й 1–7 днів.
    Окремо — перші дні хвиль: саме їх модель на сайті майже не бачить."""
    sf = stress_features(conn, list(hall))
    h2 = {d: v + sf[d] for d, v in hall.items()}
    n0 = len(horizon.ALL_FEATURES)
    NX = {name: n0 + i for i, name in enumerate(NEW)}
    S = BASE + [horizon.FROST] + horizon.SEASON
    variants = {
        "S (на сайті)": S,
        "S + графіки сьогодні й за тиждень": S + [NX["графіки сьогодні"], NX["днів з графіками за тиждень"]],
        "S + план на завтра": S + [NX["план відключень на завтра оголошено"]],
        "S + похолодання": S + [NX["похолодання завтра, °"]],
        "S + новини про удари": S + [EXT["новини: удар по енергетиці Києва/Київщини за 48 год"],
                                     EXT["новини: удари по енергетиці України за добу (log)"]],
        "S + усі нові": S + list(NX.values()),
        "S + усі нові + новини": S + list(NX.values()) + [EXT["новини: удар по енергетиці Києва/Київщини за 48 год"],
                                                          EXT["новини: удари по енергетиці України за добу (log)"]],
    }
    is_start = starts_of(outcomes)
    pr = {name: _preds(conn, outcomes, h2, idx) for name, idx in variants.items()}
    out = {"features": NEW, "variants": {}}
    base = "S (на сайті)"
    for name in variants:
        r = {}
        for scope, get in (("завтра", _one), ("1–7 днів", _pool)):
            Sb, X = _align(get(pr[base]), get(pr[name]))
            r[scope] = {"metrics": metrics(X["p"], X["clim"], X["y"]), "starts": start_metrics(X, is_start),
                        "test": None if name == base else paired_bootstrap(Sb["d0"], Sb["p"], X["p"], Sb["y"])}
        out["variants"][name] = r
    return out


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
    st = r.get("stress")
    if st:
        L += ["", "## Нові сигнали проти моделі на сайті (24.12.2026)", "",
              "S — модель, що зараз на сайті: історія відключень + мороз + сезон. Нові ознаки: " + ", ".join(st["features"]) + ".",
              "«Перші дні» — день з екстреними, коли напередодні їх точно не було: головне, чого модель на сайті не бачить.",
              "Поріг попередження — 25% («середній» ризик).", ""]
        for scope in ("завтра", "1–7 днів"):
            L += [f"### {scope.capitalize()}", "",
                  "| варіант | Brier | AUC | попередили про дні з екстреними | **перші дні хвиль** | серед. ймовірність у перший день | даремні тривоги | ΔBrier проти S [95%] | значуща |",
                  "|---|---|---|---|---|---|---|---|---|"]
            for name, x in st["variants"].items():
                m, s_, t = x[scope]["metrics"], x[scope]["starts"], x[scope]["test"]
                L.append(f"| {name} | {_f(m['brier'], 4)} | {_f(m['auc'])} | {s_['caught']} з {s_['events']} | "
                         f"**{s_['starts_caught']} з {s_['starts']}** | {_f(s_['start_p_mean'])} | {s_['false_alarms']} | "
                         + (f"{_f(t['delta'], 5)} [{_f(t['ci95'][0], 5)}; {_f(t['ci95'][1], 5)}] | {'так' if t['significant'] else 'ні'} |"
                            if t else "— | — |"))
            L.append("")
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
