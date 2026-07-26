from filmow_to_trakt.id_resolver import _normalize, _pick_best, _title_score


def test_normalize() -> None:
    assert _normalize("The Godfather") == "the godfather"
    assert _normalize("O Poderoso Chefão") == "o poderoso chefao"


def test_title_score() -> None:
    assert _title_score("the godfather", "the godfather") == 1.0
    assert _title_score("godfather", "the godfather") == 0.9


def test_pick_best_prefers_year_match() -> None:
    candidates = [
        {"id": 1, "title": "Dune", "original_title": "Dune", "release_date": "1984-01-01"},
        {"id": 2, "title": "Dune", "original_title": "Dune", "release_date": "2021-10-22"},
    ]
    best = _pick_best(candidates, "Dune", 2021)
    assert best is not None
    assert best["id"] == 2


def test_pick_best_rejects_low_confidence() -> None:
    candidates = [
        {
            "id": 99,
            "title": "Totally Different",
            "original_title": "Totally Different",
            "release_date": "2020-01-01",
        }
    ]
    assert _pick_best(candidates, "The Godfather", 1972) is None
