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
import re
from datetime import date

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
                f"Усі {f['events']} екстрених днів — один епізод (9–27 січня), тож це один випадок, "
                f"а не {f['events']} незалежних: висновків про перевагу будь-якого підходу з цього робити не можна.")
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
            f'<div class="wk-day"><p class="strong">{"Завтра" if d.get("main") else wd}</p>'
            f'<p class="muted small">{dm}{t}</p></div>'
            f'<div class="wk-lvl"><span class="wk-chip" style="background:{BAR[d["level"]]}">{LEVEL[d["level"]]}</span>'
            f'<span class="muted small">{TIP[d["level"]]}</span></div>'
            f'<div class="wk-pct"><span class="num">{_pc(d["p"])}%</span>'
            + (f'<span class="muted small">{_pc(lo)}–{_pc(hi)}%</span>' if d.get("interval") else "")
            + "</div></li>")
    return "".join(rows)


def week_basis(w: dict) -> tuple[str, str]:
    """«На чому тримається прогноз»: ті самі два абзаци, що й renderWeek у app.js."""
    st = w.get("state") or {}
    days = lambda n: f"{n} {plural(n, 'день', 'дні', 'днів')}"
    state = ""
    if st.get("emergency_days_week") is not None:
        since = f"; останні були {days(st['days_since'])} тому" if st.get("days_since") is not None else ""
        state = ("На чому тримається прогноз: "
                 + ("сьогодні в Києві екстрені відключення" if st.get("emergency_today") else "сьогодні екстрених не було")
                 + f"; за останній тиждень — {days(st['emergency_days_week'])} з екстреними{since}"
                 ", скільки тривог було за тиждень і чи буде мороз. Що далі в майбутнє, то ближче прогноз до звичайної "
                 "частоти: сьогоднішній стан дедалі менше каже про той день.")
    sk = [(d["h"], _pc(d["skill"])) for d in w.get("days", []) if d.get("skill") is not None and d.get("h")]
    near, far = [v for h, v in sk if h <= 2], [v for h, v in sk if h >= 3]
    skill = ""
    if near:
        skill = ("Наскільки цьому вірити: на історії 2026 року прогноз на 1–2 дні був точнішим за просту «звичайну частоту» на "
                 + " і ".join(map(str, near)) + "%" + (f", на 3–7 днів — лише на {min(far)}–{max(far)}%" if far else "")
                 + ". Тобто на найближчі дні прогноз корисний, на кінець тижня — орієнтир. Атаки модель не передбачає.")
    return state, skill


def _q(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def tomorrow_cards(page: str, f: dict) -> str:
    """Три відповіді «Що буде завтра»: без скриптів там були прочерки."""
    p = (f.get("official") or {}).get("plan")
    if not p:
        text = "План на завтра ще не оголосили"
    elif p.get("outages") is False:
        text = "Відключень не планують"
    elif p.get("queues_max") is not None:
        text = f"Графіки погодинних відключень, від {_q(p['queues_min'])} до {_q(p['queues_max'])} черг"
    else:
        text = "Є повідомлення про завтра, але без кількості черг"
    page = _fill(page, "tm-official-t", text)
    page = _fill(page, "tm-group-t", "Оберіть свою групу в «Мій графік»")
    return _fill(page, "tm-risk-t", f"{LEVEL[f['level']]} ризик · ≈{_pc(f['probability'])}%")


def prerender(page: str, data: dict) -> str:
    f = data.get("forecast") or {}
    w = data.get("weather") or {}
    if w.get("t_min") is not None:   # плитка «Погода завтра»: вночі / вдень
        t = lambda v: "0°" if round(v) == 0 else f"{'+' if v > 0 else '−'}{abs(round(v))}°"
        page = _fill(page, "wx-night", t(w["t_min"]))
        page = _fill(page, "wx-day", t(w["t_max"]))
    if f.get("level"):
        wd, dm = _day(f["target_date"])
        page = _fill(page, "tomorrow-title", f"Що буде завтра, {wd}, {dm}")
        page = _fill(page, "level", LEVEL[f["level"]])
        page = _fill(page, "percent", f"≈{_pc(f['probability'])}%")
        page = _fill(page, "hint", html.escape(f.get("hint") or ""))
        page = _fill(page, "advice", html.escape(f.get("advice") or ""))
        page = tomorrow_cards(page, f)
    w = data.get("week") or {}
    if w.get("days"):
        page = _unhide(page, "week")
        page = _fill(page, "wk-days", week_rows(w["days"]))
        for el, text in zip(("wk-state", "wk-skill"), week_basis(w)):
            page = _fill(page, el, text)
        if w.get("week"):
            lv, p = w["week"]["level"], _pc(w["week"]["p"])
            page = _fill(page, "wk-sum-t", {"low": "Тиждень, найімовірніше, мине без екстрених відключень",
                                            "medium": "Цього тижня можливі екстрені відключення",
                                            "high": "Цього тижня екстрені відключення ймовірні"}[lv])
            page = _fill(page, "wk-sum-d", f"Шанс, що хоча б один день буде з відключеннями понад графік: ≈{p}%.")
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
