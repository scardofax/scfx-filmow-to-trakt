from filmow_to_trakt.filmow_client import _year_from_tooltip_html


def test_year_prefers_world_release_over_list_years() -> None:
    html = """
    <a>Oscar 2015 - Principais Filmes</a>
    <b>Lancamento Mundial: </b>2026
    """
    assert _year_from_tooltip_html(html) == 2026


def test_year_handles_tag_between_label_and_value() -> None:
    html = '<b>Lancamento Mundial: </b>2026'
    assert _year_from_tooltip_html(html) == 2026


def test_year_returns_none_without_explicit_release() -> None:
    html = '<a>Oscar 2015 - Principais Filmes</a>'
    assert _year_from_tooltip_html(html) is None
