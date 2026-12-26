"""Калькулятор павербанка: формули (node-тести) і перевірка site/devices.json на збірці."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from src.prerender import load_devices, prerender

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(not shutil.which("node"), reason="потрібен node для тестів формул calc.js")
def test_calc_formulas_in_node():
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "calc.test.mjs")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]


def test_devices_file_is_valid():
    cfg = load_devices()
    assert cfg["voltage"] == 3.7 and cfg["efficiency"] == 0.85
    assert {d["id"] for d in cfg["devices"]} >= {"phone", "laptop", "router", "lamp", "tablet"}


@pytest.mark.parametrize("content, words", [
    ("", "порожній"),
    ('{"voltage": 3.7, "efficiency": 0.85, "devices": [{"name": "Телефон", "mode": "charge", "battery_wh": 15},]}', "зайва кома"),
    ('{"voltage": 3.7, "efficiency": 0.85, "devices": []}', "непорожнім"),
    ('{"voltage": 3.7, "efficiency": 85, "devices": [{"name": "Лампа", "mode": "power", "power_w": 5}]}', "efficiency"),
    ('{"voltage": 3.7, "efficiency": 0.85, "devices": [{"name": "Лампа", "mode": "power"}]}', "power_w"),
    ('{"voltage": 3.7, "efficiency": 0.85, "devices": [{"name": "Лампа", "mode": "світити", "power_w": 5}]}', "mode"),
    ('{"voltage": "3.7", "efficiency": 0.85, "devices": [{"name": "Лампа", "mode": "power", "power_w": 5}]}', "voltage"),
    ('[1, 2]', "об'єкт"),
    ('{"voltage": 3.7, "efficiency": 0.85, "charge_options": [0, 150], "devices": [{"name": "Лампа", "mode": "power", "power_w": 5}]}', "charge_options"),
])
def test_bad_devices_file_gives_clear_error(tmp_path, content, words):
    p = tmp_path / "devices.json"
    p.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match=words):
        load_devices(p)


def test_devices_are_embedded_into_page():
    page = '<section id="power"><script type="application/json" id="devices-data"></script></section>'
    out = prerender(page, {})
    data = json.loads(out.split('id="devices-data">')[1].split("</script>")[0])
    assert data["devices"][0]["name"] == "Телефон"
