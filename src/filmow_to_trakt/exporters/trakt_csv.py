from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

from filmow_to_trakt.models import CommentRecord, MovieRecord
from filmow_to_trakt.rating import filmow_rating_to_trakt

FIELDNAMES = ["imdb_id", "watched_at", "watchlisted_at", "rating", "rated_at"]
UNMATCHED_FIELDS = [
    "list_kind",
    "title_pt",
    "title_original",
    "year",
    "filmow_pk",
    "slug",
    "rating_filmow",
    "event_at",
    "reason",
]
COMMENT_FIELDS = [
    "comment_id",
    "filmow_pk",
    "slug",
    "title_pt",
    "title_original",
    "rating_filmow",
    "comment_text",
    "commented_at_relative",
    "comment_url",
]


def to_iso8601(dt: datetime | None) -> str:
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def write_history_csv(path: Path, movies: list[MovieRecord]) -> Path:
    rows = []
    for movie in movies:
        if movie.list_kind != "ja-vi" or not movie.imdb_id:
            continue
        rating = filmow_rating_to_trakt(movie.rating_filmow)
        watched = to_iso8601(movie.event_at)
        rated_at = watched if rating is not None and watched else ""
        rows.append(
            {
                "imdb_id": movie.imdb_id,
                "watched_at": watched,
                "watchlisted_at": "",
                "rating": rating if rating is not None else "",
                "rated_at": rated_at,
            }
        )
    return _write_csv(path, FIELDNAMES, rows)


def write_watchlist_csv(path: Path, movies: list[MovieRecord]) -> Path:
    rows = []
    for movie in movies:
        if movie.list_kind != "quero-ver" or not movie.imdb_id:
            continue
        rows.append(
            {
                "imdb_id": movie.imdb_id,
                "watched_at": "",
                "watchlisted_at": to_iso8601(movie.event_at),
                "rating": "",
                "rated_at": "",
            }
        )
    return _write_csv(path, FIELDNAMES, rows)


def write_unmatched_csv(path: Path, movies: list[MovieRecord]) -> Path:
    rows = [
        {
            "list_kind": m.list_kind,
            "title_pt": m.title_pt,
            "title_original": m.title_original or "",
            "year": m.year if m.year is not None else "",
            "filmow_pk": m.filmow_pk if m.filmow_pk is not None else "",
            "slug": m.slug,
            "rating_filmow": m.rating_filmow if m.rating_filmow is not None else "",
            "event_at": to_iso8601(m.event_at),
            "reason": m.unmatched_reason or "",
        }
        for m in movies
    ]
    return _write_csv(path, UNMATCHED_FIELDS, rows)


def write_comments_csv(path: Path, comments: list[CommentRecord]) -> Path:
    rows = [
        {
            "comment_id": c.comment_id if c.comment_id is not None else "",
            "filmow_pk": c.filmow_pk if c.filmow_pk is not None else "",
            "slug": c.slug,
            "title_pt": c.title_pt,
            "title_original": c.title_original or "",
            "rating_filmow": c.rating_filmow if c.rating_filmow is not None else "",
            "comment_text": c.comment_text,
            "commented_at_relative": c.commented_at_relative or "",
            "comment_url": c.comment_url or "",
        }
        for c in comments
    ]
    return _write_csv(path, COMMENT_FIELDS, rows)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return path
