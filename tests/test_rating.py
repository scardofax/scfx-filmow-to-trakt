from filmow_to_trakt.rating import filmow_rating_to_trakt, parse_filmow_rating


def test_parse_filmow_rating() -> None:
    assert parse_filmow_rating("Nota 4.5 estrelas") == 4.5
    assert parse_filmow_rating("Nota 5 estrelas") == 5.0
    assert parse_filmow_rating("Nota 3,5 estrelas") == 3.5
    assert parse_filmow_rating(None) is None
    assert parse_filmow_rating("") is None


def test_filmow_rating_to_trakt() -> None:
    assert filmow_rating_to_trakt(4.5) == 9
    assert filmow_rating_to_trakt(5) == 10
    assert filmow_rating_to_trakt(0.5) == 1
    assert filmow_rating_to_trakt(None) is None
    assert filmow_rating_to_trakt(0) is None
