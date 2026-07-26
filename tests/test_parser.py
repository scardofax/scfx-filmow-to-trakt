from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup

from filmow_to_trakt.filmow_client import FilmowClient, parse_filmow_pt_date
from filmow_to_trakt.models import MovieRecord

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_filmow_pt_date() -> None:
    dt = parse_filmow_pt_date("Assistido em 15 de março de 2020")
    assert dt == datetime(2020, 3, 15, tzinfo=timezone.utc)


def test_parse_filmow_slash_date() -> None:
    assert parse_filmow_pt_date("19/04/26") == datetime(2026, 4, 19, tzinfo=timezone.utc)
    assert parse_filmow_pt_date("Visto em: 19/04/26") == datetime(
        2026, 4, 19, tzinfo=timezone.utc
    )
    assert parse_filmow_pt_date("01/12/1999") == datetime(1999, 12, 1, tzinfo=timezone.utc)


def test_parse_filmow_pt_date_invalid() -> None:
    assert parse_filmow_pt_date("") is None
    assert parse_filmow_pt_date("sem data") is None


def test_parse_list_item() -> None:
    html = (FIXTURES / "list_page.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    client = FilmowClient(session=__import__("requests").Session(), request_delay=0)
    items = soup.select("ul#movies-list > li")
    first = client._parse_list_item(items[0], "ja-vi")
    assert first is not None
    assert first.title_pt == "O Poderoso Chefão"
    assert first.filmow_pk == 12345
    assert first.rating_filmow == 4.5
    assert first.slug == "/o-poderoso-chefao-t12345/"


def test_last_page_from_fixture() -> None:
    html = (FIXTURES / "list_page.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    last_link = soup.select_one('a[title="última página"]')
    assert last_link is not None
    assert "pagina=3" in last_link["href"]


def test_detail_page_watched_in() -> None:
    html = (FIXTURES / "detail_page.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    record = MovieRecord(
        list_kind="ja-vi",
        filmow_pk=1,
        slug="/x/",
        title_pt="O Poderoso Chefão",
    )
    orig = soup.select_one("h3.movie__original-title")
    assert orig is not None
    record.title_original = orig.get_text(strip=True)
    year_el = soup.select_one("h1.movie__title span.movie__year")
    assert year_el is not None
    import re

    match = re.search(r"\b(\d{4})\b", year_el.get_text())
    assert match
    record.year = int(match.group(1))
    watched = soup.select_one("#watched-in")
    assert watched is not None
    record.event_at = parse_filmow_pt_date(watched.get_text(" ", strip=True))

    assert record.title_original == "The Godfather"
    assert record.year == 1972
    assert record.event_at == datetime(2020, 3, 15, tzinfo=timezone.utc)
