"""Telegram-бот Kyiv Power Outlook: прогноз увечері й нагадування перед відключенням.

Працює без сервера, у GitHub Actions (живий цикл — src/bot/live.py, .github/workflows/bot.yml):
  1. забирає нові повідомлення (getUpdates) і відповідає на них;
  2. увечері надсилає кожному підписнику прогноз на завтра для його черги
     й «вікна зі світлом»; якщо YASNO потім змінить графік — коротке оновлення;
  3. приблизно за 30 хв до відключення за графіком — нагадування
     (з 22:00 до 07:00 — без звуку).
На повідомлення відповідає за секунди (довге опитування Telegram).

Токен — лише в змінній середовища TELEGRAM_BOT_TOKEN (GitHub Secrets).
Без токена крок нічого не робить. Стан — зашифровано (src/bot/state.py).

    python -m src.bot.run --site _site
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from src import config, db
from src.bot import address, state
from src.processing.windows import duration, light_windows, span

log = logging.getLogger(__name__)
KYIV = ZoneInfo("Europe/Kyiv")
SITE = "https://milanakwork.github.io/kyiv-power-outlook/"
STATE_PATH = config.DATA_DIR / "bot" / "state.enc"
PUBLIC_PATH = config.DATA_DIR / "bot" / "public.json"   # лише ім'я бота — для посилання на сайті
GROUP_RE = re.compile(r"^\s*(?:черга|група)?\s*(\d{1,2})[.,](\d)\s*$", re.I)
CHANGE_GAP_MIN = 10   # сповіщення «графік змінили» — не частіше, ніж раз на 10 хв для однієї людини
REMIND_MIN = 40   # нагадуємо, коли до відключення ≤ 40 хв (запуски кожні ~10 хв → у середньому за ~30)
LEVEL = {"low": "низький", "medium": "середній", "high": "високий"}
WEEKDAY = ["понеділок", "вівторок", "середа", "четвер", "пʼятниця", "субота", "неділя"]
MONTH = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня", "вересня",
         "жовтня", "листопада", "грудня"]


# ---------- дані ----------

def schedules(conn: sqlite3.Connection) -> dict[str, dict[str, list[list[int]]]]:
    """{група: {дата: [[початок, кінець], …]}} — сьогодні й завтра з останнього знімка YASNO."""
    row = conn.execute("SELECT raw_path FROM schedule_snapshots ORDER BY ts_fetched DESC LIMIT 1").fetchone()
    if not row or not (config.DATA_DIR / row[0]).exists():
        return {}
    payload = json.loads((config.DATA_DIR / row[0]).read_text(encoding="utf-8"))
    out: dict = {}
    for name, g in payload.items():
        if not isinstance(g, dict):
            continue
        for day in ("today", "tomorrow"):
            d = g.get(day) or {}
            if d.get("date") and d.get("status") == "ScheduleApplies":
                out.setdefault(name, {})[d["date"][:10]] = [[s["start"], s["end"]] for s in d.get("slots", [])
                                                           if s.get("type") == "Definite"]
    return out


def schedule_time(conn: sqlite3.Connection) -> datetime | None:
    """Коли YASNO востаннє змінило графіки — час знімка зі зміною. Для «Оновлено о …» у сповіщенні
    про зміну: людині важливо, коли змінилися дані, а не коли бот це помітив."""
    try:   # підпис часу не критичний: без бази — «Оновлено о» покаже час перевірки
        row = conn.execute("SELECT MAX(ts_fetched) FROM schedule_snapshots WHERE changed = 1").fetchone()
        return datetime.fromisoformat(row[0].replace("Z", "+00:00")) if row and row[0] else None
    except (AttributeError, ValueError, sqlite3.Error):
        return None


def day_name(d: date) -> str:
    return f"{WEEKDAY[d.weekday()]}, {d.day} {MONTH[d.month - 1]}"


def hm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}" if m < 1440 else "24:00"


def off_text(off: list[list[int]]) -> str:
    return ", ".join(f"{hm(a)}–{hm(b)}" for a, b in off) if off else "немає"


# ---------- тексти ----------

def day_message(group: str, target: str, off: list[list[int]] | None, fc: dict, head: str,
                after: int | None = None) -> str:
    """after — хвилина доби «зараз» для сьогоднішнього дня: радимо лише вікна попереду."""
    d = date.fromisoformat(target)
    lines = [f"<b>{head}, {day_name(d)}</b> · черга {group}", ""]
    if off is None:
        lines.append("YASNO ще не опублікувало графік на цей день — надішлю, щойно з'явиться.")
    elif not off:
        lines.append("За графіком відключень немає — світло весь день.")
    else:
        total = sum(b - a for a, b in off)
        lines.append(f"Без світла за графіком: {off_text(off)} (разом {duration(total)})")
        w = [[max(a, after or 0), b] for a, b in light_windows(off) if after is None or b > after]
        later = [x for x in w if after is not None and x[0] > after]   # вікна світла, що ще почнуться
        w = [x for x in w if x[1] - x[0] >= 30]
        best = max(w, key=lambda x: x[1] - x[0]) if w else None
        if after is not None and not (best and best[0] == after):   # що зараз — як на сайті
            cur = next((b for a, b in off if a <= after < b), None)
            nxt = next((a for a, b in off if a > after), None)
            lines.append(f"Зараз світла немає — до <b>{'опівночі' if cur == 1440 else hm(cur)}</b>." if cur is not None else
                         f"Зараз світло є — до <b>{hm(nxt)}</b>." if nxt is not None else "Зараз світло є — до кінця доби.")
        if best:
            what = "Світло зараз" if after is not None and best[0] == after else "Найдовше світло" + (" далі" if after is not None else "")
            lines.append(f"{what}: <b>{span(best)}</b> ({duration(best[1] - best[0])}) — час для прання, готування й зарядки")
        elif after is not None:
            lines.append("Інших вікон зі світлом сьогодні вже не буде." if not later else
                         "Довгих вікон зі світлом за графіком сьогодні вже не буде.")
    if fc and fc.get("target_date") == target:
        lvl = fc["level"]
        lines += ["", f"Ризик відключень понад графік: <b>{LEVEL[lvl]}</b> (≈{round(fc['probability'] * 100)}%)"]
        if lvl != "low":
            lines.append("⚠️ Можливі відключення й поза графіком — зарядіть усе з вечора.")
    lines += ["", f'<a href="{SITE}">Прогноз і карта пунктів незламності</a> · неофіційний прогноз']
    return "\n".join(lines)


WELCOME = ("Привіт! Я допомагаю планувати день під відключення світла в Києві:\n"
           "• увечері — графік вашої черги на завтра й вікна зі світлом;\n"
           "• наш прогноз, чи вимикатимуть понад графік;\n"
           "• нагадування приблизно за 30 хв до відключення.\n\n"
           "Надішліть <b>номер черги</b> (наприклад, <code>3.2</code>) або <b>адресу</b> "
           "(наприклад, <code>Хрещатик 1</code>) — я знайду чергу за даними YASNO.\n\n"
           "Адресу не зберігаю — лише номер черги. Неофіційний прогноз.")
HELP = ("<b>Що я вмію</b>\n"
        "• Надішліть номер черги (<code>3.2</code>) або адресу (<code>Хрещатик 1</code>) — підпишу на сповіщення.\n"
        "• Щоб змінити чергу, просто надішліть нову.\n\n"
        "/status — графік і прогноз зараз\n"
        "/important — лише важливе: зміни графіка, ризик від середнього й нагадування\n"
        "/all — усі повідомлення, зокрема щовечірній графік\n"
        "/changes_off — не писати про зміни графіка · /changes_on — знову писати\n"
        "/help — ця довідка\n"
        "/stop — відписатися від сповіщень\n\n"
        f'<a href="{SITE}">Сайт</a>: прогноз на тиждень, карта пунктів незламності, точність прогнозу.')


# ---------- обробка повідомлень ----------

def handle(text: str, chat: str, st: dict, groups: set[str], now: datetime, fc: dict, sched: dict,
           lookup=address.lookup) -> list[dict]:
    """Відповіді на одне повідомлення. Повертає список {'text', 'keyboard'?}."""
    t = (text or "").strip()
    subs = st["subs"]
    # Кнопка з сайту: t.me/<бот>?start=g3_2 → одразу підписка на чергу 3.2
    deep = re.match(r"^/start\s+g(\d{1,2})_(\d)$", t)
    if deep and (not groups or f"{int(deep.group(1))}.{deep.group(2)}" in groups):
        return [{"text": WELCOME.split("\n\n")[0]}] + subscribe(chat, f"{int(deep.group(1))}.{deep.group(2)}", st, now, fc, sched)
    if t.startswith("/help"):
        return [{"text": HELP}]
    if t.startswith("/start"):
        sub = subs.get(chat)
        if sub:   # уже підписані — нагадуємо чергу, а не вітаємось наново
            return [{"text": f"Ви підписані на <b>чергу {sub['group']}</b>. Щоб змінити — надішліть нову чергу чи адресу.\n\n"
                             "/status — графік і прогноз зараз · /help — що я вмію"}]
        return [{"text": WELCOME}]
    if t.startswith("/stop"):
        subs.pop(chat, None)
        return [{"text": "Готово, більше нічого не надсилатиму. Повернутися — /start.", "remove_keyboard": True}]
    # Опитування: 13 з 40 хочуть прогноз «лише перед важливими справами». Режим «лише важливе»
    # прибирає щовечірній графік, коли ризик низький; зміни графіка й нагадування лишаються.
    if t.startswith("/important") or t.casefold() == "лише важливе":
        sub = subs.get(chat)
        if not sub:
            return [{"text": "Спершу надішліть номер черги або адресу."}]
        sub["mode"] = "important"
        return [{"text": "Готово: <b>лише важливе</b>.\n"
                         "• Якщо графік вашої черги змінять — напишу одразу.\n"
                         "• Увечері — лише коли ризик відключень понад графік середній чи високий.\n"
                         "• Нагадування за 30 хв до відключення — як і раніше.\n\n"
                         "Повернути щовечірній графік — /all.", "remove_keyboard": True}]
    if t.startswith("/all") or t.casefold() == "усе":
        sub = subs.get(chat)
        if not sub:
            return [{"text": "Спершу надішліть номер черги або адресу."}]
        sub.pop("mode", None)
        return [{"text": "Готово: надсилатиму все — графік щовечора, зміни й нагадування.\n"
                         "Забагато? /important — лише важливе.", "remove_keyboard": True}]
    if t.startswith("/changes_off") or t.startswith("/changes_on"):
        sub = subs.get(chat)
        if not sub:
            return [{"text": "Спершу надішліть номер черги або адресу."}]
        if t.startswith("/changes_off"):
            sub["changes"] = "off"
            return [{"text": "Готово: про зміни графіка більше не писатиму. Вечірній графік і нагадування за 30 хв — як і раніше.\n"
                             "Увімкнути знову — /changes_on."}]
        sub.pop("changes", None)
        return [{"text": f"Готово: якщо графік черги {sub['group']} змінять, напишу одразу — лише змінені години. Вимкнути — /changes_off."}]
    if t.startswith("/status"):
        sub = subs.get(chat)
        if not sub:
            return [{"text": "Спершу надішліть номер черги або адресу."}]
        return status(sub["group"], now, fc, sched)
    m = GROUP_RE.match(t)
    if m:
        g = f"{int(m.group(1))}.{m.group(2)}"
        if groups and g not in groups:
            return [{"text": f"Черги {g} у Києві немає. Перевірте номер або надішліть адресу."}]
        return subscribe(chat, g, st, now, fc, sched)
    if t.startswith("/"):
        return [{"text": "Не знаю такої команди. /help — що я вмію."}]
    try:
        r = lookup(t)
    except requests.RequestException:
        return [{"text": "Адресний пошук YASNO зараз не відповідає. Спробуйте пізніше або надішліть номер черги."}]
    if r.get("group"):
        return subscribe(chat, r["group"], st, now, fc, sched, found=r.get("address"))
    if r.get("choices"):
        return [{"text": "Уточніть адресу — оберіть зі списку. Якщо вашої вулиці немає, її могли перейменувати: "
                         "спробуйте нову назву або надішліть номер черги.", "keyboard": r["choices"]}]
    msg = {"format": "Надішліть вулицю й номер будинку, наприклад: <code>Хрещатик 1</code>. Або номер черги: <code>3.2</code>.",
           "street": "Не знайшов такої вулиці в Києві. Її могли перейменувати — спробуйте нову назву або надішліть номер черги.",
           "house": "Не знайшов такого будинку на цій вулиці. Перевірте номер або надішліть номер черги.",
           "group": "YASNO не повертає черги для цієї адреси. Надішліть номер черги — його видно на yasno.ua."}
    return [{"text": msg.get(r.get("error"), msg["format"])}]


def subscribe(chat: str, g: str, st: dict, now: datetime, fc: dict, sched: dict, found: str | None = None) -> list[dict]:
    target = (fc or {}).get("target_date")
    # Прогноз на завтра вже йде у відповіді нижче — увечері не дублюємо його
    # Нижче у відповіді — сьогодні й завтра: запам'ятовуємо, що людина бачила, щоб не дублювати
    # і щоб надіслати графік, щойно YASNO його опублікує чи змінить
    today = now.astimezone(KYIV).date().isoformat()
    sent = {"days": {today: digest(sched.get(g, {}).get(today))}, "seen": {}}
    if target and target != today:
        sent["days"][target] = digest(sched.get(g, {}).get(target))
    for d in sent["days"]:
        if sched.get(g, {}).get(d) is not None:
            sent["seen"][d] = sched[g][d]
    prev = st["subs"].get(chat) or {}
    mode = prev.get("mode")   # нова черга не скидає обраний режим і вимкнені сповіщення про зміни
    st["subs"][chat] = {"group": g, "since": now.isoformat(timespec="minutes"), "sent": sent, **({"mode": mode} if mode else {}),
                        **({"changes": "off"} if prev.get("changes") == "off" else {})}
    head = (f"За адресою {found} — <b>черга {g}</b>.\n" if found else f"Черга <b>{g}</b> збережена.\n")
    what = ("Режим «лише важливе»: зміни графіка, ризик від середнього й нагадування.\n/all — усі повідомлення"
            if mode == "important" else
            "Надсилатиму прогноз увечері й нагадування перед відключеннями.\nЗабагато повідомлень? /important — лише важливе")
    return [{"text": head + what + "\n/status — зараз · /help — що я вмію · /stop — відписатися",
             "remove_keyboard": True}] + status(g, now, fc, sched)


def status(g: str, now: datetime, fc: dict, sched: dict) -> list[dict]:
    loc = now.astimezone(KYIV)
    today, target = loc.date().isoformat(), (fc or {}).get("target_date")
    out = [{"text": day_message(g, today, sched.get(g, {}).get(today), {}, "Сьогодні", after=loc.hour * 60 + loc.minute)}]
    if target and target != today:
        out.append({"text": day_message(g, target, sched.get(g, {}).get(target), fc, "Завтра")})
    return out


# ---------- розсилка ----------

def outages(days: dict[str, list[list[int]]]) -> list[tuple[datetime, datetime]]:
    """Відключення як моменти часу; те, що переходить через північ, — одне ціле."""
    spans = []
    for d in sorted(days):
        base = datetime.fromisoformat(d).replace(tzinfo=KYIV)
        spans += [(base + timedelta(minutes=a), base + timedelta(minutes=b)) for a, b in days[d]]
    merged: list[list[datetime]] = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def digest(off) -> str:
    return hashlib.sha1(json.dumps(off).encode()).hexdigest()[:10]


def schedule_diff(old: list[list[int]], new: list[list[int]]) -> list[tuple[int, int, bool, bool]]:
    """Що змінилося між двома графіками дня: [(початок, кінець, було_без_світла, стало_без_світла)].
    Лише відрізки, де стан різний; сусідні з однаковою зміною зливаються. Хвилини від півночі."""
    def off_at(spans, m):
        return any(a <= m < b for a, b in spans)
    cuts = sorted({0, 1440, *(x for a, b in old for x in (a, b)), *(x for a, b in new for x in (a, b))})
    out: list[list] = []
    for a, b in zip(cuts, cuts[1:]):
        was, now_ = off_at(old, a), off_at(new, a)
        if was == now_:
            continue
        if out and out[-1][1] == a and out[-1][2] == was and out[-1][3] == now_:
            out[-1][1] = b
        else:
            out.append([a, b, was, now_])
    return [tuple(x) for x in out]


def change_message(g: str, parts: list[tuple[str, list | None, list, str]], now: datetime) -> str:
    """Одне повідомлення про зміну графіка: для кожного дня — лише години, що змінилися.
    parts: [(дата, старий графік або None, новий графік, «Сьогодні»/«Завтра»)]."""
    state_ = lambda off: "без світла" if off else "світло є"
    lines = [f"<b>Графік групи {g} змінили</b>"]
    for day, old, new, label in parts:
        lines += ["", f"<b>{label}, {day_name(date.fromisoformat(day))}</b>"]
        if old is None:   # старий стан бота без збереженого графіка: різниці не знаємо — показуємо новий
            lines.append(f"Тепер без світла: {off_text(new)}")
            continue
        diff = schedule_diff(old, new)
        if not diff:
            lines.append("Години ті самі.")
        for a, b, was, now_ in diff:
            lines.append(f"• {hm(a)}–{hm(b)}: було {state_(was)} → стало <b>{state_(now_)}</b>")
    lines += ["", f"Оновлено о {now.astimezone(KYIV):%H:%M}. /status — увесь графік · /changes_off — вимкнути ці сповіщення"]
    return "\n".join(lines)


def notifications(st: dict, now: datetime, fc: dict, sched: dict,
                  updated: datetime | None = None) -> list[tuple[str, dict]]:
    """updated — коли YASNO змінило графіки (schedule_time); без нього «Оновлено о» — час перевірки."""
    loc = now.astimezone(KYIV)
    target = (fc or {}).get("target_date")
    out = []
    today = loc.date().isoformat()
    night = loc.hour >= 22 or loc.hour < 7   # тихі години: без звуку
    calm = (fc or {}).get("level", "low") == "low"
    for chat, sub in st["subs"].items():
        g, sent = sub["group"], sub.setdefault("sent", {})
        # «Лише важливе»: графік, який просто з'явився, при низькому ризику не надсилаємо — лише
        # запам'ятовуємо, щоб помітити його ЗМІНУ. Зміни, ризик від середнього й нагадування — завжди.
        imp = sub.get("mode") == "important"
        days = sched.get(g, {})
        # told: {дата: відбиток графіка, який людина вже бачила} (digest(None) — «графіка ще немає,
        # надішлю, щойно з'явиться»). Старий формат стану — лише evening/evening_hash для завтра.
        told = sent.setdefault("days", {})
        # seen: {дата: графік, який людина бачила} — щоб показати «було → стало», а не весь день
        seen = sent.setdefault("seen", {})
        changed: list[tuple[str, list, str]] = []   # (дата, новий графік, підпис) — зміни цього запуску

        def remember(day, off):
            told[day] = digest(off)
            if off is not None:
                seen[day] = off
        if sent.get("evening") and sent.get("evening_hash") and sent["evening"] not in told:
            told[sent["evening"]] = sent["evening_hash"]
        # 1) Вечірній прогноз на завтра (з 12:00): щойно є графік, або о 21:00 — без нього
        if target and target > today and loc.hour >= 12:
            off = days.get(target)
            if imp and calm:
                if off is not None and (target not in told or told[target] == digest(None)):
                    remember(target, off)                             # з'явився — мовчки запам'ятовуємо
                elif target in told and off is not None and told[target] != digest(off):
                    changed.append((target, off, "Завтра"))
            elif target not in told and (off is not None or loc.hour >= 21):
                out.append((chat, {"text": day_message(g, target, off, fc, "Завтра"), "silent": night}))
                remember(target, off)
                sent["risk"] = target
            elif target in told and off is not None and told[target] != digest(off):
                if told[target] == digest(None):   # графік з'явився після вечірнього повідомлення без нього
                    out.append((chat, {"text": day_message(g, target, off, fc, "Завтра"), "silent": night}))
                    remember(target, off)
                else:                              # YASNO змінило графік
                    changed.append((target, off, "Завтра"))
                sent["risk"] = target
            elif imp and sent.get("risk") != target and target in told:
                # ризик піднявся вже після того, як графік мовчки запам'ятали
                out.append((chat, {"text": day_message(g, target, off, fc, "Ризик зріс · завтра"), "silent": night}))
                sent["risk"] = target
        # 2) Сьогодні: YASNO часто публікує графік уже після опівночі. Обіцяли «надішлю, щойно
        #    з'явиться» — надсилаємо й тоді, коли «завтра» вже стало «сьогодні»; так само — зміни.
        off = days.get(today)
        if imp and today in told and told[today] == digest(None) and off is not None and not (
                (fc or {}).get("target_date") == today and not calm):
            remember(today, off)                                      # з'явився після півночі — мовчки
        if today in told and off is not None and told[today] != digest(off):
            if told[today] == digest(None):
                out.append((chat, {"text": day_message(g, today, off, fc if (fc or {}).get("target_date") == today else {},
                                                       "Сьогодні", after=loc.hour * 60 + loc.minute), "silent": night}))
                remember(today, off)
            else:
                changed.append((today, off, "Сьогодні"))
        # 3) Графік змінили: одне повідомлення на обидва дні, лише змінені години, не частіше, ніж раз
        #    на CHANGE_GAP_MIN. Поки чекаємо — told не оновлюємо: наступне повідомлення покаже різницю
        #    від того, що людина бачила востаннє, а не від проміжної версії.
        if changed:
            last = sent.get("change_at")
            wait = last and now - datetime.fromisoformat(last) < timedelta(minutes=CHANGE_GAP_MIN)
            if sub.get("changes") == "off":
                for day, off, _ in changed:
                    remember(day, off)                                # вимкнули — лише запам'ятовуємо
            elif not wait:
                parts = [(day, seen.get(day), off, label) for day, off, label in sorted(changed)]
                out.append((chat, {"text": change_message(g, parts, updated or now), "silent": night}))
                for day, off, _ in changed:
                    remember(day, off)
                sent["change_at"] = now.isoformat(timespec="seconds")
        yday = (loc.date() - timedelta(days=1)).isoformat()
        sent["days"] = {d: h for d, h in told.items() if d >= yday}
        sent["seen"] = {d: v for d, v in seen.items() if d >= yday}
        sent.pop("evening", None), sent.pop("evening_hash", None)
        # 2) Нагадування перед відключенням
        reminded = sent.setdefault("remind", [])
        for a, b in outages(days):
            mins = (a - now).total_seconds() / 60
            key = a.isoformat(timespec="minutes")
            if 0 < mins <= REMIND_MIN and key not in reminded:
                quiet = a.hour >= 22 or a.hour < 7   # тихі години: без звуку
                out.append((chat, {"text": f"⏰ О {a:%H:%M} (через {round(mins)} хв) вимкнуть світло за графіком — "
                                           f"до {b:%H:%M}" + (" наступного дня" if b.date() != a.date() else "") +
                                           f". Черга {g}. Встигніть зарядитися.", "silent": quiet}))
                reminded.append(key)
        sent["remind"] = [k for k in reminded if k >= (loc - timedelta(days=2)).isoformat(timespec="minutes")]
    return out


# ---------- Telegram ----------

class Telegram:
    def __init__(self, token: str):
        self.url = f"https://api.telegram.org/bot{token}/"

    def call(self, method: str, **params):
        # Мережа GitHub → Telegram іноді рве з'єднання (бачили «Connection reset by peer»).
        # Повторюємо двічі, щоб нагадування не загубилося через одну секундну помилку.
        for attempt, pause in enumerate((2, 5, None)):
            try:
                r = requests.post(self.url + method, json=params, timeout=30)
                break
            except (requests.ConnectionError, requests.Timeout) as exc:
                if pause is None:
                    raise
                log.warning("%s: %s — повтор через %d с", method, type(exc).__name__, pause)
                time.sleep(pause)
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(f"{method}: {data.get('description')}")
        return data["result"]

    def send(self, chat: str, msg: dict) -> None:
        p = {"chat_id": chat, "text": msg["text"], "parse_mode": "HTML", "disable_web_page_preview": True,
             "disable_notification": bool(msg.get("silent"))}
        if msg.get("keyboard"):
            p["reply_markup"] = {"keyboard": [[{"text": k}] for k in msg["keyboard"]], "one_time_keyboard": True,
                                 "resize_keyboard": True}
        elif msg.get("remove_keyboard"):
            p["reply_markup"] = {"remove_keyboard": True}
        self.call("sendMessage", **p)


def run(token: str, site: Path, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    tg = Telegram(token)
    try:
        st = state.load(STATE_PATH, token)
    except ValueError as exc:   # змінили токен — старий стан не розшифрувати; зберігаємо копію й починаємо заново
        log.warning("%s — починаю з порожнього стану", exc)
        STATE_PATH.rename(STATE_PATH.with_suffix(".enc.bak"))
        st = state.load(STATE_PATH, token)
    fc = json.loads((site / "data.json").read_text(encoding="utf-8"))["forecast"] if (site / "data.json").exists() else {}
    with db.connect() as conn:
        sched = schedules(conn)
        updated = schedule_time(conn)
    groups = set(sched)
    sent = blocked = 0

    def deliver(chat, msg):
        nonlocal sent, blocked
        try:
            tg.send(chat, msg)
            sent += 1
        except RuntimeError as exc:
            if "blocked" in str(exc) or "chat not found" in str(exc) or "deactivated" in str(exc):
                st["subs"].pop(chat, None)   # людина заблокувала бота — більше не пишемо
                blocked += 1
            else:
                log.warning("не надіслано: %s", exc)
        time.sleep(0.05)

    # 1) Нові повідомлення
    for upd in tg.call("getUpdates", offset=st["offset"], timeout=0, allowed_updates=["message"]):
        st["offset"] = upd["update_id"] + 1
        m = upd.get("message") or {}
        if (m.get("chat") or {}).get("type") != "private" or "text" not in m:
            continue
        for msg in handle(m["text"], str(m["chat"]["id"]), st, groups, now, fc, sched):
            deliver(str(m["chat"]["id"]), msg)
    # 2) Розсилка
    for chat, msg in notifications(st, now, fc, sched, updated):
        deliver(chat, msg)
    state.save(STATE_PATH, st, token)
    try:
        me = tg.call("getMe")
        PUBLIC_PATH.write_text(json.dumps({"username": me["username"]}), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 — ім'я для сайту не критичне
        log.warning("getMe: %s", exc)
    log.info("бот: підписників %d, надіслано %d, відписалися (заблокували) %d", len(st["subs"]), sent, blocked)
    return {"subs": len(st["subs"]), "sent": sent}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="_site")
    a = ap.parse_args()
    tok = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not tok:
        log.info("TELEGRAM_BOT_TOKEN не задано — бот вимкнений")
    else:
        run(tok, Path(a.site))
