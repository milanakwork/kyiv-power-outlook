from src.processing.windows import advice, light_windows, plan, span


def test_windows_complement_schedule():
    off = [[180, 390], [720, 1110], [1380, 1440]]
    assert light_windows(off) == [[0, 180], [390, 720], [1110, 1380]]
    p = plan(off)
    assert p["best"] == [390, 720] and span(p["best"]) == "06:30–12:00"
    assert p["light_minutes"] == 180 + 330 + 270


def test_short_gaps_and_full_days():
    assert light_windows([[0, 600], [620, 1440]]) == []            # 20 хв — не вікно
    assert light_windows([]) == [[0, 1440]]                         # без відключень — весь день
    assert span([1110, 1440]) == "18:30–24:00"
    assert "прання" in advice(240) and advice(40) == "зарядити телефон"
