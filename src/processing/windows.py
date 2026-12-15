"""Вікна зі світлом: доповнення графіка відключень до доби.

Те саме рахує site/app.js (lightWindows) для сторінки, а тут — для бота.
Хвилини від початку доби: off = [[180, 390], [720, 1110]] → світло
[[0, 180], [390, 720], [1110, 1440]].
"""
from __future__ import annotations

MIN_WINDOW = 30  # коротші проміжки — не «вікно», а щілина між відключеннями


def light_windows(off: list[list[int]], start: int = 0, end: int = 1440) -> list[list[int]]:
    spans = sorted([max(a, start), min(b, end)] for a, b in off if b > start and a < end)
    out, t = [], start
    for a, b in spans:
        if a - t >= MIN_WINDOW:
            out.append([t, a])
        t = max(t, b)
    if end - t >= MIN_WINDOW:
        out.append([t, end])
    return out


def hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def span(w: list[int]) -> str:
    return f"{hhmm(w[0])}–{hhmm(w[1]) if w[1] < 1440 else '24:00'}"


def duration(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return f"{h} год" + (f" {m} хв" if m else "") if h else f"{m} хв"


def advice(minutes: int) -> str:
    """Що встигнути за вікно такої довжини."""
    if minutes >= 180:
        return "встигнете з пранням, готуванням і зарядити павербанк"
    if minutes >= 90:
        return "приготувати їжу й зарядити телефон та ноутбук"
    return "зарядити телефон"


def plan(off: list[list[int]]) -> dict:
    """Коротко для бота й сайту: найдовше вікно, усі вікна, разом годин зі світлом."""
    w = light_windows(off)
    best = max(w, key=lambda x: x[1] - x[0]) if w else None
    return {"windows": w, "best": best, "light_minutes": sum(b - a for a, b in w)}
