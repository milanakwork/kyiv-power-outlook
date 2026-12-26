"""Перевірка опублікованого сайту ловить зламані інваріанти."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from src import check_live

SITE = Path(__file__).resolve().parent.parent / "_site"


@pytest.mark.skipif(not (SITE / "data.json").exists(), reason="немає локальної збірки _site")
def test_detects_broken_numbers(tmp_path):
    shutil.copytree(SITE, tmp_path / "s")
    p = tmp_path / "s" / "data.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["forecast"].update(probability=0.9, level="low")   # суперечність за будь-якого прогнозу дня
    d["week"]["days"] = d["week"]["days"][:5]      # пропали дні
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    errs = check_live.check(str(tmp_path / "s"), max_age_min=10**6)
    assert any("рівень" in e for e in errs)
    assert any("5 днів замість 7" in e for e in errs)


def test_level_thresholds():
    assert [check_live.level_of(x) for x in (0.0, 0.249, 0.25, 0.599, 0.6, 1.0)] == \
        ["low", "low", "medium", "medium", "high", "high"]


@pytest.mark.skipif(not (SITE / "data.json").exists(), reason="немає локальної збірки _site")
def test_emergency_mode_without_schedule_is_not_an_error(tmp_path):
    shutil.copytree(SITE, tmp_path / "s")
    p = tmp_path / "s" / "data.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    msg = "немає графіків за датами"
    for status, broken in (("EmergencyShutdowns", False), ("ScheduleApplies", True)):
        d["schedule"] = {"groups": [{"name": "1.1", "status": status, "days": {}}]}
        p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        errs = check_live.check(str(tmp_path / "s"), max_age_min=10**6)
        assert any(msg in e for e in errs) == broken, status
