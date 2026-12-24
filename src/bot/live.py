"""«Живий» режим бота: відповідає за секунди, а не раз на 10 хв.

Окремий запуск GitHub Actions (.github/workflows/bot.yml) ~9 хв поспіль тримає
довге опитування Telegram (getUpdates з timeout=25): щойно людина пише, запит
повертається, і бот одразу відповідає. Раз на хвилину перевіряє, чи не час
надіслати вечірній прогноз або нагадування. Наприкінці зберігає стан і ставить
наступний запуск — тож бот працює майже безперервно.

Стан (підписники, offset) — у власній гілці `bot-state`, щоб не конфліктувати
зі збором даних, який пише в гілку `data`. Графіки YASNO беремо з бази гілки
`data`, прогноз — з опублікованого data.json.

    python -m src.bot.live --minutes 9 --state state/state.enc
"""
from __future__ import annotations

import argparse
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from src import db
from src.bot import run as bot
from src.bot import state

log = logging.getLogger(__name__)
POLL = 25          # с — довге опитування: Telegram тримає запит, доки не прийде повідомлення
NOTIFY_EVERY = 60  # с — як часто перевіряти розсилку


def forecast() -> dict:
    try:
        return requests.get(bot.SITE + "data.json", timeout=20).json()["forecast"]
    except Exception as exc:  # noqa: BLE001 — без прогнозу бот усе одно відповідає й нагадує
        log.warning("прогноз недоступний: %s", exc)
        return {}


def live(token: str, minutes: float, state_path: Path, clock=time.time, tg=None) -> dict:
    tg = tg or bot.Telegram(token)
    try:
        st = state.load(state_path, token)
    except ValueError as exc:
        log.warning("%s — починаю з порожнього стану", exc)
        state_path.rename(state_path.with_suffix(".enc.bak"))
        st = state.load(state_path, token)
    fc = forecast()
    with db.connect() as conn:
        sched = bot.schedules(conn)
        updated = bot.schedule_time(conn)
    groups = set(sched)
    stats = {"sent": 0, "replies": 0}
    end = clock() + minutes * 60
    last_notify = 0.0

    def deliver(chat, msg):
        try:
            tg.send(chat, msg)
            stats["sent"] += 1
        except RuntimeError as exc:
            if any(k in str(exc) for k in ("blocked", "chat not found", "deactivated")):
                st["subs"].pop(chat, None)
            else:
                log.warning("не надіслано: %s", exc)

    while clock() < end - 5:
        wait = int(max(0, min(POLL, end - clock() - 5)))
        try:
            ups = tg.call("getUpdates", offset=st["offset"], timeout=wait, allowed_updates=["message"])
        except Exception as exc:  # noqa: BLE001 — мережа: коротка пауза й далі
            log.warning("getUpdates: %s", exc)
            time.sleep(3)
            ups = []
        for upd in ups:
            st["offset"] = upd["update_id"] + 1
            m = upd.get("message") or {}
            if (m.get("chat") or {}).get("type") != "private" or "text" not in m:
                continue
            chat = str(m["chat"]["id"])
            now = datetime.now(timezone.utc)
            for msg in bot.handle(m["text"], chat, st, groups, now, fc, sched):
                deliver(chat, msg)
            stats["replies"] += 1
        if clock() - last_notify >= NOTIFY_EVERY:
            for chat, msg in bot.notifications(st, datetime.now(timezone.utc), fc, sched, updated):
                deliver(chat, msg)
            last_notify = clock()
        if ups or stats["sent"]:
            state.save(state_path, st, token)   # зберігаємо одразу: якщо запуск обірветься, нічого не задвоїться
    state.save(state_path, st, token)
    log.info("бот (живий): підписників %d, відповідей на повідомлення %d, надіслано %d",
             len(st["subs"]), stats["replies"], stats["sent"])
    return {"subs": len(st["subs"]), **stats}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=9)
    ap.add_argument("--state", default="state/state.enc")
    a = ap.parse_args()
    tok = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not tok:
        log.info("TELEGRAM_BOT_TOKEN не задано — бот вимкнений")
    else:
        bot.REMIND_MIN = 31   # перевіряємо щохвилини — нагадування рівно за ~30 хв
        live(tok, a.minutes, Path(a.state))
