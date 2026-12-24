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


def test_group_changes_counts_only_real_changes_per_group_and_day(tmp_path, monkeypatch):
    """Перша поява дня — не зміна; поява графіка на завтра не рахується як зміна сьогоднішнього;
    зміна однієї групи не зачіпає іншу."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    slot = lambda a, b: {"start": a, "end": b, "type": "Definite"}
    day = lambda d, *s: {"date": f"{d}T00:00:00+02:00", "status": "ScheduleApplies", "slots": list(s)}
    wait = {"date": "2026-12-21T00:00:00+02:00", "status": "WaitingForSchedule", "slots": []}
    snaps = [
        {"1.1": {"today": day("2026-12-20", slot(600, 840)), "tomorrow": wait},
         "2.1": {"today": day("2026-12-20", slot(0, 240)), "tomorrow": wait}},
        # з'явився графік на завтра — не зміна
        {"1.1": {"today": day("2026-12-20", slot(600, 840)), "tomorrow": day("2026-12-21", slot(60, 300))},
         "2.1": {"today": day("2026-12-20", slot(0, 240)), "tomorrow": day("2026-12-21")}},
        # 1.1 сьогодні зсунули — 1 зміна
        {"1.1": {"today": day("2026-12-20", slot(540, 840)), "tomorrow": day("2026-12-21", slot(60, 300))},
         "2.1": {"today": day("2026-12-20", slot(0, 240)), "tomorrow": day("2026-12-21")}},
        # 1.1 сьогодні змінили вдруге, завтра — теж
        {"1.1": {"today": day("2026-12-20", slot(540, 900)), "tomorrow": day("2026-12-21", slot(60, 360))},
         "2.1": {"today": day("2026-12-20", slot(0, 240)), "tomorrow": day("2026-12-21")}},
    ]
    conn = db.connect(tmp_path / "t.db")
    for i, p in enumerate(snaps):
        (tmp_path / f"s{i}.json").write_text(json.dumps(p))
        conn.execute("INSERT INTO schedule_snapshots (ts_fetched, raw_path, content_hash, changed) VALUES (?, ?, ?, 1)",
                     (f"2026-12-20T1{i}:00:00Z", f"s{i}.json", f"h{i}"))
    ch = build_site.group_changes(conn)
    g = {x["name"]: x for x in build_site.schedules(conn)["groups"]}
    conn.close()
    assert ch == {"1.1": {"2026-12-20": 2, "2026-12-21": 1}}
    assert g["1.1"]["changes"] == {"2026-12-20": 2, "2026-12-21": 1}
    assert g["2.1"]["changes"] == {}
