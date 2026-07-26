from pathlib import Path

from bs4 import BeautifulSoup
from openpyxl import load_workbook

from filmow_to_trakt.exporters.manual_xlsx import (
    write_comments_xlsx,
    write_custom_list_xlsx,
    write_unmatched_xlsx,
)
from filmow_to_trakt.filmow_client import (
    normalize_custom_list_url,
    parse_custom_list_item,
)
from filmow_to_trakt.models import CommentRecord, MovieRecord

FIXTURES = Path(__file__).parent / "fixtures"


def test_normalize_custom_list_url() -> None:
    base, slug = normalize_custom_list_url(
        "https://filmow.com/listas/oscar-ganhadores-de-melhor-filme-l103152/?pagina=2"
    )
    assert slug == "oscar-ganhadores-de-melhor-filme-l103152"
    assert base == "https://filmow.com/listas/oscar-ganhadores-de-melhor-filme-l103152/"


def test_normalize_custom_list_url_rejects_non_list() -> None:
    try:
        normalize_custom_list_url("https://filmow.com/usuario/x/filmes/ja-vi/")
        raise AssertionError("expected ValueError")
    except ValueError as exc:
        assert "/listas/" in str(exc)


def test_parse_custom_list_item_from_fixture() -> None:
    html = (FIXTURES / "custom_list_page.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    items = soup.select('#list-movies-wrapper [id^="item-"]')
    assert len(items) == 2

    first = parse_custom_list_item(items[0])
    assert first is not None
    assert first.list_kind == "custom"
    assert first.filmow_pk == 368869
    assert first.slug == "/uma-batalha-apos-a-outra-t368869/"
    assert first.title_pt == "Uma Batalha Após a Outra"
    assert first.year == 2025

    second = parse_custom_list_item(items[1])
    assert second is not None
    assert second.title_pt == "Anora"
    assert second.year == 2024
    assert second.filmow_pk == 361640


def test_custom_list_fixture_has_next() -> None:
    html = (FIXTURES / "custom_list_page.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    assert soup.select_one('a[rel="next"]') is not None


def test_write_unmatched_xlsx_and_preserve_trakt(tmp_path: Path) -> None:
    unmatched = MovieRecord(
        list_kind="ja-vi",
        filmow_pk=3,
        slug="/obscuro/",
        title_pt="Filme Obscuro",
        unmatched_reason="no TMDB candidates",
    )
    path = tmp_path / "u.xlsx"
    write_unmatched_xlsx(path, [unmatched])

    wb = load_workbook(path)
    sheet = wb.active
    headers = [cell.value for cell in sheet[1]]
    assert "trakt" in headers
    assert sheet.cell(2, headers.index("title_pt") + 1).value == "Filme Obscuro"
    trakt_col = headers.index("trakt") + 1
    sheet.cell(2, trakt_col).value = "ok"
    wb.save(path)
    wb.close()

    write_unmatched_xlsx(path, [unmatched])
    wb2 = load_workbook(path)
    assert wb2.active.cell(2, trakt_col).value == "ok"
    wb2.close()


def test_write_comments_xlsx(tmp_path: Path) -> None:
    path = write_comments_xlsx(
        tmp_path / "c.xlsx",
        [
            CommentRecord(
                comment_id=1,
                filmow_pk=2,
                slug="/x/",
                title_pt="Titulo",
                title_original="Title",
                rating_filmow=3.5,
                comment_text="Oi\nlinha 2",
                commented_at_relative="1 dia atrás",
                comment_url="https://filmow.com/comentarios/1/",
                imdb_id="tt1234567",
                year=2020,
            )
        ],
    )
    wb = load_workbook(path)
    sheet = wb.active
    headers = [cell.value for cell in sheet[1]]
    assert "imdb_id" in headers
    assert "trakt" in headers
    assert sheet.cell(2, headers.index("imdb_id") + 1).value == "tt1234567"
    wb.close()


def test_write_custom_list_xlsx(tmp_path: Path) -> None:
    movies = [
        MovieRecord(
            list_kind="custom",
            filmow_pk=1,
            slug="/anora-t1/",
            title_pt="Anora",
            title_original="Anora",
            year=2024,
            imdb_id="tt28607951",
        ),
        MovieRecord(
            list_kind="custom",
            filmow_pk=2,
            slug="/obscuro/",
            title_pt="Obscuro",
            unmatched_reason="no TMDB candidates",
        ),
    ]
    path = write_custom_list_xlsx(tmp_path / "list.xlsx", movies)
    wb = load_workbook(path)
    sheet = wb.active
    headers = [cell.value for cell in sheet[1]]
    assert sheet.cell(2, headers.index("position") + 1).value == 1
    assert sheet.cell(2, headers.index("match_status") + 1).value == "matched"
    assert sheet.cell(3, headers.index("match_status") + 1).value == "unmatched"
    assert "anora-t1" in str(sheet.cell(2, headers.index("filmow_url") + 1).value)
    wb.close()
