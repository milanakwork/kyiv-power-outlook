"""Збирає статичний сайт: копіює site/ і кладе поруч data.json з прогнозом.

    python -m src.build_site --out _site          # лише зібрати
    python -m src.build_site --out _site --save   # і записати прогноз у базу (так робить CI)

Сайт не має сервера: GitHub Actions запускає цей скрипт після кожного збору,
а GitHub Pages просто віддає готові файли.
"""
from __future__ import annotations

import argparse
import json
import os
import logging
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from src import calendar_feed, config, db
from src.collectors.common import iso, utc_now
from src.collectors import osm_places
from src.collectors import places as places_mod
from src.forecast import backtest, horizon, model, regime, trend
from src.forecast import sched as sched_fc
from src.processing import news as news_mod
from src.prerender import prerender

log = logging.getLogger("build_site")
SITE_SRC = config.ROOT / "site"


def group_key(name: str) -> tuple[int, int]:
    a, _, b = name.partition(".")
    return int(a), int(b or 0)


def _day_versions(payload: dict) -> dict:
    """{група: {дата: кортеж відключень}} — лише дні з чинним графіком."""
    out: dict = {}
    for name, g in payload.items():
        if not isinstance(g, dict):
            continue
        for d in (g.get("today") or {}, g.get("tomorrow") or {}):
            if d.get("date") and d.get("status") == trend.APPLIES:
                out.setdefault(name, {})[d["date"][:10]] = tuple(
                    (s["start"], s["end"]) for s in d.get("slots") or [] if s.get("type") == "Definite")
    return out


def group_changes(conn, until: str | None = None, hours: int = 48) -> dict:
    """Скільки разів YASNO змінювало графік кожної групи на кожну дату після першої публікації.

    Опитування: довіра до графіка — 2,9 з 5, бо його змінюють. Загальний лічильник у «Чому так»
    рахує будь-які зміни файла YASNO (зокрема появу графіка на завтра), а тут — лише зміни
    відключень конкретної групи на конкретний день. Перша поява дня — не зміна.
    {група: {дата: n}}; знімки за останні `hours` год до `until` (за замовчуванням — останній)."""
    last = until or (conn.execute("SELECT MAX(ts_fetched) FROM schedule_snapshots").fetchone()[0])
    if not last:
        return {}
    since = (datetime.fromisoformat(last.replace("Z", "+00:00")) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = conn.execute("SELECT raw_path FROM schedule_snapshots WHERE changed = 1 AND ts_fetched >= ? AND ts_fetched <= ?"
                        " ORDER BY ts_fetched", (since, last)).fetchall()
    seen: dict = {}
    out: dict = {}
    for (raw,) in rows:
        path = config.DATA_DIR / raw
        if not path.exists():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        for name, days in _day_versions(payload).items():
            for date, ver in days.items():
                prev = seen.setdefault(name, {}).get(date)
                if prev is not None and prev != ver:
                    out.setdefault(name, {})[date] = out.get(name, {}).get(date, 0) + 1
                seen[name][date] = ver
    return out


def schedules(conn) -> dict:
    """Графік кожної групи з останнього знімка YASNO: завтра, якщо вже
    опубліковано, інакше сьогодні (сайт про це пише)."""
    row = conn.execute(
        "SELECT raw_path, ts_fetched FROM schedule_snapshots ORDER BY ts_fetched DESC LIMIT 1"
    ).fetchone()
    if not row:
        return {"groups": [], "fetched_at": None}
    path = config.DATA_DIR / row["raw_path"]
    if not path.exists():
        log.warning("немає сирого файла %s", path)
        return {"groups": [], "fetched_at": row["ts_fetched"]}
    payload = json.loads(path.read_text(encoding="utf-8"))
    groups = []
    changes = group_changes(conn)
    for name in sorted((k for k in payload if isinstance(payload[k], dict)), key=group_key):
        g = payload[name]
        tomorrow = g.get("tomorrow") or {}
        today = g.get("today") or {}
        use, which = (tomorrow, "tomorrow") if tomorrow.get("slots") else (today, "today")
        groups.append({
            "name": name,
            "day": which,
            "date": (use.get("date") or "")[:10],
            "status": use.get("status"),
            "tomorrow_status": tomorrow.get("status"),
            "off": [[s["start"], s["end"]] for s in use.get("slots", []) if s.get("type") == "Definite"],
            # Обидва дні за датою — для блока «Зараз» (відлік переходить через північ).
            # День без чинного графіка сюди не потрапляє: «немає графіка» ≠ «немає відключень».
            "days": {d["date"][:10]: [[s["start"], s["end"]] for s in d.get("slots") or [] if s.get("type") == "Definite"]
                     for d in (today, tomorrow) if d.get("date") and d.get("status") == trend.APPLIES},
            # Скільки разів графік цієї групи на дату змінювали після публікації — для «Зараз».
            "changes": changes.get(name, {}),
        })
    return {"groups": groups, "fetched_at": row["ts_fetched"]}


def dedupe(extra: list[dict], official: list[dict], metres: float = 40) -> list[dict]:
    """Прибирає місця з OpenStreetMap, що стоять ближче ніж `metres` до офіційного
    пункту незламності: це, найпевніше, той самий заклад, і він уже на карті."""
    cell = 0.001  # ~110 м по широті: сітка, щоб не порівнювати кожен з кожним
    grid: dict[tuple, list] = {}
    for p in official:
        grid.setdefault((round(p["lat"] / cell), round(p["lon"] / cell)), []).append(p)
    keep = []
    for e in extra:
        ci, cj = round(e["lat"] / cell), round(e["lon"] / cell)
        near = (p for di in (-1, 0, 1) for dj in (-1, 0, 1) for p in grid.get((ci + di, cj + dj), []))
        if not any(((p["lat"] - e["lat"]) * 111_000) ** 2 + ((p["lon"] - e["lon"]) * 71_000) ** 2 < metres ** 2
                   for p in near):
            keep.append(e)
    return keep


def _bot_username() -> str | None:
    p = config.DATA_DIR / "bot" / "public.json"
    try:
        name = json.loads(p.read_text(encoding="utf-8")).get("username") if p.exists() else None
    except (OSError, ValueError):
        name = None
    # Ім'я бота публічне й не змінюється — блок на сайті не має зникати через збій одного запуску
    return name or os.getenv("BOT_USERNAME", "kyiv_power_bot")


def build(out: Path, save: bool) -> dict:
    now = utc_now()
    today = now.astimezone(model.KYIV).date()
    with db.connect() as conn:
        model.update_outcomes(conn, today)
        # Спершу бектест: він же навчає модель на всій відомій історії для живого прогнозу
        trained: dict = {}
        bt = backtest.run(conn, keep_model=trained)
        fc = model.make_forecast(conn, now, trained=trained)
        week = horizon.outlook(conn, now, trained.get("horizon") or {}, bt.get("horizon"))
        if week and week["days"] and week["days"][0]["h"] == 1:
            # Завтра — той самий головний прогноз, що й угорі сторінки (одне число на день)
            week["days"][0].update({"p": fc["probability"], "interval": fc.get("interval"), "level": fc["level"],
                                    "main": True})
        sched_w = sched_fc.outlook(conn, now, trained.get("sched") or {}, bt.get("sched"))
        if save:
            model.save_forecast(conn, fc, now)
        last_ok = conn.execute("SELECT MAX(ts_fetched) FROM fetch_log WHERE ok = 1").fetchone()[0]
        sirens_last = conn.execute("SELECT MAX(started_at) FROM sirens").fetchone()[0]
        data = {
            "generated_at": iso(now),
            "updated_at": last_ok,
            "next_update_at": iso(now + timedelta(minutes=10)),
            "forecast": fc,
            "weather": {"t_min": fc["signals"]["t_min"], "t_max": fc["signals"]["t_max"]},
            "schedule": schedules(conn),
            "track": model.track_record(conn, today),
            "backtest": bt,
            # «чи триватимуть» чи «чи почнеться нова хвиля» — і точність кожного (src/forecast/regime.py)
            "regime": regime.build(bt.get("days") or [], fc),
            "week": week,
            # чи будуть графіки відключень (src/forecast/sched.py)
            "sched": sched_w,
            # «стане краще чи гірше» — для сповіщень у дзвіночку
            "trend": trend.build(conn, now, fc),
            "news": news_mod.latest(conn, now),
            # ім'я Telegram-бота пише src/bot/run.py після першого запуску з токеном
            "bot": _bot_username(),
            # посередник адресного пошуку (worker/address-proxy.js); без нього поле пошуку сховане
            "address_api": os.getenv("ADDRESS_API") or None,
            "sources": {"sirens_last": sirens_last},
        }
        places = places_mod.load(conn)
        places_at = conn.execute("SELECT MAX(fetched_at) FROM places").fetchone()[0]
        extra = dedupe(osm_places.load(conn), places)
        extra_at = conn.execute("SELECT MAX(fetched_at) FROM osm_places").fetchone()[0]
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(SITE_SRC, out)
    # Позначка версії в адресах скриптів і стилів: після оновлення браузер
    # не бере старі app.js / map.js зі свого кешу (Pages кешує файли на 10 хв).
    import hashlib
    ver = hashlib.sha1(b"".join((SITE_SRC / f).read_bytes() for f in ("app.js", "map.js", "style.css"))).hexdigest()[:8]
    page = (out / "index.html").read_text(encoding="utf-8")
    for f in ("style.css", "app.js", "map.js"):
        page = page.replace(f'"{f}"', f'"{f}?v={ver}"')
    page = prerender(page, data)   # головне — одразу в HTML, для тих, хто без скриптів
    (out / "index.html").write_text(page, encoding="utf-8")
    data["site_version"] = ver   # сторінка порівнює з власною й перезавантажується, коли вийшла нова версія
    payload = json.dumps(data, ensure_ascii=False, indent=1)
    (out / "data.json").write_text(payload, encoding="utf-8")
    # Та сама копія як скрипт: сторінка працює, навіть якщо відкрити файл з диска.
    (out / "data.js").write_text(f"window.KPO_DATA = {payload};\n", encoding="utf-8")
    # Карта — окремим файлом: її завантажують лише ті, хто відкрив карту.
    source_updated = max((p["edited"] for p in places if p.get("edited")), default=None)
    pl = json.dumps({"fetched_at": places_at, "source_updated": source_updated, "places": places,
                     "osm_fetched_at": extra_at,
                     # компактно: [lat, lon, назва, тип, kind, адреса, години]
                     "osm": [[p["lat"], p["lon"], p["name"], p["type"], p["kind"], p["address"], p["hours"]]
                             for p in extra]},
                    ensure_ascii=False, separators=(",", ":"))
    (out / "places.json").write_text(pl, encoding="utf-8")
    # Графік кожної групи як календар: підписка в Google чи Apple Календарі (src/calendar_feed.py)
    (out / "cal").mkdir(exist_ok=True)
    for g in data["schedule"]["groups"]:
        (out / "cal" / f"{calendar_feed.slug(g['name'])}.ics").write_bytes(
            calendar_feed.ics(g["name"], g["days"], now).encode("utf-8"))
    (out / "places.js").write_text(f"window.KPO_PLACES = {pl};\n", encoding="utf-8")
    log.info("сайт: %s, прогноз %s %.0f%% на %s", out, fc["level"], fc["probability"] * 100,
             fc["target_date"])
    return data


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=config.ROOT / "_site")
    ap.add_argument("--save", action="store_true", help="записати прогноз у таблицю forecasts")
    args = ap.parse_args()
    build(args.out, args.save)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
