"""Зведення Міненерго «Ситуація в енергосистемі на <дата>» (PDF).

Навіщо: це єдине відкрите джерело, з якого можна відновити історію
«чи були в Києві екстрені відключення» за дні ДО початку нашого збору.
Без цієї історії модель нема на чому навчити й перевірити.

Як знаходимо файли. Каталог зведень на mev.gov.ua закритий перевіркою
«чи ви не бот» (Cloudflare), і обходити її ми не будемо. Натомість беремо
список адрес з відкритого індексу Wayback Machine (CDX API) і завантажуємо
сам PDF: спершу з mev.gov.ua, а якщо не вийшло — архівну копію.
Обмеження: у список потрапляють лише ті дні, які архів колись зберіг.

    python -m src.collectors.reports 2026-01 2026-12   # дозбирати за місяці
"""
from __future__ import annotations

import io
import json
import logging
import re
import sqlite3
import sys
import time
from datetime import date

from src import config, db
from src.collectors.common import FetchError, fetch, iso, rel, utc_now

log = logging.getLogger(__name__)
SOURCE = "reports"

MONTHS = {  # як місяць записаний в адресі файла (транслітерація з родового відмінка)
    "sichnya": 1, "lyutoho": 2, "lyutogo": 2, "bereznya": 3, "kvitnya": 4, "travnya": 5,
    "chervnya": 6, "lypnya": 7, "lipnya": 7, "serpnya": 8, "veresnya": 9, "zhovtnya": 10,
    "lystopada": 11, "listopada": 11, "hrudnya": 12, "grudnya": 12,
}
NAME_RE = re.compile(r"(?:situac|sytuac)\w*-v-energ\w*-na-(\d{1,2})-([a-z]+)-(\d{4})", re.I)


def date_from_url(url: str) -> date | None:
    """…/situaciya-v-energosistemi-na-11-sichnya-2026-roku.pdf → 2026-01-11."""
    m = NAME_RE.search(url)
    if not m or m.group(2).lower() not in MONTHS:
        return None
    try:
        return date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
    except ValueError:
        return None


def discover(month: str, retries: int = 4) -> dict[date, dict]:
    """Адреси зведень за місяць 'YYYY-MM' з індексу архіву. Архів часто
    відповідає 503, тож повторюємо з паузою."""
    params = {"url": f"{config.MEV_FILES_PREFIX}{month}/", "matchType": "prefix",
              "output": "json", "fl": "original,timestamp,statuscode", "collapse": "urlkey"}
    for attempt in range(1, retries + 1):
        try:
            rows = fetch(config.WAYBACK_CDX, params=params).json()
            break
        except (FetchError, ValueError) as exc:
            log.warning("архів, %s, спроба %d: %s", month, attempt, exc)
            time.sleep(10 * attempt)
    else:
        raise FetchError(f"індекс архіву недоступний для {month}")
    found: dict[date, dict] = {}
    for original, ts, status in rows[1:]:
        d = date_from_url(original)
        if d is None or not original.lower().endswith(".pdf") or status not in ("200", "-"):
            continue
        url = re.sub(r"^https?://(www\.)?", "https://", original)
        found.setdefault(d, {"url": url, "archived": ts})
    return found


def pdf_text(body: bytes) -> str:
    from pypdf import PdfReader  # імпорт тут: колектору YASNO pypdf не потрібен

    reader = PdfReader(io.BytesIO(body))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    return re.sub(r"[ \t]+\n", "\n", text).strip()


def download(url: str, archived: str) -> tuple[bytes, str]:
    """PDF з сайту міністерства, інакше — архівна копія (id_ = файл як є)."""
    for candidate in (url, f"https://web.archive.org/web/{archived}id_/{url}"):
        try:
            resp = fetch(candidate)
        except FetchError as exc:
            log.info("не вдалося %s: %s", candidate, exc)
            continue
        if resp.content[:5] == b"%PDF-":
            return resp.content, candidate
        log.info("не PDF: %s", candidate)
    raise FetchError(f"PDF недоступний: {url}")


def collect_months(conn: sqlite3.Connection, months: list[str], pause: float = 1.0) -> dict:
    have = {r[0] for r in conn.execute("SELECT report_date FROM reports_raw")}
    stats = {"found": 0, "new": 0, "failed": []}
    for month in months:
        found = discover(month)
        stats["found"] += len(found)
        for d, info in sorted(found.items()):
            if d.isoformat() in have:
                continue
            ts = utc_now()
            try:
                body, got_from = download(info["url"], info["archived"])
                text = pdf_text(body)
            except Exception as exc:  # битий PDF теж не має зупиняти весь збір
                log.error("%s: %s", d, exc)
                db.log_fetch(conn, SOURCE, iso(ts), ok=False, error=f"{d}: {exc}")
                stats["failed"].append(d.isoformat())
                continue
            folder = config.RAW_DIR / SOURCE / d.strftime("%Y-%m")
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{d.isoformat()}.pdf"
            path.write_bytes(body)
            conn.execute(
                "INSERT INTO reports_raw (report_date, source_url, file_path, text) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(report_date) DO UPDATE SET source_url=excluded.source_url,"
                " file_path=excluded.file_path, text=excluded.text",
                (d.isoformat(), got_from, rel(path), text),
            )
            db.log_fetch(conn, SOURCE, iso(ts), ok=True, http_status=200, raw_path=rel(path))
            stats["new"] += 1
            time.sleep(pause)  # не навантажуємо ні міністерство, ні архів
        log.info("%s: знайдено %d, усього нових %d", month, len(found), stats["new"])
    return stats


def month_range(start: str, end: str) -> list[str]:
    y, m = map(int, start.split("-"))
    ey, em = map(int, end.split("-"))
    out = []
    while (y, m) <= (ey, em):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    a = sys.argv[1] if len(sys.argv) > 1 else "2026-01"
    b = sys.argv[2] if len(sys.argv) > 2 else a
    with db.connect() as c:
        print(json.dumps(collect_months(c, month_range(a, b)), ensure_ascii=False))
