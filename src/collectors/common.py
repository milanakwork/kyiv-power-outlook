"""Спільне для всіх колекторів: HTTP із повторами, час, збереження сирих відповідей."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from src import config

log = logging.getLogger(__name__)


class FetchError(Exception):
    def __init__(self, message: str, http_status: int | None = None):
        super().__init__(message)
        self.http_status = http_status


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch(url: str, *, params=None, headers=None) -> requests.Response:
    """GET із таймаутом і кількома спробами. Повторюємо лише те, що може минути
    саме (мережа, 429, 5xx); помилку 4xx повторювати безглуздо."""
    hdrs = {"User-Agent": config.USER_AGENT, **(headers or {})}
    last: FetchError | None = None
    for attempt in range(1, config.HTTP_RETRIES + 1):
        try:
            resp = requests.get(url, params=params, headers=hdrs, timeout=config.HTTP_TIMEOUT)
        except requests.RequestException as exc:
            last = FetchError(f"мережа: {exc}")
        else:
            if resp.ok:
                return resp
            last = FetchError(f"HTTP {resp.status_code}", resp.status_code)
            if resp.status_code < 500 and resp.status_code != 429:
                raise last
        if attempt < config.HTTP_RETRIES:
            wait = 2 ** attempt  # 2 с, 4 с
            log.warning("спроба %d не вдалася (%s), чекаю %d с", attempt, last, wait)
            time.sleep(wait)
    assert last is not None
    raise last


def save_raw(source: str, ts: datetime, body: bytes, ext: str = "json") -> Path:
    """data/raw/<source>/YYYY-MM-DD/YYYY-MM-DDTHH-MM-SSZ.<ext>"""
    folder = config.RAW_DIR / source / ts.strftime("%Y-%m-%d")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{ts.strftime('%Y-%m-%dT%H-%M-%SZ')}.{ext}"
    path.write_bytes(body)
    return path


def rel(path: Path) -> str:
    """Шлях відносно DATA_DIR: так база не прив'язана до конкретного комп'ютера."""
    try:
        return str(path.relative_to(config.DATA_DIR))
    except ValueError:
        return str(path)
