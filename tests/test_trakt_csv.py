from datetime import datetime, timezone
from pathlib import Path

from filmow_to_trakt.exporters.trakt_csv import (
    to_iso8601,
    write_history_csv,
    write_unmatched_csv,
    write_watchlist_csv,
)
from filmow_to_trakt.models import MovieRecord


def test_to_iso8601() -> None:
    dt = datetime(2020, 3, 15, 12, 30, tzinfo=timezone.utc)
    assert to_iso8601(dt) == "2020-03-15T12:30:00Z"
    assert to_iso8601(None) == ""


def test_write_csvs(tmp_path: Path) -> None:
    history_movie = MovieRecord(
        list_kind="ja-vi",
        filmow_pk=1,
        slug="/godfather/",
        title_pt="O Poderoso Chefão",
        title_original="The Godfather",
        year=1972,
        rating_filmow=4.5,
        event_at=datetime(2020, 3, 15, tzinfo=timezone.utc),
        imdb_id="tt0068646",
    )
    watchlist_movie = MovieRecord(
        list_kind="quero-ver",
        filmow_pk=2,
        slug="/dune/",
        title_pt="Duna",
        title_original="Dune",
        year=2021,
        imdb_id="tt1160419",
    )
    unmatched = MovieRecord(
        list_kind="ja-vi",
        filmow_pk=3,
        slug="/obscuro/",
        title_pt="Filme Obscuro",
        unmatched_reason="no TMDB candidates",
    )

    history_path = write_history_csv(tmp_path / "h.csv", [history_movie, watchlist_movie])
    watchlist_path = write_watchlist_csv(
        tmp_path / "w.csv", [history_movie, watchlist_movie]
    )
    unmatched_path = write_unmatched_csv(tmp_path / "u.csv", [unmatched])

    history_text = history_path.read_text(encoding="utf-8")
    assert "tt0068646" in history_text
    assert "2020-03-15T00:00:00Z" in history_text
    assert ",9," in history_text or history_text.endswith("9\n") or ",9\n" in history_text.replace("\r", "")

    watchlist_text = watchlist_path.read_text(encoding="utf-8")
    assert "tt1160419" in watchlist_text
    assert "tt0068646" not in watchlist_text

    unmatched_text = unmatched_path.read_text(encoding="utf-8")
    assert "Filme Obscuro" in unmatched_text
    assert "no TMDB candidates" in unmatched_text
