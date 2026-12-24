"""SQLite-схема за розділом 6.1 плану.

Час завжди зберігається в UTC у форматі ISO 8601 (рядок). Перетворення в
Europe/Kyiv робимо лише під час підрахунку ознак, щоб не плутатися з переходом
на літній час.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from src import config

SCHEMA = """
-- Журнал кожного запиту до будь-якого джерела: і вдалого, і з помилкою.
-- Звідси рахуємо пропущені години (метрика «пропусків менше 5%»).
CREATE TABLE IF NOT EXISTS fetch_log (
    id           INTEGER PRIMARY KEY,
    source       TEXT NOT NULL,          -- yasno | weather | alerts
    ts_fetched   TEXT NOT NULL,
    ok           INTEGER NOT NULL,       -- 1 = успіх, 0 = помилка
    http_status  INTEGER,
    error        TEXT,
    raw_path     TEXT
);

CREATE TABLE IF NOT EXISTS schedule_snapshots (
    id                 INTEGER PRIMARY KEY,
    ts_fetched         TEXT NOT NULL,
    raw_path           TEXT NOT NULL,
    content_hash       TEXT NOT NULL,    -- хеш графіків без поля updatedOn
    changed            INTEGER NOT NULL, -- 1, якщо графік відрізняється від попереднього знімка
    n_groups           INTEGER,
    statuses_today     TEXT,             -- унікальні значення status через кому, як є
    statuses_tomorrow  TEXT,
    slot_types         TEXT,             -- унікальні type слотів через кому, як є
    updated_on_max     TEXT
);
CREATE INDEX IF NOT EXISTS ix_snap_ts ON schedule_snapshots(ts_fetched);

-- Тривоги з історії alerts.in.ua (/v1/regions/{uid}/alerts/month_ago.json).
-- Один рядок на тривогу (alert_id від API). Повторні завантаження оновлюють
-- рядок: тривога, що була активною, пізніше отримає finished_at.
CREATE TABLE IF NOT EXISTS alerts (
    alert_id        INTEGER PRIMARY KEY,
    location_uid    TEXT,
    location_title  TEXT,
    location_type   TEXT,
    location_oblast TEXT,
    alert_type      TEXT,
    alert_level     TEXT,
    started_at      TEXT,
    finished_at     TEXT,
    updated_at      TEXT,
    notes           TEXT,
    first_seen      TEXT NOT NULL,
    last_seen       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_alerts_started ON alerts(started_at);

-- Окремі загрози в межах тривоги. Для м. Київ одна загроза приходить окремим
-- елементом на кожен район з тим самим id, тому ключ (threat_id, location_uid).
CREATE TABLE IF NOT EXISTS alert_threats (
    threat_id       INTEGER NOT NULL,
    location_uid    TEXT NOT NULL,
    alert_id        INTEGER NOT NULL,
    threat_type     TEXT,
    level           TEXT,
    started_at      TEXT,
    finished_at     TEXT,
    source_message  TEXT,
    PRIMARY KEY (threat_id, location_uid)
);

CREATE TABLE IF NOT EXISTS alert_level_history (
    alert_id     INTEGER NOT NULL,
    level        TEXT,
    started_at   TEXT NOT NULL,
    finished_at  TEXT,
    PRIMARY KEY (alert_id, started_at)
);

-- Пункти незламності (публічні місця, де можна підзарядитися). Повна заміна раз на добу.
CREATE TABLE IF NOT EXISTS places (
    id          TEXT PRIMARY KEY,
    fetched_at  TEXT NOT NULL,
    data        TEXT NOT NULL
);

-- Кафе й ТРЦ з OpenStreetMap: генератор не перевірено, на карті позначені окремо.
CREATE TABLE IF NOT EXISTS osm_places (
    id          TEXT PRIMARY KEY,
    fetched_at  TEXT NOT NULL,
    data        TEXT NOT NULL
);

-- Дописи офіційних Telegram-каналів (Укренерго, КМДА): сирий текст.
CREATE TABLE IF NOT EXISTS tg_posts (
    channel    TEXT NOT NULL,
    post_id    INTEGER NOT NULL,
    posted_at  TEXT NOT NULL,
    text       TEXT NOT NULL,
    PRIMARY KEY (channel, post_id)
);
CREATE INDEX IF NOT EXISTS tg_posts_time ON tg_posts (posted_at);

CREATE TABLE IF NOT EXISTS reports_raw (
    id           INTEGER PRIMARY KEY,
    report_date  TEXT NOT NULL,
    source_url   TEXT,
    file_path    TEXT,
    text         TEXT
);
-- Одне зведення на дату: повторне завантаження оновлює рядок, а не дублює.
CREATE UNIQUE INDEX IF NOT EXISTS reports_raw_date ON reports_raw (report_date);

CREATE TABLE IF NOT EXISTS events (
    id                INTEGER PRIMARY KEY,
    report_date       TEXT NOT NULL,
    event_type        TEXT,
    severity          TEXT,
    region            TEXT,
    summary           TEXT,
    source_quote_ref  TEXT
);

-- Кожен випуск прогнозу погоди окремо: ознаки беруть прогноз, зроблений
-- ДО дня, який передбачаємо, а не фактичну погоду (захист від витоку даних).
CREATE TABLE IF NOT EXISTS weather_daily (
    date                TEXT NOT NULL,
    forecast_issued_at  TEXT NOT NULL,
    t_min               REAL,
    t_max               REAL,
    precipitation_sum   REAL,
    wind_speed_max      REAL,
    cloud_cover_mean    REAL,
    PRIMARY KEY (date, forecast_issued_at)
);

-- Тривоги в Києві з відкритого датасету (Vadimkin, MIT). Час UTC.
CREATE TABLE IF NOT EXISTS sirens (
    started_at   TEXT PRIMARY KEY,
    finished_at  TEXT,
    level        TEXT,                -- oblast | raion | volunteer (заповнена прогалина)
    alert_level  TEXT                 -- red | yellow | NULL (до вересня 2026 невідомо)
);

CREATE TABLE IF NOT EXISTS outcomes (
    date            TEXT PRIMARY KEY,
    regime          TEXT,
    emergency_flag  INTEGER,
    source          TEXT,
    note            TEXT
);

-- Тип дня в Києві (src/processing/day_types.py): екстрені / графіки / без відключень /
-- невідомо / тихо. hours — вікно, коли графіки можуть діяти (по країні), а не години без світла.
CREATE TABLE IF NOT EXISTS day_types (
    date     TEXT PRIMARY KEY,
    type     TEXT NOT NULL,
    hours    REAL,
    queues   REAL,
    source   TEXT,
    link     TEXT,
    plan_eve   INTEGER,          -- графіки на цей день оголосили до 20:00 напередодні
    plan_hours REAL              -- вікно з того плану, год
);

CREATE TABLE IF NOT EXISTS features_daily (
    date  TEXT PRIMARY KEY
    -- колонки ознак додамо на етапі 4, коли побачимо реальні дані
);

CREATE TABLE IF NOT EXISTS forecasts (
    id             INTEGER PRIMARY KEY,
    issued_at      TEXT NOT NULL,
    target_date    TEXT NOT NULL,
    risk_level     TEXT,
    probability    REAL,
    explanation    TEXT,
    model_version  TEXT
);
"""


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or config.DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    _migrate(conn)
    conn.executescript(SCHEMA)
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Перша версія таблиці alerts (15.12.2026) мала іншу структуру й так і
    лишилася порожньою. Видаляємо її, лише якщо вона справді порожня."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(alerts)")}
    if cols and "alert_id" not in cols:
        n = conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]
        if n:
            raise RuntimeError("стара таблиця alerts містить дані: потрібна ручна міграція")
        conn.execute("DROP TABLE alerts")
        conn.commit()


def log_fetch(
    conn: sqlite3.Connection,
    source: str,
    ts_fetched: str,
    ok: bool,
    http_status: int | None = None,
    error: str | None = None,
    raw_path: str | None = None,
) -> None:
    conn.execute(
        "INSERT INTO fetch_log (source, ts_fetched, ok, http_status, error, raw_path)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (source, ts_fetched, int(ok), http_status, error, raw_path),
    )
    conn.commit()
