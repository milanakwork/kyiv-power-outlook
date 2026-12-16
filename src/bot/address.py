"""Черга за адресою через адресний пошук YASNO (той самий, що на yasno.ua).

    вулиця (≥3 літери) → id вулиці → будинок → id будинку → {group, subgroup}

Запит робимо лише тоді, коли людина сама надіслала боту адресу: один пошук на
людину, без масового обходу. Адресу ніде не зберігаємо — лише знайдену чергу.
"""
from __future__ import annotations

import re

import requests

BASE = "https://app.yasno.ua/api/blackout-service/public/shutdowns/addresses/v2"
PARAMS = {"regionId": 25, "dsoId": 902}  # Київ, ДТЕК Київські електромережі
UA = {"User-Agent": "kyiv-power-outlook (open-source portfolio project)"}

TYPES = r"(?:вул(?:иця)?|просп(?:ект)?|пр-т|бульв(?:ар)?|б-р|пров(?:улок)?|пл(?:оща)?|наб(?:ережна)?|узвіз|шосе|тупик|пр-д|проїзд)\.?"
HOUSE = re.compile(r"[\s,]+(?:буд(?:инок)?\.?\s*)?(\d+[\w/\-]*(?:[,\s]?корп\.?\s*\d+)?)\s*$", re.I)


KIND = {"вул": "вул", "вулиця": "вул", "просп": "просп", "проспект": "просп", "пр-т": "просп",
        "бульв": "бул", "бульвар": "бул", "бул": "бул", "б-р": "бул", "пров": "пров", "провулок": "пров",
        "пл": "пл", "площа": "пл", "майдан": "пл", "наб": "наб", "набережна": "наб", "узвіз": "узвіз",
        "шосе": "шосе", "тупик": "тупик", "проїзд": "проїзд", "пр-д": "проїзд", "сел": "сел", "селище": "сел"}


def parse(text: str) -> tuple[str, str] | None:
    """«вул. Хрещатик, 1» → («вул. Хрещатик», «1»). None — якщо немає номера будинку."""
    t = " ".join(text.replace("’", "'").replace("`", "'").split())
    m = HOUSE.search(t)
    if not m:
        return None
    street = t[: m.start()].strip(" ,")
    return (street, m.group(1).replace(" ", "")) if len(words(street)[1]) else None


def words(s: str) -> tuple[str | None, frozenset[str]]:
    """(тип вулиці, слова назви без порядку): «бул. Українки Лесі» ≡ «бульвар Лесі Українки»."""
    toks = re.findall(r"[\w'’-]+", s.casefold().replace("’", "'"))
    kind, rest = None, []
    for t in toks:
        k = KIND.get(t.rstrip("."))
        if k and kind is None and not rest:
            kind = k
        else:
            rest.append(t)
    return kind, frozenset(w for w in rest if len(w) > 1)


def norm(s: str) -> str:
    return " ".join(sorted(words(s)[1]))


def same(a: str, b: str) -> bool:
    ka, wa = words(a)
    kb, wb = words(b)
    return wa == wb and (ka is None or kb is None or ka == kb)


def _get(path: str, **q) -> list | dict:
    r = requests.get(f"{BASE}/{path}", params={**PARAMS, **q}, headers=UA, timeout=15)
    r.raise_for_status()
    return r.json()


def streets(query: str) -> list[dict]:
    return _get("streets", query=query) or []


def houses(street_id: int, query: str) -> list[dict]:
    return _get("houses", streetId=street_id, query=query) or []


def group(street_id: int, house_id: int) -> str | None:
    g = _get("group", streetId=street_id, houseId=house_id)
    return f"{g['group']}.{g['subgroup']}" if isinstance(g, dict) and g.get("group") else None


def same_house(a: str, b: str) -> bool:
    return re.sub(r"[\s.]|корп", "", a.casefold()) == re.sub(r"[\s.]|корп", "", b.casefold())


def pick(items: list[dict], wanted: str, eq=same) -> tuple[dict | None, list[dict]]:
    """Точний збіг (або єдина вулиця, якщо тип не вказано); інакше — кандидати.
    Вулиці: тип + слова назви, без регістру й порядку. Будинки: номер дослівно."""
    exact = [x for x in items if eq(x["value"], wanted)]
    if len(exact) == 1:
        return exact[0], []
    # Єдиний варіант без точного збігу беремо лише для вулиці без типу («Хрещатик»).
    # Будинок — тільки дослівно: пошук YASNO шукає підрядок, і на «1а» може повернути «11А».
    if len(items) == 1 and eq is same and not words(wanted)[0]:
        return items[0], []
    return None, (exact or items)[:6]


def find_streets(street: str) -> list[dict]:
    """Пошук YASNO чутливий до порядку слів: шукаємо всю назву, а якщо точного збігу
    немає — ще й за найдовшим словом («Лесі Українки» → «Українки»). Не більше 2 запитів."""
    name = " ".join(sorted(words(street)[1], key=lambda w: street.casefold().find(w)))
    found = streets(name) if len(name) >= 3 else []
    # Без типу вулиці («Лесі Українки») точних збігів може бути кілька (вулиця, бульвар,
    # майдан) — тоді теж дошукуємо, щоб запропонувати всі
    if words(street)[0] is None or not any(same(x["value"], street) for x in found):
        longest = max(words(street)[1], key=len, default="")
        if len(longest) >= 3 and longest != name:
            seen = {x["id"] for x in found}
            found += [x for x in streets(longest) if x["id"] not in seen]
    return found


def lookup(text: str) -> dict:
    """{'group': '19.1', 'address': 'вул. Хрещатик, 1'} або {'choices': [...]} чи {'error': ...}."""
    p = parse(text)
    if not p:
        return {"error": "format"}
    street_q, house_q = p
    st, st_choices = pick(find_streets(street_q), street_q)
    if not st:
        return {"choices": [f"{c['value']}, {house_q}" for c in st_choices]} if st_choices else {"error": "street"}
    hs, hs_choices = pick(houses(st["id"], house_q), house_q, same_house)
    if not hs:
        return {"choices": [f"{st['value']}, {c['value']}" for c in hs_choices]} if hs_choices else {"error": "house"}
    g = group(st["id"], hs["id"])
    return {"group": g, "address": f"{st['value']}, {hs['value']}"} if g else {"error": "group"}
