"""Перевірка опублікованого сайту: чи правда все працює і чи числа мають сенс.

Запускається в CI після кожної публікації (job `verify`) і вручну:
    python -m src.check_live                          # живий сайт
    python -m src.check_live --base _site             # локальна збірка

Перевіряє не «чи відкривається сторінка», а інваріанти, які мають виконуватися
завжди: імовірності в [0, 1], прогноз усередині свого інтервалу, 7 днів поспіль
без пропусків, рівень ризику відповідає відсотку, дані свіжі, статичні файли на
місці. Порушення будь-якого → код виходу 1 і червоний запуск в Actions.
Лише стандартна бібліотека — без встановлення залежностей.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

LIVE = "https://milanakwork.github.io/kyiv-power-outlook/"
MAX_AGE_MIN = 40  # збір кожні 10 хв; 40 хв без нових даних — уже збій


def _get(base: str, name: str) -> bytes:
    if base.startswith("http"):
        req = urllib.request.Request(base + name + ("&" if "?" in name else "?") + f"x={datetime.now().timestamp()}",
                                     headers={"User-Agent": "kyiv-power-outlook-check", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read()
    return (Path(base) / name).read_bytes()


def level_of(p: float) -> str:
    return "low" if p < 0.25 else "medium" if p < 0.60 else "high"


def check(base: str, now: datetime | None = None, max_age_min: int = MAX_AGE_MIN) -> list[str]:
    now = now or datetime.now(timezone.utc)
    errs: list[str] = []

    def need(cond, msg):
        if not cond:
            errs.append(msg)

    html = _get(base, "index.html" if not base.startswith("http") else "").decode("utf-8")
    for marker in ('id="intro"', 'id="week"', 'id="forecast"', 'id="charge"', 'id="accuracy"', 'id="about"', "app.js", "map.js"):
        need(marker in html, f"index.html: немає {marker}")

    d = json.loads(_get(base, "data.json"))
    gen = datetime.fromisoformat(d["generated_at"].replace("Z", "+00:00"))
    age = (now - gen).total_seconds() / 60
    need(age <= max_age_min, f"дані застарілі: зібрано {age:.0f} хв тому (межа {max_age_min})")

    # Розділ 10 плану: жодних назв об'єктів енергетики чи адрес у текстах, що бачать люди
    from src.processing.news import NAMED

    def texts(x, key=""):
        if isinstance(x, dict):
            for k, v in x.items():
                yield from texts(v, k)
        elif isinstance(x, list):
            for v in x:
                yield from texts(v, key)
        elif isinstance(x, str) and key in ("quote", "detail", "summary", "title", "text"):
            yield x
    for t in texts({k: v for k, v in d.items() if k not in ("backtest", "schedule")}):
        need(not NAMED.search(t), f"назва об'єкта чи адреса в тексті сайту: «{t[:80]}»")
    need(all("quote" not in n for n in d.get("news", [])), "news: цитати з медіа не публікуємо")

    f = d["forecast"]
    p = f["probability"]
    need(0 <= p <= 1, f"forecast.probability поза [0,1]: {p}")
    need(f["level"] == level_of(p), f"рівень {f['level']} не відповідає {p:.3f}")
    iv = f.get("interval")
    if iv:
        need(iv[0] <= p + 0.02 and p - 0.02 <= iv[1], f"прогноз {p} поза інтервалом {iv}")  # 0,02 — округлення
    tgt = date.fromisoformat(f["target_date"])
    from zoneinfo import ZoneInfo
    today = gen.astimezone(ZoneInfo("Europe/Kyiv")).date()
    need(tgt in (today + timedelta(days=1), today + timedelta(days=2)), f"target_date {tgt} не «завтра»")
    need(len(f.get("reasons") or []) >= 1, "немає жодної причини прогнозу")

    w = d.get("week")
    need(bool(w and w.get("days")), "немає тижневого прогнозу")
    if w and w.get("days"):
        days = w["days"]
        need(len(days) == 7, f"тиждень: {len(days)} днів замість 7")
        for i, x in enumerate(days):
            need(0 <= x["p"] <= 1, f"тиждень {x['date']}: p поза [0,1]")
            need(x["level"] == level_of(x["p"]), f"тиждень {x['date']}: рівень не відповідає p")
            if x.get("interval"):
                need(x["interval"][0] <= x["p"] + 0.02 and x["p"] - 0.02 <= x["interval"][1],
                     f"тиждень {x['date']}: p поза інтервалом")
            need(x["date"] == (tgt + timedelta(days=i)).isoformat(), f"тиждень: дата {x['date']} не по порядку")
        need(abs(days[0]["p"] - p) < 1e-9, "«завтра» в тижні ≠ головний прогноз")
        wk = w.get("week")
        if wk:
            # P(хоча б один день) ≥ максимуму окремих днів мінус похибка різних моделей
            need(wk["p"] + 0.05 >= max(x["p"] for x in days), "шанс на тиждень менший за найризиковіший день")

    s = d.get("schedule") or {}
    need(bool(s.get("groups")), "немає графіків груп")
    groups = s.get("groups") or []
    # Під час екстрених YASNO не публікує графік (статус EmergencyShutdowns / WaitingForSchedule):
    # тоді днів і нема, а «Зараз» чесно пише «графік не діє». Помилка — лише коли графік мав би бути.
    no_plan = bool(groups) and all(g.get("status") and g["status"] != "ScheduleApplies" for g in groups)
    need(no_plan or any(g.get("days") for g in groups), "немає графіків за датами — блок «Зараз» порожній")
    need(b"icon-512.png" in _get(base, "manifest.webmanifest"), "manifest.webmanifest битий — не встановити на екран")
    need(b"fetch" in _get(base, "sw.js"), "sw.js битий — немає роботи без інтернету")
    bt = d.get("backtest") or {}
    need(bt.get("n", 0) >= 100, f"бектест замалий: {bt.get('n')}")

    pl = _get(base, "places.json")
    need(len(pl) > 100_000, "places.json підозріло малий")
    need(b"<svg" in _get(base, "favicon.svg"), "favicon.svg битий")
    for icon in ("favicon-32.png", "apple-touch-icon.png", "icon-512.png", "icon-maskable-512.png"):
        need(_get(base, icon)[:8] == b"\x89PNG\r\n\x1a\n", f"{icon} битий")
    need('favicon.svg?v=' in html, "index.html: іконка без ?v= (браузери тримають стару в кеші)")
    # Telegram-бот: ім'я в даних і обидва блоки на сторінці
    need(bool(d.get("bot")), "data.json: немає імені Telegram-бота — блок бота зникне")
    need('id="tg-top"' in html, "index.html: немає блоку Telegram-бота")
    # Без JavaScript сторінка має бути змістовною (src/prerender.py), без «зірочок» і порожніх кнопок
    need('id="week" class="card week" hidden' not in html, "index.html: «Тиждень» схований без скриптів")
    need(not re.search(r'<p id="nerd">\s*</p>', html), "index.html: «Для тих, хто любить цифри» порожній")
    need('href="#"' not in html, "index.html: є кнопка, що веде на #")
    need(not re.search(r"<i[ >]", html) and "<text" not in html, "index.html: <i>/<text> — читалки покажуть * чи «z z»")
    return errs


def alert_warning(base: str) -> str | None:
    """Чи відповідає посередник на /alert. Не помилка (є запасний шлях через data.json),
    але без нього тривога на сайті запізнюється до 10 хв — мовчати про це не можна."""
    api = json.loads(_get(base, "data.json")).get("address_api")
    if not api:
        return None
    req = urllib.request.Request(api.rstrip("/") + "/alert", headers={
        "Origin": "https://milanakwork.github.io", "User-Agent": "kyiv-power-outlook-check"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            state = json.load(r).get("state")
        return None if state in ("active", "clear", "unknown") else f"/alert: неочікувана відповідь {state!r}"
    except (OSError, ValueError) as exc:
        return f"/alert не працює ({exc}) — тривога на сайті запізнюється до 10 хв; оновіть воркер (docs/address_search.md)"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=LIVE)
    ap.add_argument("--max-age", type=int, default=MAX_AGE_MIN)
    a = ap.parse_args()
    errs = check(a.base, max_age_min=a.max_age)
    if errs:
        print("ПОМИЛКИ:\n- " + "\n- ".join(errs))
        return 1
    print(f"OK: {a.base} — усі перевірки пройдено")
    if a.base.startswith("http") and (w := alert_warning(a.base)):
        print(f"::warning title=Тривога на сайті::{w}")   # жовта позначка в Actions, запуск лишається зеленим
    return 0


if __name__ == "__main__":
    sys.exit(main())
