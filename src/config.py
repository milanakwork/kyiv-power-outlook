"""Налаштування проєкту. Усе, що може змінитися, читається зі змінних середовища.

Ключі (GEMINI_API_KEY, ALERTS_TOKEN) тут НЕ зберігаються: лише їхні назви.
"""
from __future__ import annotations

import os
from pathlib import Path

try:  # .env зручно мати локально; у GitHub Actions змінні приходять із Secrets
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # пакет необов'язковий
    pass

ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"
DB_PATH = Path(os.getenv("DB_PATH", DATA_DIR / "outlook.db"))

# Київ: регіон 25, оператор 902. Ендпоінт неофіційний, перевірено 15.12.2026.
YASNO_URL = os.getenv(
    "YASNO_URL",
    "https://app.yasno.ua/api/blackout-service/public/shutdowns/"
    "regions/25/dsos/902/planned-outages",
)

KYIV_LAT = float(os.getenv("KYIV_LAT", "50.45"))
KYIV_LON = float(os.getenv("KYIV_LON", "30.52"))
OPEN_METEO_URL = os.getenv("OPEN_METEO_URL", "https://api.open-meteo.com/v1/forecast")
# Архів прогнозів (не фактичної погоди): для бектесту без підглядання в майбутнє.
OPEN_METEO_HIST_URL = os.getenv(
    "OPEN_METEO_HIST_URL", "https://historical-forecast-api.open-meteo.com/v1/forecast")

ALERTS_TOKEN = os.getenv("ALERTS_TOKEN") or None  # з'явиться після заявки на alerts.in.ua
ALERTS_API = os.getenv("ALERTS_API", "https://api.alerts.in.ua")
# 31 = м. Київ. Можна додати 14 (Київська область) через кому.
ALERTS_UIDS = [u.strip() for u in os.getenv("ALERTS_UIDS", "31").split(",") if u.strip()]
# Відкритий датасет тривог (MIT), без ключа. Оновлюється раз на добу, час у UTC.
SIRENS_URL = os.getenv(
    "SIRENS_URL",
    "https://raw.githubusercontent.com/Vadimkin/ukrainian-air-raid-sirens-dataset/"
    "main/datasets/official_data_en.csv",
)
# Другий файл того ж датасету (волонтерський, eTryvoga): лише щоб закрити прогалини першого.
SIRENS_FILL_URL = os.getenv(
    "SIRENS_FILL_URL",
    "https://raw.githubusercontent.com/Vadimkin/ukrainian-air-raid-sirens-dataset/"
    "main/datasets/volunteer_data_en.csv",
)
SIRENS_REGION = os.getenv("SIRENS_REGION", "Kyiv City")
# Зведення Міненерго «Ситуація в енергосистемі» (PDF). Список адрес беремо з
# відкритого індексу Wayback Machine, бо каталог на сайті закритий перевіркою «чи ви не бот».
MEV_FILES_PREFIX = "mev.gov.ua/sites/default/files/"
PLACES_URL = os.getenv(
    "PLACES_URL",
    "https://gis.kyivcity.gov.ua/server/rest/services/KYIV_API/stiykist/FeatureServer/2/query")
OVERPASS_URLS = [u for u in os.getenv(
    "OVERPASS_URLS",
    "https://overpass-api.de/api/interpreter,https://overpass.private.coffee/api/interpreter,"
    "https://overpass.kumi.systems/api/interpreter").split(",") if u]
WAYBACK_CDX = os.getenv("WAYBACK_CDX", "https://web.archive.org/cdx/search/cdx")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

TIMEZONE = "Europe/Kyiv"
HTTP_TIMEOUT = int(os.getenv("HTTP_TIMEOUT", "60"))  # датасет тривог ~22 МБ
HTTP_RETRIES = 3
USER_AGENT = "kyiv-power-outlook/0.1 (portfolio research project)"
