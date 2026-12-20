"""Дані для блока «Зараз»: графік за датами; день без чинного графіка — відсутній, а не порожній."""
import json

from src import build_site, config, db


def test_days_by_date_only_when_schedule_applies(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    slot = lambda a, b: {"start": a, "end": b, "type": "Definite"}
    payload = {"1.1": {"today": {"date": "2026-12-20T00:00:00+02:00", "status": "ScheduleApplies", "slots": [slot(510, 810)]},
                       "tomorrow": {"date": "2026-12-21T00:00:00+02:00", "status": "WaitingForSchedule", "slots": []}},
               "1.2": {"today": {"date": "2026-12-20T00:00:00+02:00", "status": "Unknown", "slots": [slot(0, 60)]},
                       "tomorrow": {"date": "2026-12-21T00:00:00+02:00", "status": "ScheduleApplies", "slots": []}}}
    (tmp_path / "x.json").write_text(json.dumps(payload))
    conn = db.connect(tmp_path / "t.db")
    conn.execute("INSERT INTO schedule_snapshots (ts_fetched, raw_path, content_hash, changed) VALUES ('2026-12-20T10:00:00Z', 'x.json', 'h', 1)")
    g = build_site.schedules(conn)["groups"]
    conn.close()
    assert g[0]["days"] == {"2026-12-20": [[510, 810]]}
    assert g[1]["days"] == {"2026-12-21": []}          # є графік, відключень немає
