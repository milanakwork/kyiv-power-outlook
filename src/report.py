"""Звіт «що зібрано» (етап 2 плану, рекомендація 1 з оцінки).

Відповідає на три питання:
  1. Чи збір іде без пропусків? Метрика з оцінки: пропущених годин менше 5%.
  2. Які були помилки?
  3. Чи з'явилися в YASNO нові статуси або типи слотів? Значення для екстрених
     відключень ми ще не бачили, тож будь-яке нове значення треба помітити одразу.

Години рахуються за Europe/Kyiv. «Пропущена година» — година, за яку немає
жодного вдалого запиту до YASNO. Перша доба рахується з першого запиту,
поточна — до поточної години (не включно).

Запуск: python -m src.report            # друкує Markdown
        python -m src.report --out data/REPORT.md
"""
from __future__ import annotations

import argparse
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from src import config, db

KYIV = ZoneInfo(config.TIMEZONE)
MISSING_TARGET = 0.05

# Значення, які ми вже бачили (15.12.2026). Усе інше — «нове» і виділяється у звіті.
KNOWN_STATUSES = {"ScheduleApplies", "WaitingForSchedule"}
KNOWN_SLOT_TYPES = {"Definite", "NotPlanned"}


@dataclass
class Day:
    day: date
    yasno_ok: int = 0
    yasno_err: int = 0
    changes: int = 0
    weather_ok: int = 0
    alerts_ok: int = 0
    hours_with_data: set[int] = field(default_factory=set)
    expected_hours: list[int] = field(default_factory=list)

    @property
    def missing_hours(self) -> list[int]:
        return [h for h in self.expected_hours if h not in self.hours_with_data]


def _parse_ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _split(v: str | None) -> list[str]:
    return [x for x in (v or "").split(",") if x]


def _hour_ranges(hours: list[int]) -> str:
    """[0,1,2,5,7,8] → '00–02, 05, 07–08'"""
    if not hours:
        return ""
    out, start, prev = [], hours[0], hours[0]
    for h in hours[1:] + [None]:
        if h is not None and h == prev + 1:
            prev = h
            continue
        out.append(f"{start:02d}" if start == prev else f"{start:02d}–{prev:02d}")
        if h is not None:
            start = prev = h
    return ", ".join(out)


def build(conn: sqlite3.Connection, now: datetime | None = None) -> dict:
    """Чиста частина: усі цифри звіту без форматування."""
    now = (now or datetime.now(timezone.utc)).astimezone(KYIV)
    log_rows = conn.execute(
        "SELECT source, ts_fetched, ok, http_status, error FROM fetch_log ORDER BY ts_fetched"
    ).fetchall()
    yasno_ok_ts = [
        _parse_ts(r["ts_fetched"]).astimezone(KYIV)
        for r in log_rows if r["source"] == "yasno" and r["ok"]
    ]
    all_ts = [_parse_ts(r["ts_fetched"]).astimezone(KYIV) for r in log_rows]
    if not all_ts:
        return {"empty": True, "generated": now}

    first = min(all_ts)
    days: dict[date, Day] = {}
    d = first.date()
    while d <= now.date():
        start_h = first.hour if d == first.date() else 0
        end_h = now.hour if d == now.date() else 24
        days[d] = Day(d, expected_hours=list(range(start_h, end_h)))
        d += timedelta(days=1)

    errors = []
    for r in log_rows:
        t = _parse_ts(r["ts_fetched"]).astimezone(KYIV)
        day = days.get(t.date())
        if day is None:
            continue
        if r["source"] == "yasno":
            if r["ok"]:
                day.yasno_ok += 1
            else:
                day.yasno_err += 1
        elif r["source"] == "weather" and r["ok"]:
            day.weather_ok += 1
        elif r["source"] == "alerts" and r["ok"]:
            day.alerts_ok += 1
        if not r["ok"]:
            errors.append((t, r["source"], r["http_status"], r["error"]))
    for t in yasno_ok_ts:
        if t.date() in days:
            days[t.date()].hours_with_data.add(t.hour)

    # changed=1 у першому знімку означає «перший», а не «змінився»: не рахуємо його.
    first_snap_id = conn.execute("SELECT MIN(id) FROM schedule_snapshots").fetchone()[0]
    seen_values: dict[tuple[str, str], datetime] = {}
    for r in conn.execute(
        "SELECT id, ts_fetched, changed, statuses_today, statuses_tomorrow, slot_types"
        " FROM schedule_snapshots ORDER BY id"
    ):
        t = _parse_ts(r["ts_fetched"]).astimezone(KYIV)
        if r["changed"] and r["id"] != first_snap_id and t.date() in days:
            days[t.date()].changes += 1
        for kind, col in (("status", "statuses_today"), ("status", "statuses_tomorrow"),
                          ("slot_type", "slot_types")):
            for v in _split(r[col]):
                seen_values.setdefault((kind, v), t)

    new_values = [
        (kind, v, t) for (kind, v), t in seen_values.items()
        if v not in (KNOWN_STATUSES if kind == "status" else KNOWN_SLOT_TYPES)
    ]

    expected = sum(len(x.expected_hours) for x in days.values())
    missing = sum(len(x.missing_hours) for x in days.values())
    return {
        "empty": False,
        "generated": now,
        "first": first,
        "days": sorted(days.values(), key=lambda x: x.day),
        "expected_hours": expected,
        "missing_hours": missing,
        "missing_share": missing / expected if expected else 0.0,
        "errors": errors,
        "seen_values": seen_values,
        "new_values": sorted(new_values, key=lambda x: x[2]),
        "last_ok": max(yasno_ok_ts) if yasno_ok_ts else None,
        "alerts_fetches": sum(1 for r in log_rows if r["source"] == "alerts"),
        "alerts_count": conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0],
    }


def render(r: dict) -> str:
    gen = r["generated"].strftime("%Y-%m-%d %H:%M")
    if r["empty"]:
        return f"# Що зібрано\n\nОновлено {gen} (Київ). Даних ще немає.\n"

    ok = r["missing_share"] < MISSING_TARGET
    days_collected = len(r["days"])
    lines = [
        "# Що зібрано",
        "",
        f"Оновлено {gen} (Київ). Збір з {r['first']:%Y-%m-%d %H:%M}, "
        f"день {days_collected} із 56.",
        "",
    ]

    if r["new_values"]:
        lines += ["## ⚠ Нові значення в YASNO", "",
                  "Можливо, це позначка екстрених відключень. Перевірте сирий JSON "
                  "і заяви ДТЕК/Укренерго за цей час.", ""]
        for kind, v, t in r["new_values"]:
            lines.append(f"- `{kind}` = **{v}**, уперше {t:%Y-%m-%d %H:%M}")
        lines.append("")

    lines += [
        "## Підсумок",
        "",
        f"- Пропущені години: **{r['missing_hours']} із {r['expected_hours']}** "
        f"({r['missing_share']:.1%}). Ціль < {MISSING_TARGET:.0%}: "
        f"{'✓ виконано' if ok else '✗ не виконано'}.",
        f"- Останній вдалий запит YASNO: "
        f"{r['last_ok']:%Y-%m-%d %H:%M}" if r["last_ok"] else "- Вдалих запитів YASNO ще не було.",
        f"- Помилок усього: {len(r['errors'])}.",
        (f"- Тривоги: у базі {r['alerts_count']} тривог." if r["alerts_fetches"]
         else "- Тривоги: ще не збираються (немає ALERTS_TOKEN)."),
        "- Бачені значення: " + ", ".join(
            f"`{v}`" for (_, v) in sorted(r["seen_values"])) + ".",
        "",
        "## По днях",
        "",
        "| Дата | YASNO ✓ | YASNO ✗ | Змін графіка | Погода | Тривоги | Пропущені години |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for d in reversed(r["days"]):
        miss = d.missing_hours
        miss_txt = f"{len(miss)}: {_hour_ranges(miss)}" if miss else "—"
        lines.append(
            f"| {d.day} | {d.yasno_ok} | {d.yasno_err} | {d.changes} | "
            f"{d.weather_ok} | {d.alerts_ok} | {miss_txt} |"
        )

    if r["errors"]:
        lines += ["", "## Останні помилки", ""]
        for t, src, status, err in r["errors"][-10:][::-1]:
            lines.append(f"- {t:%Y-%m-%d %H:%M} · {src} · {status or '—'} · {err}")

    lines += ["", "Години за Europe/Kyiv. Пропущена година: жодного вдалого запиту до YASNO."]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Звіт «що зібрано»")
    ap.add_argument("--out", type=Path, help="записати Markdown у файл")
    args = ap.parse_args()
    with db.connect() as conn:
        text = render(build(conn))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
