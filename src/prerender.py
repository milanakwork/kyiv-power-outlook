"""Головне — одразу в HTML, без JavaScript.

Сторінку малює app.js з data.json. Але пошукові системи, прев'ю посилань у
месенджерах, читалки й люди з вимкненими скриптами бачать лише сам HTML — і там
були порожні блоки («Тиждень», «Для тих, хто любить цифри», рівень ризику).
Тут під час збирання сайту вписуємо в HTML ті самі тексти, що потім покаже
app.js: скрипт перемальовує ці блоки, тож для звичайного відвідувача нічого не
змінюється, а без скриптів сторінка вже змістовна.
"""
from __future__ import annotations

import html
import json
import re
from datetime import date
from pathlib import Path

LEVEL = {"low": "Низький", "medium": "Середній", "high": "Високий"}
BAR = {"low": "#E4F59A", "medium": "#FFB547", "high": "#FF5A36"}
TIP = {"low": "Живіть за звичайним графіком", "medium": "Тримайте павербанк зарядженим",
       "high": "Готуйтеся до довших відключень"}
WEEKDAY = ["понеділок", "вівторок", "середа", "четвер", "пʼятниця", "субота", "неділя"]
MONTH = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня",
         "вересня", "жовтня", "листопада", "грудня"]


def _day(iso: str) -> tuple[str, str]:
    d = date.fromisoformat(iso)
    return WEEKDAY[d.weekday()], f"{d.day} {MONTH[d.month - 1]}"


def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(n) % 100
    if 11 <= n <= 14:
        return many
    return one if n % 10 == 1 else few if 2 <= n % 10 <= 4 else many


TIPS_FILE = Path(__file__).resolve().parents[1] / "site" / "tips.json"


def load_tips(path: Path = TIPS_FILE) -> dict:
    """Поради «Що робити сьогодні» — з одного файлу site/tips.json (його й редагувати)."""
    return json.loads(path.read_text(encoding="utf-8"))


DEVICES_FILE = Path(__file__).resolve().parents[1] / "site" / "devices.json"


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def load_devices(path: Path = DEVICES_FILE) -> dict:
    """Налаштування калькулятора павербанка з site/devices.json.

    Порожній чи кривий файл зупиняє збірку з поясненням, що саме виправити, — краще так,
    ніж сайт із калькулятором, що мовчки рахує нісенітницю."""
    where = f"{path.name}"
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as e:
        raise ValueError(f"{where}: не вдалося прочитати файл ({e})") from None
    if not raw.strip():
        raise ValueError(f"{where}: файл порожній — потрібні voltage, efficiency і список devices")
    try:
        cfg = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"{where}: зламаний JSON у рядку {e.lineno}, стовпці {e.colno} — {e.msg}. "
                         "Найчастіше це зайва кома в кінці списку або прямі лапки всередині тексту") from None
    if not isinstance(cfg, dict):
        raise ValueError(f"{where}: очікуємо об'єкт {{...}} з налаштуваннями")
    if not (_num(cfg.get("voltage")) and 0 < cfg["voltage"] <= 60):
        raise ValueError(f"{where}: voltage має бути числом від 0 до 60 (зараз {cfg.get('voltage')!r})")
    if not (_num(cfg.get("efficiency")) and 0 < cfg["efficiency"] <= 1):
        raise ValueError(f"{where}: efficiency (ККД) має бути числом від 0 до 1, напр. 0.85 (зараз {cfg.get('efficiency')!r})")
    if "spread" in cfg and not (_num(cfg["spread"]) and 0 <= cfg["spread"] < 1):
        raise ValueError(f"{where}: spread має бути числом від 0 до 1, напр. 0.15")
    opts = cfg.get("charge_options", [100])
    if not (isinstance(opts, list) and opts and all(_num(o) and 0 < o <= 100 for o in opts)):
        raise ValueError(f"{where}: charge_options має бути списком відсотків від 1 до 100, напр. [25, 50, 80, 100]")
    devs = cfg.get("devices")
    if not isinstance(devs, list) or not devs:
        raise ValueError(f"{where}: devices має бути непорожнім списком пристроїв")
    for i, d in enumerate(devs, 1):
        name = d.get("name") if isinstance(d, dict) else None
        tag = f"{where}: пристрій №{i}" + (f" «{name}»" if name else "")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"{tag}: немає назви (name)")
        if d.get("mode") not in ("power", "charge"):
            raise ValueError(f"{tag}: mode має бути power (живити) або charge (зарядити)")
        for key in ("power_w", "battery_wh"):
            if key in d and not (_num(d[key]) and d[key] > 0):
                raise ValueError(f"{tag}: {key} має бути додатним числом")
        need = "power_w" if d["mode"] == "power" else "battery_wh"
        if need not in d:
            raise ValueError(f"{tag}: для режиму {d['mode']} потрібне поле {need}")
    return cfg


def tips_html(tips: list[dict]) -> str:
    """Те саме, що tipLi у app.js: жирний заголовок + одне речення; link_text стає посиланням."""
    out = []
    for t in tips[:3]:
        text = html.escape(t["text"])
        if t.get("link_text") and t.get("href"):
            lt = html.escape(t["link_text"])
            text = text.replace(lt, f'<a href="{html.escape(t["href"])}">{lt}</a>', 1)
        out.append(f"<li><b>{html.escape(t['title'])}</b> <span>{text}</span></li>")
    return "".join(out)


def _pc(p: float) -> int:
    return round(p * 100)


def _fill(page: str, el_id: str, inner: str) -> str:
    """Вміст елемента з id (порожнього чи з «—»/«…»). Якщо його немає — сторінку не чіпаємо."""
    rx = re.compile(r'(<(\w+)\b[^>]*\bid="' + re.escape(el_id) + r'"[^>]*>)(.*?)(</\2>)', re.S)
    return rx.sub(lambda m: m.group(1) + inner + m.group(4), page, count=1)


def _unhide(page: str, el_id: str) -> str:
    rx = re.compile(r'(<\w+\b[^>]*\bid="' + re.escape(el_id) + r'"[^>]*?)\s+hidden(?=[\s>])')
    return rx.sub(r"\1", page, count=1)


def _attr(page: str, el_id: str, name: str, value: str) -> str:
    rx = re.compile(r'(<\w+\b[^>]*\bid="' + re.escape(el_id) + r'"[^>]*\b' + name + r'=")[^"]*(")')
    return rx.sub(lambda m: m.group(1) + html.escape(value, quote=True) + m.group(2), page, count=1)


def nerd(data: dict) -> str:
    """Той самий текст, що app.js кладе в «Для тих, хто любить цифри»."""
    t, b = data.get("track") or {}, data.get("backtest") or {}
    if t.get("checked"):
        ev = t.get("events") or 0
        r = lambda k: f"{round(100 * t[k] / ev)}%" if ev else "—"
        return (f"Перевірено днів: {t['checked']}. Подій (екстрені відключення): {ev}. "
                f"Recall прогнозу: {r('caught')}, recall інерції: {r('inertia_caught')}. "
                "На такій кількості подій похибка дуже велика. Прогнози зберігаються до появи "
                "фактичних даних, тож підігнати результат заднім числом неможливо.")
    if b.get("n"):
        f, i = b["formula"], b["inertia"]
        return (f"Бектест walk-forward, {b['n']} {plural(b['n'], 'день', 'дні', 'днів')} ({b['period'][0]} – {b['period'][1]}). "
                f"Формула {b['model_version']}: recall {_pc(f['recall'])}%, precision {_pc(f['precision'])}%, "
                f"Brier {f['brier']}. Інерція: recall {_pc(i['recall'])}%, precision {_pc(i['precision'])}%, "
                f"Brier {i['brier']} (менше — краще). «Попередили» = імовірність від 25%. "
                f"{f['events']} екстрених днів зібрані в серії, тож похибка цих оцінок велика.")
    return ("Метрика — recall: частка днів з екстреними відключеннями, про які попередили напередодні "
            "(рівень «середній» або «високий»). Порівнюємо з інерцією «завтра як сьогодні».")


def week_rows(days: list[dict]) -> str:
    rows = []
    for d in days:
        wd, dm = _day(d["date"])
        lo, hi = d.get("interval") or (d["p"], d["p"])
        t = f" · вночі {round(d['t_min'])}°" if d.get("t_min") is not None else ""
        rows.append(
            f'<li class="wk-row{" main" if d.get("main") else ""}">'
            f'<div class="wk-day"><span class="strong">{"Завтра" if d.get("main") else wd}</span>'
            f'<span class="muted small">{dm}{t}</span></div>'
            f'<div class="wk-lvl"><span class="muted small">{TIP[d["level"]]}</span></div>'
            f'<div class="wk-pct"><span class="num">{_pc(d["p"])}%</span>'
            f'<span class="wk-lv">{LEVEL[d["level"]].lower()}</span></div></li>')
    return "".join(rows)


LIVE_MIN = 30   # той самий поріг, що й LIVE_MIN у site/app.js


def skill_text(checked: int) -> str:
    """Brier skill на історії — інша метрика й інші дні, ніж recall у таблиці точності (живі дні).
    Поки живих перевірених днів менше LIVE_MIN, цифр не показуємо."""
    if checked < LIVE_MIN:
        return f"Наскільки цьому вірити: оцінимо, коли буде {LIVE_MIN}+ перевірених днів (зараз — {checked})."
    return ("Наскільки цьому вірити: метрика — recall, частка днів з екстреними відключеннями, про які попередили "
            f"напередодні; рахуємо на {checked} перевірених днях, ті самі цифри — у таблиці вище.")


def week_basis(w: dict, checked: int = 0) -> tuple[str, str]:
    """«На чому тримається прогноз»: ті самі два абзаци, що й renderWeek у app.js."""
    st = w.get("state") or {}
    days = lambda n: f"{n} {plural(n, 'день', 'дні', 'днів')}"
    state = ""
    if st.get("emergency_days_week") is not None:
        since = f"; останні були {days(st['days_since'])} тому" if st.get("days_since") is not None else ""
        state = ("На чому тримається прогноз: "
                 + ("сьогодні в Києві екстрені відключення" if st.get("emergency_today") else "сьогодні екстрених не було")
                 + f"; за останній тиждень — {days(st['emergency_days_week'])} з екстреними{since}"
                 ". Ще модель дивиться, чи буде мороз, і зважає на пору року. Що далі в майбутнє, то ближче прогноз до звичайної "
                 "частоти: сьогоднішній стан дедалі менше каже про той день.")
    skill = skill_text(checked) if w.get("days") else ""
    return state, skill


def _q(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def tomorrow_cards(page: str, f: dict) -> str:
    """План Укренерго: без скриптів там був прочерк."""
    p = (f.get("official") or {}).get("plan")
    if not p:
        text = "Ще не оголосили"
    elif p.get("outages") is False:
        text = "Відключень не планують"
    elif p.get("queues_max") is not None:
        text = (f"Світло вимикатимуть за графіком: одночасно від {_q(p['queues_min'])} до {_q(p['queues_max'])} черги"
                f" — це до ≈{round(p['queues_max'] * 4)} год без світла на добу")
    else:
        text = "Є повідомлення про завтра, але без кількості черг"
    return _fill(page, "tm-official-t", text)


def prerender(page: str, data: dict) -> str:
    # калькулятор павербанка: налаштування вбудовуємо в сторінку; кривий файл зупиняє збірку
    page = _fill(page, "devices-data", json.dumps(load_devices(), ensure_ascii=False).replace("</", "<\\/"))
    f = data.get("forecast") or {}
    w = data.get("weather") or {}
    if w.get("t_min") is not None:   # плитка «Погода завтра»: вночі / вдень
        t = lambda v: "0°" if round(v) == 0 else f"{'+' if v > 0 else '−'}{abs(round(v))}°"
        page = _fill(page, "wx-night", t(w["t_min"]))
        page = _fill(page, "wx-day", t(w["t_max"]))
    if f.get("level"):
        wd, dm = _day(f["target_date"])
        page = _fill(page, "target-date", f"Завтра, {wd}, {dm} · весь Київ")
        page = _fill(page, "level", LEVEL[f["level"]])
        page = _fill(page, "percent", f"≈{_pc(f['probability'])}%")
        page = _fill(page, "hint", html.escape(f.get("hint") or ""))
        page = _attr(page, "advice-card", "data-level", f["level"])
        tips = load_tips()   # стан «графік ненадійний» уточнює app.js — він знає годину й свіжі новини
        page = _fill(page, "advice-h", html.escape(tips.get("heading") or "Що робити сьогодні"))
        page = _fill(page, "advice", tips_html(tips.get(f["level"]) or []))
        page = _fill(page, "tips-data", json.dumps(tips, ensure_ascii=False).replace("</", "<\\/"))
        page = tomorrow_cards(page, f)
    rg = data.get("regime") or {}
    if rg.get("now") in ("cont", "new"):   # те саме питання, що й renderRegime у app.js
        page = _fill(page, "question", "Чи триватимуть екстрені відключення завтра?" if rg["now"] == "cont"
                     else "Чи почнуться завтра нові екстрені відключення?")
    w = data.get("week") or {}
    if w.get("days"):
        page = _unhide(page, "week")
        page = _fill(page, "wk-days", week_rows(w["days"]))
        for el, text in zip(("wk-state", "wk-skill"), week_basis(w, (data.get("track") or {}).get("checked") or 0)):
            page = _fill(page, el, text)
        if w.get("week"):
            lv = w["week"]["level"]
            page = _fill(page, "wk-sum-t", {"low": "Тиждень, найімовірніше, мине без екстрених відключень",
                                            "medium": "Цього тижня можливі екстрені відключення",
                                            "high": "Цього тижня екстрені відключення ймовірні"}[lv])
    page = _fill(page, "nerd", html.escape(nerd(data)))
    if data.get("updated_at"):   # шапка: замість «Завантажуємо дані…»
        from datetime import datetime
        from zoneinfo import ZoneInfo
        u = datetime.fromisoformat(data["updated_at"].replace("Z", "+00:00")).astimezone(ZoneInfo("Europe/Kyiv"))
        page = _fill(page, "updated", f"Оновлено {u.day} {MONTH[u.month - 1]} о {u:%H:%M}")
    if data.get("next_update_at"):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        n = datetime.fromisoformat(data["next_update_at"].replace("Z", "+00:00")).astimezone(ZoneInfo("Europe/Kyiv"))
        page = _fill(page, "next", f"о {n:%H:%M}")
    bot = data.get("bot")
    if bot:
        url = f"https://t.me/{bot}"
        page = _unhide(page, "tg-top")
        page = _attr(page, "tg-top", "href", url)
    return page
