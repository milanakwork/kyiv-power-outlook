"""Графік групи як календар (.ics) — щоб підписатися в Google чи Apple Календарі.

Опитування: 7 з 40 хотіли б мати графік у календарі. Сайт статичний, тож для кожної групи
кладемо поруч файл cal/<група>.ics (3.1 → cal/3-1.ics). Календар сам перечитує його:
Apple — приблизно щогодини, Google — раз на кілька годин. Тому для швидких змін є бот,
а календар — щоб бачити відключення серед своїх справ.

У файлі — лише відключення за графіком YASNO на сьогодні й завтра (дні з чинним графіком).
UID стабільний для групи й початку відключення: коли графік змінюють, стара подія зникає
з файла, а календар прибирає її під час наступного оновлення.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

KYIV = ZoneInfo("Europe/Kyiv")
SITE = "https://milanakwork.github.io/kyiv-power-outlook/"


def slug(group: str) -> str:
    """Ім'я файла для групи: 3.1 → 3-1."""
    return group.replace(".", "-")


def spans(days: dict[str, list[list[int]]]) -> list[tuple[datetime, datetime]]:
    """Відключення як моменти часу (UTC); те, що переходить через північ, — одна подія."""
    out: list[list[datetime]] = []
    for d in sorted(days):
        base = datetime.combine(date.fromisoformat(d), datetime.min.time(), KYIV)
        for a, b in sorted(days[d]):
            s, e = base + timedelta(minutes=a), base + timedelta(minutes=b)
            if out and s <= out[-1][1]:
                out[-1][1] = max(out[-1][1], e)
            else:
                out.append([s, e])
    return [(s.astimezone(timezone.utc), e.astimezone(timezone.utc)) for s, e in out]


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """RFC 5545: рядок не довший за 75 байтів; кирилиця — 2 байти, тож рахуємо байти, а не символи."""
    out, cur = [], ""
    for ch in line:
        if len((cur + ch).encode("utf-8")) > (75 if not out else 74):
            out.append(cur)
            cur = ch
        else:
            cur += ch
    out.append(cur)
    return "\r\n ".join(out)


def ics(group: str, days: dict[str, list[list[int]]], now: datetime) -> str:
    stamp = now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    fmt = lambda t: t.strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Kyiv Power Outlook//UA", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_esc(f'Світло · група {group}')}",
        f"X-WR-CALDESC:{_esc('Відключення за графіком YASNO. Неофіційний прогноз Kyiv Power Outlook.')}",
        "X-WR-TIMEZONE:Europe/Kyiv", "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H",
    ]
    desc = (f"Графік YASNO для групи {group} на момент оновлення. Насправді можуть вимкнути чи дати "
            f"в інший час. Календар оновлюється із запізненням — про зміни одразу пише Telegram-бот "
            f"@kyiv_power_bot. Неофіційний прогноз: {SITE}")
    for s, e in spans(days):
        lines += [
            "BEGIN:VEVENT",
            f"UID:kpo-{slug(group)}-{fmt(s)}@milanakwork.github.io",
            f"DTSTAMP:{stamp}", f"DTSTART:{fmt(s)}", f"DTEND:{fmt(e)}",
            f"SUMMARY:{_esc(f'Без світла за графіком · група {group}')}",
            f"DESCRIPTION:{_esc(desc)}",
            f"URL:{SITE}", "TRANSP:TRANSPARENT", "STATUS:CONFIRMED",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"
