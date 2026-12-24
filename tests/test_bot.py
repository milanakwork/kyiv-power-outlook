"""Бот: шифрування стану, розбір адрес, відповіді, вечірня розсилка й нагадування."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.bot import address, state
from src.bot.run import digest, handle, notifications, outages

FC = {"target_date": "2026-12-17", "level": "medium", "probability": 0.31}
SCHED = {"3.2": {"2026-12-16": [[600, 840], [1320, 1440]], "2026-12-17": [[0, 120], [900, 1140]]}}
GROUPS = set(SCHED) | {"1.1"}


def utc(s):  # київський час → UTC (взимку +2)
    return datetime.fromisoformat(s + "+02:00").astimezone(timezone.utc)


def test_state_roundtrip_and_tamper(tmp_path):
    p = tmp_path / "s.enc"
    state.save(p, {"offset": 5, "subs": {"123": {"group": "3.2"}}}, "tok")
    assert b"3.2" not in p.read_bytes() and b"123" not in p.read_bytes()   # у репозиторії — лише шифр
    assert state.load(p, "tok")["subs"]["123"]["group"] == "3.2"
    with pytest.raises(ValueError):
        state.load(p, "інший токен")


def test_address_parse():
    assert address.parse("вул. Хрещатик, 1") == ("вул. Хрещатик", "1")
    assert address.parse("просп. Перемоги 37/1") == ("просп. Перемоги", "37/1")
    assert address.parse("Хрещатик") is None
    assert address.same("вул. Хрещатик", "хрещатик")
    assert address.same("бул. Українки Лесі", "бульвар Лесі Українки")       # порядок слів у YASNO інший
    assert not address.same("вул. Перемоги", "просп. Перемоги")             # тип вулиці важливий


def test_lookup_picks_exact_or_offers_choices(monkeypatch):
    monkeypatch.setattr(address, "streets", lambda q: [{"id": 1, "value": "вул. Хрещатик"}])
    monkeypatch.setattr(address, "houses", lambda sid, q: [{"id": 7, "value": "1"}, {"id": 8, "value": "1/2"}])
    monkeypatch.setattr(address, "group", lambda sid, hid: "19.1")
    assert address.lookup("Хрещатик 1") == {"group": "19.1", "address": "вул. Хрещатик, 1"}
    monkeypatch.setattr(address, "streets", lambda q: [{"id": 1, "value": "вул. Українки Лесі"}, {"id": 2, "value": "бул. Українки Лесі"}])
    assert len(address.lookup("Лесі Українки 5")["choices"]) == 2
    monkeypatch.setattr(address, "houses", lambda sid, q: [{"id": 9, "value": "5"}])
    assert address.lookup("бульвар Лесі Українки 5")["group"] == "19.1"


def test_subscribe_by_group_and_address_without_storing_address():
    st = {"offset": 0, "subs": {}}
    now = utc("2026-12-16T18:00")
    r = handle("3.2", "42", st, GROUPS, now, FC, SCHED)
    assert st["subs"]["42"]["group"] == "3.2" and "черга 3.2" in r[-1]["text"].lower()
    assert "Ризик відключень понад графік: <b>середній</b>" in r[-1]["text"]
    r = handle("Хрещатик 1", "43", st, GROUPS, now, FC, SCHED, lookup=lambda t: {"group": "1.1", "address": "вул. Хрещатик, 1"})
    assert st["subs"]["43"]["group"] == "1.1" and "Хрещатик" not in str(st["subs"]["43"])
    assert "немає" in handle("99.9", "44", st, GROUPS, now, FC, SCHED)[0]["text"]
    handle("/stop", "42", st, GROUPS, now, FC, SCHED)
    assert "42" not in st["subs"]


def test_evening_once_then_on_change():
    st = {"offset": 0, "subs": {"1": {"group": "3.2", "sent": {}}}}
    n = notifications(st, utc("2026-12-16T17:00"), FC, SCHED)
    assert any("Завтра" in m["text"] and "15:00–19:00" in m["text"] for _, m in n)
    assert not [m for _, m in notifications(st, utc("2026-12-16T17:10"), FC, SCHED) if "Завтра" in m["text"]]
    changed = {"3.2": {**SCHED["3.2"], "2026-12-17": [[0, 120], [960, 1200]]}}
    n = notifications(st, utc("2026-12-16T18:00"), FC, changed)
    # лише змінені години: 15:00–16:00 світло повернули, 19:00–20:00 — забрали
    msg = [m["text"] for _, m in n if "змінили" in m["text"]]
    assert len(msg) == 1 and "Графік групи 3.2 змінили" in msg[0]
    assert "15:00–16:00: було без світла → стало <b>світло є</b>" in msg[0]
    assert "19:00–20:00: було світло є → стало <b>без світла</b>" in msg[0] and "00:00–02:00" not in msg[0]


def test_reminder_about_30_min_before_and_silent_at_night():
    st = {"offset": 0, "subs": {"1": {"group": "3.2", "sent": {"evening": "2026-12-17", "evening_hash": digest(SCHED["3.2"]["2026-12-17"])}}}}
    assert notifications(st, utc("2026-12-16T09:00"), FC, SCHED) == []            # за годину — рано
    n = notifications(st, utc("2026-12-16T09:32"), FC, SCHED)
    assert len(n) == 1 and "О 10:00 (через 28 хв)" in n[0][1]["text"] and not n[0][1]["silent"]
    assert notifications(st, utc("2026-12-16T09:42"), FC, SCHED) == []            # не повторюємо
    n = notifications(st, utc("2026-12-16T21:30"), FC, SCHED)
    assert "до 02:00" in n[0][1]["text"] and n[0][1]["silent"]                      # 22:00 → 02:00, одне ціле
    # 00:00 наступного дня — продовження, окремого нагадування немає
    assert all("О 00:00" not in m["text"] for _, m in notifications(st, utc("2026-12-16T23:35"), FC, SCHED))


def test_outages_merge_across_midnight():
    o = outages(SCHED["3.2"])
    assert [(a.strftime("%d %H:%M"), b.strftime("%d %H:%M")) for a, b in o] == [
        ("16 10:00", "16 14:00"), ("16 22:00", "17 02:00"), ("17 15:00", "17 19:00")]


def test_deep_link_from_site_subscribes():
    st = {"offset": 0, "subs": {}}
    r = handle("/start g3_2", "7", st, GROUPS, utc("2026-12-16T18:00"), FC, SCHED)
    assert st["subs"]["7"]["group"] == "3.2" and len(r) >= 2


def test_full_run_with_fake_telegram(tmp_path, monkeypatch):
    import json
    from src.bot import run as botrun
    sent, calls = [], {"n": 0}

    class FakeTG:
        def __init__(self, token): pass
        def call(self, method, **p):
            if method == "getUpdates":
                calls["n"] += 1
                return [] if calls["n"] > 1 else [{"update_id": 10, "message": {"chat": {"id": 5, "type": "private"}, "text": "3.2"}}]
            if method == "getMe":
                return {"username": "kpo_bot"}
        def send(self, chat, msg): sent.append((chat, msg["text"]))

    monkeypatch.setattr(botrun, "Telegram", FakeTG)
    monkeypatch.setattr(botrun, "STATE_PATH", tmp_path / "bot" / "state.enc")
    monkeypatch.setattr(botrun, "PUBLIC_PATH", tmp_path / "bot" / "public.json")
    monkeypatch.setattr(botrun, "schedules", lambda conn: SCHED)
    monkeypatch.setattr(botrun.db, "connect", lambda: __import__("contextlib").nullcontext(None))
    (tmp_path / "site").mkdir()
    (tmp_path / "site" / "data.json").write_text(json.dumps({"forecast": FC}), encoding="utf-8")
    r = botrun.run("tok", tmp_path / "site", now=utc("2026-12-16T18:00"))
    assert r["subs"] == 1 and sent and all(c == "5" for c, _ in sent)
    assert state.load(tmp_path / "bot" / "state.enc", "tok")["offset"] == 11
    assert json.loads((tmp_path / "bot" / "public.json").read_text())["username"] == "kpo_bot"
    sent.clear()
    botrun.run("tok", tmp_path / "site", now=utc("2026-12-16T18:10"))   # повторний запуск — без дублів
    assert sent == []


def test_status_today_recommends_only_upcoming_windows():
    from src.bot.run import day_message
    off = [[300, 600], [900, 1200]]                       # світло 00:00–05:00, 10:00–15:00, 20:00–24:00
    t = day_message("1.1", "2026-12-16", off, {}, "Сьогодні", after=7 * 60)
    assert "00:00–05:00" not in t.split("Без світла")[1].split("\n")[1] and "10:00–15:00" in t
    t = day_message("1.1", "2026-12-16", off, {}, "Сьогодні", after=12 * 60)
    assert "Найдовше світло далі: <b>20:00–24:00</b>" in t     # 4 год попереду довше за решту 12:00–15:00
    t = day_message("1.1", "2026-12-16", off, {}, "Сьогодні", after=21 * 60)
    assert "Світло зараз: <b>21:00–24:00</b>" in t


def test_telegram_retries_on_connection_reset(monkeypatch):
    import requests
    from src.bot import run as botrun
    calls = []
    class R:
        def json(self): return {"ok": True, "result": {"username": "x"}}
    def post(url, json, timeout):
        calls.append(1)
        if len(calls) < 3:
            raise requests.ConnectionError("reset")
        return R()
    monkeypatch.setattr(botrun.requests, "post", post)
    monkeypatch.setattr(botrun.time, "sleep", lambda s: None)
    assert botrun.Telegram("t").call("getMe") == {"username": "x"} and len(calls) == 3


def test_live_mode_answers_immediately_and_keeps_state(tmp_path, monkeypatch):
    from src.bot import live
    from src.bot import run as botrun
    sent, polls, t = [], [], {"now": 0.0}

    class FakeTG:
        def call(self, method, **p):
            polls.append(p)
            t["now"] += 30                       # кожне довге опитування «триває» 30 с
            if len(polls) == 1:
                return [{"update_id": 7, "message": {"chat": {"id": 9, "type": "private"}, "text": "/start g3_2"}}]
            return []
        def send(self, chat, msg): sent.append((chat, t["now"], msg["text"]))

    monkeypatch.setattr(live, "forecast", lambda: FC)
    monkeypatch.setattr(botrun, "schedules", lambda conn: SCHED)
    monkeypatch.setattr(live.db, "connect", lambda: __import__("contextlib").nullcontext(None))
    p = tmp_path / "state.enc"
    r = live.live("tok", 2, p, clock=lambda: t["now"], tg=FakeTG())
    assert sent and sent[0][0] == "9" and sent[0][1] == 30      # відповідь одразу після першого опитування
    assert polls[0]["timeout"] > 0 and r["replies"] == 1
    st = state.load(p, "tok")
    assert st["offset"] == 8 and st["subs"]["9"]["group"] == "3.2"


def test_commands_match_menu_and_description():
    from src.bot.run import handle, HELP, WELCOME
    st = {"subs": {}, "offset": 0}
    now = utc("2026-12-16T10:00")
    r = handle("/start", "1", st, set(SCHED), now, FC, SCHED)
    assert r[0]["text"] == WELCOME and "30 хв" in WELCOME and "не зберігаю" in WELCOME
    for cmd in ("/status", "/help", "/stop"):
        assert cmd in HELP                                   # усе, що є в меню BotFather
    assert handle("/help", "1", st, set(SCHED), now, FC, SCHED)[0]["text"] == HELP
    assert "/help@kyiv_power_bot" and handle("/help@kyiv_power_bot", "1", st, set(SCHED), now, FC, SCHED)[0]["text"] == HELP
    handle("3.2", "1", st, set(SCHED), now, FC, SCHED)
    again = handle("/start", "1", st, set(SCHED), now, FC, SCHED)[0]["text"]
    assert "чергу 3.2" in again and again != WELCOME          # повторний /start не вітається наново
    assert handle("/stop", "1", st, set(SCHED), now, FC, SCHED) and "1" not in st["subs"]


def test_status_says_what_is_now():
    """О 18:57 світло ще є до 19:00 — бот не має казати «вікон більше немає» без пояснення."""
    from src.bot.run import day_message
    off = [[0, 210], [600, 930], [1140, 1440]]
    m = day_message("1.1", "2026-12-16", off, {}, "Сьогодні", after=1137)
    assert "Зараз світло є — до <b>19:00</b>" in m and "Інших вікон" in m
    m = day_message("1.1", "2026-12-16", off, {}, "Сьогодні", after=1150)
    assert "Зараз світла немає — до <b>опівночі</b>" in m
    m = day_message("1.1", "2026-12-16", off, {}, "Сьогодні", after=700)
    assert "Зараз світла немає — до <b>15:30</b>" in m and "Найдовше світло далі" in m
    m = day_message("1.1", "2026-12-16", off, {}, "Сьогодні", after=300)
    assert "Світло зараз" in m and "Зараз світ" not in m          # без дубля


def test_house_needs_exact_match(monkeypatch):
    """YASNO шукає будинок за підрядком: на «1а» може повернути лише «11А» — це не та адреса."""
    from src.bot import address
    monkeypatch.setattr(address, "streets", lambda q: [{"id": 1, "value": "просп. Оболонський"}])
    monkeypatch.setattr(address, "houses", lambda sid, q: [{"id": 7, "value": "11А"}])
    monkeypatch.setattr(address, "group", lambda sid, hid: "7.1")
    r = address.lookup("просп. Оболонський 1а")
    assert "group" not in r and r["choices"] == ["просп. Оболонський, 11А"]
    monkeypatch.setattr(address, "houses", lambda sid, q: [{"id": 7, "value": "1А"}])
    assert address.lookup("Оболонський 1а")["group"] == "7.1"


def test_schedule_published_after_midnight_is_still_delivered():
    """Випадок 16→17.12: підписка вдень, графік на завтра YASNO дало лише о 00:15.
    Бот пообіцяв «надішлю, щойно з'явиться» — і має надіслати, хоч «завтра» вже стало «сьогодні»."""
    st = {"offset": 0, "subs": {}}
    no_tomorrow = {"3.2": {"2026-12-16": SCHED["3.2"]["2026-12-16"]}}
    r = handle("3.2", "9", st, GROUPS, utc("2026-12-16T13:19"), FC, no_tomorrow)
    assert "надішлю, щойно з'явиться" in r[-1]["text"]
    assert notifications(st, utc("2026-12-16T21:05"), FC, no_tomorrow) == []   # «завтра без графіка» вже було
    fc_next = {"target_date": "2026-12-18", "level": "low", "probability": 0.03}
    late = {"3.2": {"2026-12-17": [[420, 750], [960, 1320]]}}
    n = notifications(st, utc("2026-12-17T00:15"), fc_next, late)
    assert len(n) == 1 and "Сьогодні" in n[0][1]["text"] and "07:00–12:30" in n[0][1]["text"] and n[0][1]["silent"]
    assert notifications(st, utc("2026-12-17T00:25"), fc_next, late) == []      # без дублів
    changed = {"3.2": {"2026-12-17": [[420, 780], [960, 1320]]}}
    n = notifications(st, utc("2026-12-17T09:00"), fc_next, changed)
    assert len(n) == 1 and "Графік групи 3.2 змінили" in n[0][1]["text"] and "<b>Сьогодні" in n[0][1]["text"]
    assert "12:30–13:00: було світло є → стало <b>без світла</b>" in n[0][1]["text"] and not n[0][1]["silent"]


def test_old_state_format_is_migrated():
    """Стан живого підписника в старому форматі (evening/evening_hash) не губить обіцянку."""
    st = {"offset": 0, "subs": {"1": {"group": "3.2", "sent": {"evening": "2026-12-17", "evening_hash": digest(None)}}}}
    fc_next = {"target_date": "2026-12-18", "level": "low", "probability": 0.03}
    n = notifications(st, utc("2026-12-17T13:40"), fc_next, SCHED)
    assert len(n) == 1 and n[0][1]["text"].startswith("<b>Сьогодні") and "evening" not in st["subs"]["1"]["sent"]


def test_important_mode_skips_calm_evenings_but_keeps_changes_and_reminders():
    """Режим «лише важливе»: низький ризик — увечері тиша; зміна графіка, ріст ризику
    й нагадування за 30 хв — надсилаються."""
    st = {"offset": 0, "subs": {}}
    now = utc("2026-12-16T10:00")
    low = {**FC, "level": "low", "probability": 0.1}
    handle("3.2", "1", st, GROUPS, now, low, SCHED)
    r = handle("/important", "1", st, GROUPS, now, low, SCHED)[0]["text"]
    assert "лише важливе" in r and st["subs"]["1"]["mode"] == "important"
    st["subs"]["1"]["sent"] = {}                      # як у людини, що підписалась раніше
    # вечір, ризик низький — графік на завтра не надсилаємо
    assert not [m for _, m in notifications(st, utc("2026-12-16T17:00"), low, SCHED) if "Завтра" in m["text"]]
    # YASNO змінило графік на завтра — пишемо
    changed = {"3.2": {**SCHED["3.2"], "2026-12-17": [[0, 120], [960, 1200]]}}
    n = notifications(st, utc("2026-12-16T18:00"), low, changed)
    assert any("Графік групи 3.2 змінили" in m["text"] and "<b>Завтра" in m["text"] for _, m in n)
    # ризик зріс до середнього — пишемо один раз
    n = notifications(st, utc("2026-12-16T19:00"), FC, changed)
    assert [m for _, m in n if "Ризик зріс" in m["text"] and "середній" in m["text"]]
    assert not [m for _, m in notifications(st, utc("2026-12-16T19:10"), FC, changed) if "Ризик зріс" in m["text"]]
    # нагадування перед відключенням лишаються (сьогодні 10:00 за графіком → о 09:35)
    n = notifications(st, utc("2026-12-16T09:35"), low, SCHED)
    assert any("⏰" in m["text"] for _, m in n)


def test_important_mode_sends_medium_risk_evening_and_survives_group_change():
    st = {"offset": 0, "subs": {}}
    now = utc("2026-12-16T10:00")
    handle("3.2", "1", st, GROUPS, now, FC, SCHED)
    handle("/important", "1", st, GROUPS, now, FC, SCHED)
    st["subs"]["1"]["sent"] = {}
    n = notifications(st, utc("2026-12-16T17:00"), FC, SCHED)   # ризик середній — вечірнє повідомлення є
    assert any(m["text"].startswith("<b>Завтра") for _, m in n)
    r = handle("1.1", "1", st, GROUPS, now, FC, SCHED)[0]["text"]
    assert st["subs"]["1"]["mode"] == "important" and "лише важливе" in r     # нова черга не скидає режим
    assert "мовчки" not in r
    handle("/all", "1", st, GROUPS, now, FC, SCHED)
    assert "mode" not in st["subs"]["1"]
    assert "Спершу" in handle("/important", "2", st, GROUPS, now, FC, SCHED)[0]["text"]


def test_schedule_diff_shows_only_changed_hours():
    from src.bot.run import schedule_diff
    old = [[600, 840], [1320, 1440]]                     # 10:00–14:00, 22:00–24:00
    new = [[660, 900], [1320, 1440]]                     # зсув на годину; нічне — без змін
    assert schedule_diff(old, new) == [(600, 660, True, False), (840, 900, False, True)]
    assert schedule_diff(old, old) == []                 # однакові — різниці немає
    assert schedule_diff([], [[0, 120]]) == [(0, 120, False, True)]
    assert schedule_diff([[0, 120]], []) == [(0, 120, True, False)]
    # сусідні відрізки з однаковою зміною зливаються в один
    assert schedule_diff([[0, 60], [60, 120]], []) == [(0, 120, True, False)]


def test_change_alert_once_rate_limited_and_can_be_turned_off():
    st = {"offset": 0, "subs": {}}
    handle("3.2", "1", st, GROUPS, utc("2026-12-16T17:00"), FC, SCHED)   # бачив обидва дні
    v1 = {"3.2": {**SCHED["3.2"], "2026-12-17": [[0, 120], [960, 1200]]}}
    n = notifications(st, utc("2026-12-16T18:00"), FC, v1)
    assert len([m for _, m in n if "змінили" in m["text"]]) == 1 and "Оновлено о 18:00" in n[-1][1]["text"]
    # графік не змінився — повторно не пишемо
    assert not [m for _, m in notifications(st, utc("2026-12-16T18:03"), FC, v1) if "змінили" in m["text"]]
    # ще дві зміни за 10 хв: одразу — тиша, через 10 хв — одне повідомлення з різницею від v1
    v2 = {"3.2": {**SCHED["3.2"], "2026-12-17": [[0, 120], [1020, 1200]]}}
    v3 = {"3.2": {**SCHED["3.2"], "2026-12-17": [[0, 180], [1020, 1200]]}}
    assert notifications(st, utc("2026-12-16T18:05"), FC, v2) == []
    assert notifications(st, utc("2026-12-16T18:08"), FC, v3) == []
    n = notifications(st, utc("2026-12-16T18:11"), FC, v3)
    assert len(n) == 1
    t = n[0][1]["text"]
    assert "16:00–17:00: було без світла → стало <b>світло є</b>" in t and "02:00–03:00: було світло є → стало <b>без світла</b>" in t
    # вимкнули — зміни лише запам'ятовуємо; увімкнули — пишемо знову, без «старих» змін
    assert "більше не писатиму" in handle("/changes_off", "1", st, GROUPS, utc("2026-12-16T18:40"), FC, v3)[0]["text"]
    v4 = {"3.2": {**SCHED["3.2"], "2026-12-17": [[0, 180]]}}
    assert notifications(st, utc("2026-12-16T18:50"), FC, v4) == []
    handle("/changes_on", "1", st, GROUPS, utc("2026-12-16T18:55"), FC, v4)
    assert notifications(st, utc("2026-12-16T19:10"), FC, v4) == []
    v5 = {"3.2": {**SCHED["3.2"], "2026-12-17": [[0, 240]]}}
    n = notifications(st, utc("2026-12-16T19:20"), FC, v5)
    assert len(n) == 1 and "03:00–04:00: було світло є → стало <b>без світла</b>" in n[0][1]["text"]
    assert "/changes_off" in handle("/help", "1", st, GROUPS, utc("2026-12-16T19:30"), FC, v5)[0]["text"]


def test_change_alert_uses_time_when_yasno_changed(tmp_path):
    """«Оновлено о» — час знімка YASNO зі зміною, а не коли бот її помітив."""
    import sqlite3
    from src.bot.run import schedule_time
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE schedule_snapshots (ts_fetched TEXT, raw_path TEXT, content_hash TEXT, changed INTEGER)")
    conn.executemany("INSERT INTO schedule_snapshots VALUES (?, '', '', ?)",
                     [("2026-12-16T15:52:00Z", 1), ("2026-12-16T16:02:00Z", 0)])
    upd = schedule_time(conn)
    assert upd == utc("2026-12-16T17:52")
    st = {"offset": 0, "subs": {}}
    handle("3.2", "1", st, GROUPS, utc("2026-12-16T17:00"), FC, SCHED)
    v1 = {"3.2": {**SCHED["3.2"], "2026-12-17": [[0, 120], [960, 1200]]}}
    n = notifications(st, utc("2026-12-16T18:04"), FC, v1, upd)
    assert "Оновлено о 17:52" in n[0][1]["text"]
