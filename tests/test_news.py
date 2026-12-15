"""Новини про удари по енергетиці: що рахуємо, що відкидаємо, і без «підглядання»."""
from __future__ import annotations

from datetime import datetime, timezone

from src import db
from src.collectors import telegram
from src.processing import news


def test_classify():
    c = news.classify
    assert c("Російські війська атакували Херсонську ТЕЦ, спричинивши пожежу.")["scope"] == "ukraine"
    assert c("Внаслідок атаки на Київ пошкоджено ТЕЦ, частина Лівого берега без світла.")["scope"] == "kyiv"
    assert c("На Київщині через удар по енергетичній інфраструктурі знеструмлено 20 тисяч абонентів.")["scope"] == "kyiv_region"
    assert c("Вночі в Тульській області Росії безпілотники уразили завод.") is None          # удар по Росії
    assert c("ВАКС передала заставу за ексміністра енергетики в АРМА.") is None              # суд, не удар
    assert c("У Києві на Троєщині не буде гарячої води через ремонт на ТЕЦ.") is None        # ремонт, не атака


def test_features_only_use_past_news(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    telegram.store(conn, [
        {"channel": "suspilne_kyiv", "post_id": 1, "posted_at": "2026-12-14T03:00:00Z",
         "text": "Внаслідок атаки на Київ пошкоджено ТЕЦ."},
        {"channel": "ukrpravda_news", "post_id": 2, "posted_at": "2026-12-15T19:00:00Z",   # після прогнозу
         "text": "РФ атакувала енергетику Львівщини."},
    ])
    k, ua = news.features(conn, datetime(2026, 12, 15, 18, tzinfo=timezone.utc))
    assert k == 1.0 and ua == 0.0
    k2, _ = news.features(conn, datetime(2026, 12, 17, 18, tzinfo=timezone.utc))
    assert k2 == 0.0  # старше за 48 год


def test_weather_damage_is_not_an_attack():
    assert news.classify("Через сильний вітер дерева падали на лінії електромереж, це призвело до пошкоджень.") is None
    assert news.classify("Вночі Сили оборони завдали ударів по 9 електропідстанціях на тимчасово окупованих територіях.") is None


def test_media_posts_do_not_leak_into_official_signals_or_labels(tmp_path):
    from src.processing import announcements, outcomes_from_telegram as oft
    conn = db.connect(tmp_path / "t.db")
    telegram.store(conn, [{"channel": "suspilne_kyiv", "post_id": 9, "posted_at": "2026-12-15T10:00:00Z",
                           "text": "У Києві застосовуються екстрені відключення після атаки на енергетику."}])
    off = announcements.official(conn, datetime(2026, 12, 15, 18, tzinfo=timezone.utc),
                                 datetime(2026, 12, 16).date())
    assert not off["emergency"] and not off["damage"]
    assert oft.candidates(conn, "2026-12-14", "2026-12-16") == []


def test_site_news_has_no_object_names(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    telegram.store(conn, [
        {"channel": "suspilne_kyiv", "post_id": 1, "posted_at": "2026-12-15T08:00:00Z",
         "text": "Після ударів по столичних ТЕЦ-6 і ТЕЦ-5 частина Лівого берега знеструмлена."},
        {"channel": "suspilne_kyiv", "post_id": 2, "posted_at": "2026-12-15T09:00:00Z",   # та сама подія — дубль
         "text": "У Києві після атаки на енергетику знеструмлено частину Лівого берега."},
    ])
    items = news.latest(conn, datetime(2026, 12, 15, 18, tzinfo=timezone.utc))
    assert len(items) == 1 and items[0]["count"] == 2
    assert items[0]["summary"] == "Удар по енергетиці, є знеструмлення" and items[0]["scope"] == "kyiv"
    assert "quote" not in items[0] and not news.NAMED.search(str(items[0]))


def test_official_quote_with_object_name_is_generalised(tmp_path):
    from src.processing import announcements
    conn = db.connect(tmp_path / "t.db")
    telegram.store(conn, [{"channel": "Ukrenergo", "post_id": 5, "posted_at": "2026-12-15T08:00:00Z",
                           "text": "Внаслідок атаки пошкоджено ТЕЦ у Києві, є знеструмлення споживачів у Києві."}])
    off = announcements.official(conn, datetime(2026, 12, 15, 18, tzinfo=timezone.utc), datetime(2026, 12, 16).date())
    if off["damage"]:
        assert not news.NAMED.search(off["damage"]["quote"])
