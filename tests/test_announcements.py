"""Тести офіційних повідомлень: розбір сторінки Telegram і правила для Укренерго й КМДА."""
from __future__ import annotations

from datetime import date, datetime, timezone

from src import db
from src.collectors import telegram
from src.processing import announcements as a

PLAN = """❗️Інформація про обмеження споживання
Завтра, 16 грудня, у більшості областей цілодобово діятимуть планові відключення електроенергії:
• для всіх категорій споживачів — графіки погодинних відключень (від 0,5 до 3.5 черг)."""
ATTACK = ("Протягом минулої ночі ворог здійснював масовані атаки. Внаслідок обстрілів станом на ранок "
          "знеструмлена частина споживачів у м. Києві, Київській, Волинській областях.")
EMERG = "Через складну ситуацію в енергосистемі – у Києві та частині Київської області застосовані аварійні відключення."
PAGE = """<div class="tgme_widget_message" data-post="Ukrenergo/5741">
<div class="tgme_widget_message_text js-message_text" dir="auto">Завтра, 16 грудня<br/>графіки (від 1 до 2 черг) &amp; ще</div>
<time datetime="2026-12-15T17:45:22+00:00" class="time">17:45</time></div>
<div class="tgme_widget_message" data-post="Ukrenergo/5742"><time datetime="2026-12-15T18:00:00+00:00"></time></div>"""


def test_parse_page():
    posts = telegram.parse(PAGE)
    assert posts == [{"channel": "Ukrenergo", "post_id": 5741, "posted_at": "2026-12-15T17:45:22Z",
                      "text": "Завтра, 16 грудня\nграфіки (від 1 до 2 черг) & ще"}]  # допис без тексту пропущено


def test_plan_for_tomorrow():
    p = a.plan_for_tomorrow(PLAN, "2026-12-15T17:45:22Z")
    assert p == {"date": "2026-12-16", "outages": True, "queues_min": 0.5, "queues_max": 3.5}
    assert a.plan_for_tomorrow("Завтра, 1 січня, відключення не застосовуватимуться.", "2026-12-31T18:00:00Z") == \
        {"date": "2027-01-01", "outages": False, "queues_min": 0.0, "queues_max": 0.0}
    assert a.plan_for_tomorrow(ATTACK, "2026-12-15T08:00:00Z") is None


def test_kyiv_facts():
    assert a.kyiv_facts(ATTACK)["damage"].startswith("Внаслідок обстрілів")
    assert a.kyiv_facts(EMERG)["emergency"] == EMERG
    assert a.kyiv_facts("На Харківщині діють аварійні відключення.") == {"damage": None, "emergency": None}
    back = "Київ та область поступово повертаються до погодинних знеструмлень за графіками, аварійні відключення скасовують."
    assert a.kyiv_facts(back)["emergency"] is None


def test_official_sees_only_the_past(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    telegram.store(conn, [
        {"channel": "Ukrenergo", "post_id": 1, "posted_at": "2026-12-15T08:00:00Z", "text": ATTACK},
        {"channel": "Ukrenergo", "post_id": 2, "posted_at": "2026-12-15T17:45:00Z", "text": PLAN},
    ])
    before = a.official(conn, datetime(2026, 12, 15, 12, tzinfo=timezone.utc), date(2026, 12, 16))
    assert before["plan"] is None and before["damage"]["link"] == "https://t.me/Ukrenergo/1"
    after = a.official(conn, datetime(2026, 12, 15, 18, tzinfo=timezone.utc), date(2026, 12, 16))
    assert after["plan"]["queues_max"] == 3.5 and after["plan"]["source"] == "Укренерго"


def test_formula_uses_official_signals():
    from src.forecast import model
    p0, _ = model.score(model.Signals(t_min=0))
    p1, parts = model.score(model.Signals(t_min=0, plan_queues_max=3.5, kyiv_damage=True))
    assert p1 > p0 and parts["official"] > 0 and parts["damage"] > 0


def test_plan_without_word_tomorrow():
    """24.12.2026 Укренерго написало план без «Завтра,» і з крапкою в числі черг."""
    text = ("Знаємо, як усім хочеться провести Різдво з рідними. 25 грудня у більшості областей України протягом "
            "усієї доби діятимуть: графіки погодинних відключень — від 0.5 до 3.5 черги залежно від регіону.")
    assert a.plan_for_tomorrow(text, "2026-12-24T17:07:56Z") == \
        {"date": "2026-12-25", "outages": True, "queues_min": 0.5, "queues_max": 3.5}
    # та сама дата, але допис учорашній або без слів про план — не план на завтра
    assert a.plan_for_tomorrow(text, "2026-12-23T17:00:00Z") is None
    assert a.plan_for_tomorrow("25 грудня ворог атакував енергетику Києва.", "2026-12-24T17:00:00Z") is None
