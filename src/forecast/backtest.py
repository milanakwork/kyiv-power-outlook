"""Бектест walk-forward: як прогнози спрацювали б на минулих днях.

Для кожного дня D, для якого відомий результат (outcomes) і відомий
результат напередодні D−1, робимо прогноз так, ніби зараз вечір D−1
(20:00 за Києвом), і порівнюємо з тим, що сталося в D.

Порівнюємо два підходи:
- інерція «завтра як сьогодні» (baseline з плану): ризик 100%, якщо
  екстрені були в D−1, інакше 0%;
- формула heuristic-v0 з model.py — та сама, що працює на сайті.

Чого бектест НЕ бачить: зміни графіка YASNO (їх історії не існує, ознака = 0)
і погоду, якої ще не знали (беремо архів прогнозів Open-Meteo, а не факт).

Метрики (план, розділ 9): recall і precision для класу «екстрені»,
Brier score, окремо — чи впіймали день ПОЧАТКУ епізоду.

    python -m src.forecast.backtest
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, time, timedelta, timezone

from src import config, db
from src.collectors.common import FetchError, fetch
from src.forecast import horizon, logreg, model, sched

log = logging.getLogger(__name__)
ISSUED_MARK = "hist"
VERIFIED = {"manual", "mev_rule_v2", "yasno"}
MIN_TRAIN = 60  # позначка в weather_daily: прогноз з архіву Open-Meteo


def backfill_weather(conn, start: date, end: date) -> int:
    """Прогноз t_min/t_max з архіву Open-Meteo для днів [start, end].
    Записуємо як «випущений о 18:00 UTC напередодні»: так signals() бере його,
    лише коли прогноз робиться ввечері D−1, і не бачить його раніше."""
    have = {r[0] for r in conn.execute(
        "SELECT date FROM weather_daily WHERE forecast_issued_at LIKE ?", (f"%{ISSUED_MARK}%",))}
    need = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    if all(d.isoformat() in have for d in need):
        return 0
    params = {"latitude": config.KYIV_LAT, "longitude": config.KYIV_LON,
              "start_date": start.isoformat(), "end_date": end.isoformat(),
              "daily": "temperature_2m_min,temperature_2m_max", "timezone": config.TIMEZONE}
    daily = fetch(config.OPEN_METEO_HIST_URL, params=params).json()["daily"]
    rows = []
    for d, tmin, tmax in zip(daily["time"], daily["temperature_2m_min"], daily["temperature_2m_max"]):
        issued = (date.fromisoformat(d) - timedelta(days=1)).isoformat() + f"T18:00:00Z-{ISSUED_MARK}"
        rows.append((d, issued, tmin, tmax))
    conn.executemany("INSERT OR REPLACE INTO weather_daily (date, forecast_issued_at, t_min, t_max)"
                     " VALUES (?, ?, ?, ?)", rows)
    conn.commit()
    return len(rows)


def metrics(days: list[dict], key: str) -> dict:
    """recall / precision для «попередили» = імовірність ≥ 25% (середній або високий),
    Brier — середній квадрат помилки ймовірності."""
    events = [d for d in days if d["actual"]]
    warned = [d for d in days if d[key] >= 0.25]
    caught = [d for d in events if d[key] >= 0.25]
    starts = [d for d in events if d["start"]]
    brier = sum((d[key] - d["actual"]) ** 2 for d in days) / len(days) if days else None
    return {
        "events": len(events), "caught": len(caught),
        "warned": len(warned), "false_alarms": len(warned) - len(caught),
        "recall": round(len(caught) / len(events), 3) if events else None,
        "precision": round(len(caught) / len(warned), 3) if warned else None,
        "brier": round(brier, 3) if brier is not None else None,
        "starts": len(starts), "starts_caught": sum(1 for d in starts if d[key] >= 0.25),
    }


def bootstrap(X: list, y: list, n: int = 60, block: int = 7, seed: int = 2026) -> list:
    """Блоковий бутстреп: тасуємо тижневі блоки днів, а не окремі дні, бо сусідні
    дні залежать (епізоди тривають кілька діб). Кожна вибірка — своя модель;
    розкид їхніх прогнозів = невизначеність, що походить з обмеженої історії."""
    import random
    rnd = random.Random(seed)
    blocks = [list(range(i, min(i + block, len(X)))) for i in range(0, len(X), block)]
    models = []
    for _ in range(n):
        idx = [j for _ in blocks for j in rnd.choice(blocks)]
        yy = [y[j] for j in idx]
        if 0 < sum(yy) < len(yy):  # модель без жодної події (чи лише з подіями) не навчити
            models.append(logreg.Model(iters=600).fit([X[j] for j in idx], yy))
    return models


def run(conn, keep_model: dict | None = None) -> dict:
    """keep_model — словник, куди покласти модель, навчену на ВСІЙ відомій історії
    (для живого прогнозу); у JSON результату вона не потрапляє."""
    rows = conn.execute("SELECT date, emergency_flag, source FROM outcomes"
                        " WHERE emergency_flag IS NOT NULL ORDER BY date").fetchall()
    outcomes = {r[0]: r[1] for r in rows}
    source = {r[0]: r[2] for r in rows}
    if not outcomes:
        return {"days": [], "n": 0}
    dates = sorted(date.fromisoformat(d) for d in outcomes)
    try:
        backfill_weather(conn, dates[0], dates[-1])
    except (FetchError, KeyError, ValueError) as exc:  # без погоди бектест усе одно має сенс
        log.warning("архів погоди недоступний: %s", exc)

    days, feats, hfeats, hall = [], {}, {}, {}
    for d in dates:
        prev = (d - timedelta(days=1)).isoformat()
        if prev not in outcomes:
            continue  # не знаємо, що було напередодні — чесно пропускаємо
        now = datetime.combine(d - timedelta(days=1), time(20), model.KYIV).astimezone(timezone.utc)
        sig = model.signals(conn, now)
        p, _ = model.score(sig)
        feats[d.isoformat()] = logreg.features(sig)
        # ознаки для тижневого прогнозу — на той самий вечір D0 = D−1
        hall[prev] = horizon.features_all(conn, sig, outcomes, d - timedelta(days=1), now)
        hfeats[prev] = hall[prev][:len(horizon.FEATURES)]
        actual = int(outcomes[d.isoformat()])
        days.append({
            "date": d.isoformat(), "actual": actual,
            "start": bool(actual and not outcomes[prev]),
            "inertia": float(outcomes[prev]), "formula": round(p, 3),
            "level": model.level_of(p),
            # перевірено людиною (або наш власний збір) — чи попередня мітка правила Укренерго
            "verified": source[d.isoformat()] in VERIFIED and source[prev] in VERIFIED,
        })
    # Модель на сайті = тижнева модель на горизонті 1 день (історія + мороз).
    # Її walk-forward прогнози беремо з horizon.run: пара (вечір D0 → D0+1) вчиться
    # лише на парах, чий результат відомий того вечора.
    hkeep: dict = {}
    hpreds: dict = {}
    hres = horizon.run(conn, outcomes, hall, keep=hkeep, preds=hpreds, select=horizon.model_idx)
    by_date = {(date.fromisoformat(d0) + timedelta(days=1)).isoformat(): p
               for d0, p in zip(hpreds["1"]["d0"], hpreds["1"]["p"])}
    for x in days:
        x["model"] = round(by_date[x["date"]], 3) if x["date"] in by_date else None
    last_w = hkeep["1"]["model"].weights_named([horizon.ALL_FEATURES[i] for i in horizon.model_idx("1")]) \
        if hkeep and hkeep.get("1") else None
    scored = [x for x in days if x["model"] is not None]
    ver = [x for x in days if x["verified"]]
    result = {
        "n": len(days),
        "period": [days[0]["date"], days[-1]["date"]] if days else None,
        "inertia": metrics(days, "inertia"),
        "formula": metrics(days, "formula"),
        "verified": {"n": len(ver), "inertia": metrics(ver, "inertia"), "formula": metrics(ver, "formula")},
        # Порівняння на однакових днях: там, де модель уже мала на чому вчитися
        "model_compare": {"n": len(scored), "period": [scored[0]["date"], scored[-1]["date"]] if scored else None,
                          "inertia": metrics(scored, "inertia"), "formula": metrics(scored, "formula"),
                          "model": metrics(scored, "model"), "weights": last_w},
        "model_version": model.MODEL_VERSION,
        "days": days,
    }
    result["horizon"] = hres
    # Прогноз графіків (src/forecast/sched.py): ті самі вечори, мороз і сезон — з hall
    skeep: dict = {}
    result["sched"] = sched.run(conn, hall, keep=skeep)
    if keep_model is not None:
        keep_model["horizon"] = hkeep
        keep_model["sched"] = skeep
        keep_model["ab_inputs"] = (outcomes, hall)  # для A/B-тесту зовнішніх факторів
    if keep_model is not None and days:
        sts = sum(1 for y in days if y["start"])
        if len(days) >= MIN_TRAIN and sts >= 2:
            final = logreg.Model().fit([feats[y["date"]] for y in days], [y["actual"] for y in days])
            keep_model["model"] = final
            keep_model["boot"] = bootstrap([feats[y["date"]] for y in days], [y["actual"] for y in days])
            quiet = [y for y in days if not y["inertia"]]
            loud = [y for y in days if y["inertia"]]
            keep_model["trained_on"] = {"days": len(days), "events": sum(y["actual"] for y in days),
                                        # як часто екстрені завтра, якщо сьогодні їх не було / були
                                        "after_quiet": [sum(y["actual"] for y in quiet), len(quiet)],
                                        "after_emergency": [sum(y["actual"] for y in loud), len(loud)],
                                        "starts": sts, "until": days[-1]["date"], "weights": final.weights()}
    return result


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with db.connect() as conn:
        r = run(conn)
    print(f"Бектест: {r['n']} днів, {r.get('period')}")
    print(f"{'':12}{'recall':>8}{'precision':>11}{'Brier':>8}{'хибні':>7}{'початки':>10}")
    print("усі дні (з попередніми мітками Укренерго):")
    for k in ("inertia", "formula"):
        m = r.get(k) or {}
        if not m:
            continue
        print(f"{k:12}{str(m['recall']):>8}{str(m['precision']):>11}{str(m['brier']):>8}"
              f"{m['false_alarms']:>7}{m['starts_caught']:>6}/{m['starts']}")
    v = r.get("verified") or {}
    print(f"лише перевірені: {v.get('n')} днів")
    for k in ("inertia", "formula"):
        m = v.get(k) or {}
        if m:
            print(f"{k:12}{str(m['recall']):>8}{str(m['precision']):>11}{str(m['brier']):>8}"
                  f"{m['false_alarms']:>7}{m['starts_caught']:>6}/{m['starts']}")
    mc = r.get("model_compare") or {}
    print(f"навчена модель проти інших, {mc.get('n')} днів {mc.get('period')}:")
    for k in ("inertia", "formula", "model"):
        m = mc.get(k) or {}
        if m:
            print(f"{k:12}{str(m['recall']):>8}{str(m['precision']):>11}{str(m['brier']):>8}"
                  f"{m['false_alarms']:>7}{m['starts_caught']:>6}/{m['starts']}")
    print("ваги:", mc.get("weights"))
    print("тиждень наперед (Brier модель / кліматологія / інерція, skill):")
    for k, h in (r.get("horizon") or {}).get("horizons", {}).items():
        print(f"  h={k:5} n={h['n']:4} подій={h['events']:3} {h['brier']} / {h['brier_clim']} / {h['brier_inertia']}"
              f"  skill={h['skill']}  вчасно={h['caught']} хибних={h['false_alarms']}")
    (config.DATA_DIR / "backtest.json").write_text(
        json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
