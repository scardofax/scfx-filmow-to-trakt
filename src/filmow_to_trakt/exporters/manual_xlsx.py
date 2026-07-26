from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from openpyxl import Workbook, load_workbook

from filmow_to_trakt.exporters.trakt_csv import to_iso8601
from filmow_to_trakt.filmow_client import FILMOW_BASE
from filmow_to_trakt.models import CommentRecord, MovieRecord

TRAKT_COLUMN = "trakt"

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
    TRAKT_COLUMN,
]

COMMENT_FIELDS = [
    "comment_id",
    "filmow_pk",
    "slug",
    "title_pt",
    "title_original",
    "year",
    "imdb_id",
    "rating_filmow",
    "comment_text",
    "commented_at_relative",
    "comment_url",
    TRAKT_COLUMN,
]

CUSTOM_LIST_FIELDS = [
    "position",
    "title_pt",
    "title_original",
    "year",
    "imdb_id",
    "filmow_url",
    "match_status",
    "reason",
    TRAKT_COLUMN,
]


def write_unmatched_xlsx(path: Path, movies: list[MovieRecord]) -> Path:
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
            TRAKT_COLUMN: "",
        }
        for m in movies
    ]
    return _write_xlsx(path, UNMATCHED_FIELDS, rows)


def write_comments_xlsx(path: Path, comments: list[CommentRecord]) -> Path:
    rows = [
        {
            "comment_id": c.comment_id if c.comment_id is not None else "",
            "filmow_pk": c.filmow_pk if c.filmow_pk is not None else "",
            "slug": c.slug,
            "title_pt": c.title_pt,
            "title_original": c.title_original or "",
            "year": c.year if c.year is not None else "",
            "imdb_id": c.imdb_id or "",
            "rating_filmow": c.rating_filmow if c.rating_filmow is not None else "",
            "comment_text": c.comment_text,
            "commented_at_relative": c.commented_at_relative or "",
            "comment_url": c.comment_url or "",
            TRAKT_COLUMN: "",
        }
        for c in comments
    ]
    return _write_xlsx(path, COMMENT_FIELDS, rows)


def write_custom_list_xlsx(path: Path, movies: list[MovieRecord]) -> Path:
    rows = []
    for index, movie in enumerate(movies, start=1):
        matched = bool(movie.imdb_id)
        rows.append(
            {
                "position": index,
                "title_pt": movie.title_pt,
                "title_original": movie.title_original or "",
                "year": movie.year if movie.year is not None else "",
                "imdb_id": movie.imdb_id or "",
                "filmow_url": urljoin(FILMOW_BASE, movie.slug),
                "match_status": "matched" if matched else "unmatched",
                "reason": "" if matched else (movie.unmatched_reason or ""),
                TRAKT_COLUMN: "",
            }
        )
    return _write_xlsx(path, CUSTOM_LIST_FIELDS, rows)


def _write_xlsx(
    path: Path,
    fieldnames: list[str],
    rows: list[dict[str, Any]],
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    previous = _load_trakt_progress(path)
    if previous:
        for row in rows:
            key = _row_key(row)
            if key and key in previous:
                row[TRAKT_COLUMN] = previous[key]

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "manual"
    sheet.append(fieldnames)
    for row in rows:
        sheet.append([row.get(field, "") for field in fieldnames])

    workbook.save(path)
    return path


def _load_trakt_progress(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except Exception:
        return {}

    try:
        sheet = workbook.active
        rows_iter = sheet.iter_rows(values_only=True)
        try:
            header = next(rows_iter)
        except StopIteration:
            return {}
        headers = [str(cell).strip() if cell is not None else "" for cell in header]
        if TRAKT_COLUMN not in headers:
            return {}
        trakt_idx = headers.index(TRAKT_COLUMN)
        progress: dict[str, str] = {}
        for values in rows_iter:
            if values is None:
                continue
            row = {
                headers[i]: values[i] if i < len(values) else None
                for i in range(len(headers))
            }
            key = _row_key(row)
            if not key:
                continue
            trakt_val = values[trakt_idx] if trakt_idx < len(values) else None
            if trakt_val is None or str(trakt_val).strip() == "":
                continue
            progress[key] = str(trakt_val).strip()
        return progress
    finally:
        workbook.close()


def _row_key(row: dict[str, Any]) -> str | None:
    imdb = _cell_str(row.get("imdb_id"))
    if imdb:
        return f"imdb:{imdb}"
    pk = _cell_str(row.get("filmow_pk"))
    if pk:
        return f"pk:{pk}"
    slug = _cell_str(row.get("slug"))
    if slug:
        return f"slug:{slug}"
    url = _cell_str(row.get("filmow_url"))
    if url:
        return f"url:{url}"
    comment_id = _cell_str(row.get("comment_id"))
    if comment_id:
        return f"comment:{comment_id}"
    title = _cell_str(row.get("title_pt"))
    if title:
        year = _cell_str(row.get("year"))
        return f"title:{title}|{year}"
    return None


def _cell_str(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text.endswith(".0") and text[:-2].isdigit():
        return text[:-2]
    return text
