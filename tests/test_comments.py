from pathlib import Path

from bs4 import BeautifulSoup

from filmow_to_trakt.exporters.trakt_csv import write_comments_csv
from filmow_to_trakt.filmow_client import parse_comment_block
from filmow_to_trakt.models import CommentRecord

FIXTURE = """
<div class="movie_comment_item">
  <ul class="span2 movies_list">
    <li class="movie_list_item" data-movie-pk="294765">
      <a class="cover tip-movie" data-movie-pk="294765" href="/devoradores-de-estrelas-t294765/" title="Devoradores de Estrelas">
        <img alt="Devoradores de Estrelas (Project Hail Mary)" src="x.jpg"/>
        <h3><span class="title">Devoradores de Estrelas</span></h3>
      </a>
      <span class="movie-rating-average">4.0</span>
    </li>
  </ul>
  <ul class="comments-list">
    <li class="media comments-list-item" data-comment-pk="10641739" id="comment_id-10641739">
      <a class="age" href="/comentarios/10641739/">3 meses atrás</a>
      <div class="text comment-text"><p>Filme incrível no final.</p></div>
    </li>
  </ul>
</div>
"""


def test_parse_comment_block() -> None:
    soup = BeautifulSoup(FIXTURE, "html.parser")
    record = parse_comment_block(soup.select_one("div.movie_comment_item"))
    assert record is not None
    assert record.comment_id == 10641739
    assert record.filmow_pk == 294765
    assert record.title_pt == "Devoradores de Estrelas"
    assert record.title_original == "Project Hail Mary"
    assert record.rating_filmow == 4.0
    assert "incrível" in record.comment_text
    assert record.commented_at_relative == "3 meses atrás"
    assert record.comment_url.endswith("/comentarios/10641739/")


def test_write_comments_csv(tmp_path: Path) -> None:
    path = write_comments_csv(
        tmp_path / "c.csv",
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
            )
        ],
    )
    text = path.read_text(encoding="utf-8")
    assert "Titulo" in text
    assert "Oi" in text
