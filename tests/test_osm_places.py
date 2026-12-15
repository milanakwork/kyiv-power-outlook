"""Тести шару закладів з OpenStreetMap і прибирання дублів біля пунктів незламності."""
from __future__ import annotations

from src.build_site import dedupe
from src.collectors import osm_places, places


def test_parse_keeps_named_public_places():
    data = {"elements": [
        {"type": "node", "id": 1, "lat": 50.45, "lon": 30.52,
         "tags": {"amenity": "cafe", "name": "Opera Coffee", "addr:street": "Хрещатик", "addr:housenumber": "1",
                  "opening_hours": "24/7"}},
        {"type": "way", "id": 2, "center": {"lat": 50.46, "lon": 30.6},
         "tags": {"shop": "mall", "name": "ТРЦ Тест", "name:uk": "ТРЦ Тест УК"}},
        {"type": "node", "id": 3, "lat": 50.4, "lon": 30.5, "tags": {"amenity": "cafe"}},           # без назви
        {"type": "node", "id": 4, "lat": 50.4, "lon": 30.5, "tags": {"amenity": "bank", "name": "Банк"}},
    ]}
    got = osm_places.parse(data)
    assert [p["id"] for p in got] == ["osm:n1", "osm:w2"]
    assert got[0]["address"] == "Хрещатик, 1" and got[0]["kind"] == "cafe" and got[0]["hours"] == "24/7"
    assert got[1]["name"] == "ТРЦ Тест УК" and got[1]["kind"] == "mall" and got[1]["type"] == "ТРЦ"


def test_dedupe_drops_osm_place_next_to_official_point():
    official = [{"lat": 50.45, "lon": 30.52}]
    extra = [{"lat": 50.45015, "lon": 30.52010, "name": "поруч, ~20 м"},
             {"lat": 50.4510, "lon": 30.52, "name": "далі, ~110 м"}]
    assert [e["name"] for e in dedupe(extra, official)] == ["далі, ~110 м"]


def test_residential_coops_are_not_on_the_map():
    f = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [30.52, 50.45]},
         "properties": {"globalid": "{X}", "name_po": "Житлово-будівельний кооператив та ОСББ", "actual": 1,
                        "charge": "Так", "type_po": "Громадські місця"}}
    assert places.parse({"features": [f]}) == []


def test_seed_fills_empty_table_only(tmp_path):
    from src import db
    conn = db.connect(tmp_path / "t.db")
    n = osm_places.seed(conn)
    assert n > 1000 and len(osm_places.load(conn)) == n
    assert osm_places.seed(conn) == 0  # уже є дані — знімок не чіпаємо
