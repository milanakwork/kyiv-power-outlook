"""Тривоги в реальному часі з каналу КМДА і склейка з датасетом."""
from __future__ import annotations

from datetime import datetime, timezone

from src import db
from src.collectors import sirens, telegram
from src.processing import live_alerts as la

UTC = timezone.utc


def post(pid, ts, text):
    return {"channel": "KyivCityOfficial", "post_id": pid, "posted_at": ts, "text": text}


def test_from_posts_pairs_start_and_end():
    ivs = la.from_posts([
        ("2026-12-14T09:55:00Z", "🔴 УВАГА! У Києві оголошена ракетна загроза!"),
        ("2026-12-14T10:20:00Z", "🟡 УВАГА! У Києві оголошена нова загроза – дронова небезпека!"),
        ("2026-12-14T10:25:00Z", "❕Відбій повітряної тривоги!"),
        ("2026-12-14T11:00:00Z", "Ярмарки в Києві"),
        ("2026-12-15T08:52:00Z", "🟡 УВАГА! У Києві оголошена дронова небезпека!"),
    ])
    assert len(ivs) == 2
    assert ivs[0]["red"] and ivs[0]["end"] == datetime(2026, 12, 14, 10, 25, tzinfo=UTC)
    assert ivs[1]["end"] is None and not ivs[1]["red"]


def test_dataset_then_kmda(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    # датасет покриває 14.12 (за Києвом); 15.12 — лише КМДА
    sirens.store(conn, [{"started_at": "2026-12-14T18:00:27Z", "finished_at": "2026-12-14T18:30:41Z",
                         "level": "oblast", "alert_level": "red"}])
    telegram.store(conn, [
        post(1, "2026-12-14T18:00:00Z", "УВАГА! У Києві оголошена ракетна загроза!"),   # дубль датасету — не рахуємо
        post(2, "2026-12-14T18:30:00Z", "Відбій повітряної тривоги!"),
        post(3, "2026-12-15T08:52:00Z", "УВАГА! У Києві оголошена дронова небезпека!"),
        post(4, "2026-12-15T09:02:00Z", "Відбій повітряної тривоги!"),
        post(5, "2026-12-15T17:00:00Z", "УВАГА! У Києві оголошена дронова небезпека!"),
    ])
    now = datetime(2026, 12, 15, 17, 20, tzinfo=UTC)
    n, minutes, red = la.summary(conn, now)
    assert n == 3 and red == 1 and minutes == 30 + 10 + 20  # датасет 30 хв, КМДА 10 + 20 (триває)
    assert la.current(conn, now) == {"since": "2026-12-15T17:00:00Z", "red": False}
    assert la.current(conn, datetime(2026, 12, 15, 12, tzinfo=UTC)) is None
