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

CREATE TABLE IF NOT EXISTS alerts (
    id           INTEGER PRIMARY KEY,
    ts_fetched   TEXT NOT NULL,
    region       TEXT,
    alert_type   TEXT,
    started_at   TEXT,
    finished_at  TEXT
);

CREATE TABLE IF NOT EXISTS reports_raw (
    id           INTEGER PRIMARY KEY,
    report_date  TEXT NOT NULL,
    source_url   TEXT,
    file_path    TEXT,
    text         TEXT
);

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

CREATE TABLE IF NOT EXISTS outcomes (
    date            TEXT PRIMARY KEY,
    regime          TEXT,
    emergency_flag  INTEGER,
    source          TEXT,
    note            TEXT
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
    conn.executescript(SCHEMA)
    return conn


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
