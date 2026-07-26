from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

ListKind = Literal["ja-vi", "quero-ver", "custom"]


@dataclass
class MovieRecord:
    list_kind: ListKind
    filmow_pk: int | None
    slug: str
    title_pt: str
    title_original: str | None = None
    year: int | None = None
    rating_filmow: float | None = None
    event_at: datetime | None = None  # watched_at or watchlisted_at
    imdb_id: str | None = None
    tmdb_id: int | None = None
    unmatched_reason: str | None = None

    @property
    def search_title(self) -> str:
        return (self.title_original or self.title_pt or "").strip()


@dataclass
class CommentRecord:
    comment_id: int | None
    filmow_pk: int | None
    slug: str
    title_pt: str
    title_original: str | None
    rating_filmow: float | None
    comment_text: str
    commented_at_relative: str | None
    comment_url: str | None
    imdb_id: str | None = None
    year: int | None = None


@dataclass
class ResolveResult:
    matched: list[MovieRecord] = field(default_factory=list)
    unmatched: list[MovieRecord] = field(default_factory=list)
