"""Прогалини офіційного датасету тривог закриваємо волонтерським файлом."""
from src import db
from src.collectors import sirens

VOL = """region,started_at,finished_at,naive,alert_level
Kyiv City,2026-09-05 10:00:00+00:00,2026-09-05 11:00:00+00:00,False,yellow
Kyiv City,2026-09-20 10:00:00+00:00,2026-09-20 12:00:00+00:00,False,red
Kyiv City,2026-09-21 10:00:00+00:00,2026-09-21 10:30:00+00:00,True,
Lvivska oblast,2026-09-22 10:00:00+00:00,2026-09-22 11:00:00+00:00,False,yellow
Kyiv City,2026-11-05 10:00:00+00:00,2026-11-05 11:00:00+00:00,False,yellow
"""


def off(start, end):
    return {"started_at": start, "finished_at": end, "level": "oblast", "alert_level": None}


def base(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    sirens.store(conn, [off("2026-09-05T23:22:48Z", "2026-09-05T23:50:00Z"),
                        off("2026-11-02T00:33:19Z", "2026-11-02T01:00:00Z"),
                        off("2026-11-04T00:00:00Z", "2026-11-04T01:00:00Z")])
    return conn


def test_only_the_gap_is_filled_with_real_endings(tmp_path):
    conn = base(tmp_path)
    assert sirens.fill(conn, lambda: VOL) == 1
    rows = conn.execute("SELECT started_at, finished_at, alert_level FROM sirens WHERE level='volunteer'").fetchall()
    assert [tuple(r) for r in rows] == [("2026-09-20T10:00:00Z", "2026-09-20T12:00:00Z", "red")]


def test_filled_gap_is_not_downloaded_again(tmp_path):
    conn = base(tmp_path)
    sirens.fill(conn, lambda: VOL)
    assert sirens.fill(conn, lambda: 1 / 0) == 0


def test_replacements_leave_when_official_records_arrive(tmp_path):
    conn = base(tmp_path)
    sirens.fill(conn, lambda: VOL)
    days = [f"2026-09-{d:02d}" for d in range(8, 31, 3)] + [f"2026-10-{d:02d}" for d in range(2, 32, 3)]
    sirens.store(conn, [off(f"{d}T05:00:00Z", f"{d}T06:00:00Z") for d in days])
    assert sirens.fill(conn, lambda: 1 / 0) == 0
    assert conn.execute("SELECT COUNT(*) FROM sirens WHERE level='volunteer'").fetchone()[0] == 0
