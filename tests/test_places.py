"""Тести переліку пунктів незламності для карти «Де підзарядитися»."""
from __future__ import annotations

from src import db
from src.collectors import places


def feature(**props):
    base = {"objectid": 1, "globalid": "{A}", "name_po": "ТРЦ Тест", "type_po": "ТРЦ та магазини",
            "district": "Шевченківський", "address": "вул. Хрещатик, 1", "working_time": "Цілодобово",
            "pandus": "Так", "heater": "Ні", "generator": "Так", "charge": "Так", "water": "Ні",
            "internet": "Так", "actual": 1, "timeworkfilter": "Цілодобово"}
    base.update(props)
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [30.52, 50.45]}, "properties": base}


def test_parse_keeps_only_actual_places_with_charging_in_kyiv():
    gj = {"features": [
        feature(),
        feature(globalid="{B}", actual=0),                       # уже не діє
        feature(globalid="{C}", charge="Ні"),                    # без зарядки
        feature(globalid="{D}", type_po="Кафе та ресторани", timeworkfilter="За графіком"),
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [24.0, 49.8]},  # не Київ
         "properties": feature(globalid="{E}")["properties"]},
        {"type": "Feature", "geometry": None, "properties": {"actual": 1, "charge": "Так"}},  # без координат
    ]}
    got = places.parse(gj)
    assert [p["id"] for p in got] == ["{A}", "{D}"]
    a, d = got
    assert a["kind"] == "mall" and a["allday"] and a["generator"] and a["ramp"] and not a["heater"]
    assert d["kind"] == "cafe" and not d["allday"]


def test_store_replaces_list(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    places.store(conn, places.parse({"features": [feature(), feature(globalid="{B}")]}), "2026-12-15T10:00:00Z")
    places.store(conn, places.parse({"features": [feature(globalid="{B}")]}), "2026-12-16T10:00:00Z")
    assert [p["id"] for p in places.load(conn)] == ["{B}"]


def test_outdated_detects_old_format(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    assert not places.outdated(conn)  # порожньо — не застаріло, просто ще не збирали
    conn.execute("INSERT INTO places (id, fetched_at, data) VALUES ('x', 't', '{\"name\": \"a\"}')")
    assert places.outdated(conn)
    places.store(conn, places.parse({"features": [feature()]}), "t")
    assert not places.outdated(conn)
