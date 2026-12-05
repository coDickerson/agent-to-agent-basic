from apps.accent_game.dials import label, spoken, top_gain


def test_accents_are_called_by_their_place():
    assert label("accent_newzealand", "accent") == "New Zealand"
    assert label("accent_philippines", "accent") == "Philippines"
    assert label("accent_scotland", "accent") == "Scotland"


def test_the_voice_says_the_before_places_that_need_it():
    assert spoken("accent_philippines", "accent") == "the Philippines"
    assert spoken("accent_scotland", "accent") == "Scotland"


def test_other_dials_are_called_by_their_name():
    assert label("dr_evil", "character") == "Dr. Evil"
    assert label("out_of_breath", "character") == "Out of breath"
    assert label("playful_chill", "emotion") == "Playful chill"
    assert spoken("deep_authoritative", "character") == "deep authoritative"


def test_a_dials_top_step_is_its_suggested_gain():
    assert top_gain({"suggested": 0.5, "max": 0.5}) == 0.5
    assert top_gain({"suggested": 1.0, "max": 3.0}) == 1.0  # never above the suggested gain
    assert top_gain({"max": 2.0}) == 2.0
    assert top_gain({}) == 1.0
