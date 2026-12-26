"""Сторінка змістовна й без JavaScript (src/prerender.py)."""
import json
import re

from src.prerender import load_tips, prerender, tips_html

PAGE = open("site/index.html", encoding="utf-8").read()
DATA = {
    "forecast": {"target_date": "2026-12-17", "probability": 0.03, "level": "low",
                 "hint": "Графік, найімовірніше, втримається.", "advice": "Плануйте день за графіком."},
    "week": {"days": [{"date": "2026-12-17", "p": 0.03, "interval": [0, 0.05], "level": "low", "t_min": 0.4, "main": True},
                      {"date": "2026-12-18", "p": 0.3, "interval": None, "level": "medium", "t_min": None}],
             "week": {"level": "low", "p": 0.157}},
    "track": {"checked": 0},
    "backtest": {"n": 90, "period": ["2026-01-01", "2026-03-31"], "model_version": "v2",
                 "formula": {"recall": 0.6, "precision": 0.5, "brier": 0.08, "events": 19},
                 "inertia": {"recall": 0.9, "precision": 0.8, "brier": 0.07}},
    "bot": "kyiv_power_bot",
}


def text(html):
    """Що бачить читалка без скриптів."""
    html = re.sub(r"(?s)<(script|style|svg)\b.*?</\1>", " ", html)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_main_numbers_in_html_without_js():
    out = prerender(PAGE, DATA)
    t = text(out)
    assert "Завтра, четвер, 17 грудня" in t
    assert "Низький" in t and "≈3%" in t and "Заряджай за графіком." in t
    assert '<section id="week" class="card week">' in out            # тиждень не схований
    assert "пʼятниця" in t and "30%" in t and "Середній" in t
    assert "Бектест walk-forward, 90 днів" in t                       # «Для тих, хто любить цифри» не порожній
    assert 'id="tg-top" href="https://t.me/kyiv_power_bot"' in out
    assert out.count("kyiv_power_bot?") + out.count('id="tg-top"') >= 1 and 'class="tg"' not in out   # один блок бота


def test_no_empty_or_misleading_markup():
    out = prerender(PAGE, DATA)
    assert not re.search(r"<i[ >]", out)                 # курсив читалки показують зірочками
    assert "<text" not in out                            # «z z» котика були текстом
    assert 'href="#"' not in out                         # кнопки нікуди не ведуть
    assert re.search(r'<p id="nerd">\s*</p>', out) is None


def test_without_data_page_is_unchanged_but_safe():
    assert prerender(PAGE, {}) .count("<section") == PAGE.count("<section")


def test_no_dash_placeholders_without_js():
    """Прочерки-заглушки бачили пошуковики, прев'ю посилань і люди з повільним інтернетом."""
    f = {**DATA["forecast"], "official": {"plan": {"outages": True, "queues_min": 0.5, "queues_max": 3.0}}}
    out = prerender(PAGE, {**DATA, "forecast": f, "weather": {"t_min": 1.4, "t_max": 3.5},
                           "next_update_at": "2026-12-20T10:26:00Z"})
    assert re.findall(r'id="([\w-]+)"[^>]*>—<', out) == []
    t = text(out)
    assert "о 12:26" in t and "від 0,5 до 3 черг" in t and "≈3%" in t


def test_week_basis_is_not_an_empty_heading():
    from src.prerender import week_basis
    w = {"state": {"emergency_today": False, "emergency_days_week": 2, "days_since": 5},
         "days": [{"h": 1, "skill": 0.4}, {"h": 2, "skill": 0.2}, {"h": 3, "skill": 0.1}, {"h": 7, "skill": 0.02}]}
    state, skill = week_basis(w)
    assert "2 дні з екстреними; останні були 5 днів тому" in state
    # Brier skill з історії не показуємо поряд із recall живих днів: інша метрика, інші дні
    assert "40" not in skill and "оцінимо, коли буде 30+ перевірених днів (зараз — 0)" in skill
    assert "recall" in week_basis(w, 31)[1] and "31 перевірених" in week_basis(w, 31)[1]
    assert week_basis({}) == ("", "")


def test_bot_goes_after_the_answers():
    assert PAGE.index('id="level"') < PAGE.index('id="hours"') < PAGE.index('id="tg-top"')


def test_main_blocks_are_open():
    """Суть сайту видно одразу: у згорнутому лише пошук адреси, джерела й докладні цифри."""
    opened = re.sub(r"(?s)<details\b.*?</details>", "", PAGE)
    for el in ("percent", "advice", "reasons", "hours", "windows", "wk-days", "tm-sum-h", "map", "days", "how", "state", "about"):
        assert f'id="{el}"' in opened, el
    assert "<details open" not in PAGE


def test_tips_follow_level_from_tips_file():
    """«Що робити сьогодні»: поради для рівня — з site/tips.json, жирний заголовок + речення, посилання на мапу."""
    page = ('<div class="advice" id="advice-card" data-level="low"><span id="advice-h"></span><ul id="advice"></ul>'
            '<script type="application/json" id="tips-data"></script></div>')
    f = {"level": "high", "target_date": "2026-12-22", "probability": 0.7}
    out = prerender(page, {"forecast": f})
    assert 'data-level="high"' in out and "Що робити сьогодні" in out
    assert out.count("<li>") == 3 and "<b>Збережи все для пар і дедлайнів офлайн.</b>" in out
    assert '<a href="#charge">пункт незламності</a>' in out
    data = json.loads(re.search(r'id="tips-data">(.*?)</script>', out, re.S).group(1))
    assert data["special"]["tips"][0]["title"] == "Не покладайся на графік."


def test_tips_file_is_complete():
    tips = load_tips()
    for lv in ("low", "medium", "high"):
        assert 1 <= len(tips[lv]) <= 3 and all(t["title"] and t["text"] for t in tips[lv])
    assert 1 <= len(tips["special"]["tips"]) <= 3 and tips["special"]["note"]
    assert 0 <= tips["plan_deadline_hour"] <= 23 and tips["week_note"]
    assert tips_html([{"title": "<x>", "text": "a & b"}]) == "<li><b>&lt;x&gt;</b> <span>a &amp; b</span></li>"


def test_plan_shows_hours_without_power():
    """Черг шість: 3,5 черги одночасно ≈ 14 год без світла на добу для однієї групи."""
    plan = {"outages": True, "queues_min": 0.5, "queues_max": 3.5}
    html = prerender(PAGE, {**DATA, "forecast": {**DATA["forecast"], "official": {"plan": plan}}})
    assert "від 0,5 до 3,5 черги — це до ≈14 год без світла на добу" in html
