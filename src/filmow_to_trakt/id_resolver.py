from __future__ import annotations

import json
import logging
import re
import time
import unicodedata
from pathlib import Path

import requests

from filmow_to_trakt.models import MovieRecord, ResolveResult
from filmow_to_trakt.paths import ID_CACHE_PATH, ensure_data_dirs

log = logging.getLogger(__name__)

TMDB_API = "https://api.themoviedb.org/3"


class IdResolver:
    def __init__(
        self,
        api_key: str,
        cache_path: Path = ID_CACHE_PATH,
        request_delay: float = 0.25,
    ) -> None:
        if not api_key:
            raise ValueError("TMDB_API_KEY is required. Set it in .env")
        self.api_key = api_key
        self.cache_path = cache_path
        self.request_delay = request_delay
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json"})
        self._cache = self._load_cache()

    def _load_cache(self) -> dict:
        if self.cache_path.is_file():
            try:
                return json.loads(self.cache_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                log.warning("ID cache corrupted; starting fresh.")
        return {}

    def _save_cache(self) -> None:
        ensure_data_dirs()
        self.cache_path.write_text(
            json.dumps(self._cache, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def resolve_many(self, movies: list[MovieRecord]) -> ResolveResult:
        result = ResolveResult()
        for index, movie in enumerate(movies, start=1):
            self.resolve_one(movie)
            if movie.imdb_id:
                result.matched.append(movie)
            else:
                result.unmatched.append(movie)
            if index % 25 == 0:
                self._save_cache()
                log.info("Resolved %d/%d", index, len(movies))
        self._save_cache()
        return result

    def resolve_one(self, movie: MovieRecord) -> MovieRecord:
        title = movie.search_title
        if not title:
            movie.unmatched_reason = "missing title"
            return movie

        cache_key = _cache_key(title, movie.year)
        cached = self._cache.get(cache_key)
        if cached:
            if cached.get("imdb_id"):
                movie.imdb_id = cached["imdb_id"]
                movie.tmdb_id = cached.get("tmdb_id")
                return movie
            movie.unmatched_reason = cached.get("reason") or "cache: no match"
            return movie

        try:
            candidates = self._search(title, movie.year)
        except requests.RequestException as exc:
            movie.unmatched_reason = f"TMDB error: {exc}"
            return movie

        best = _pick_best(candidates, title, movie.year)
        if not best:
            reason = "no TMDB candidates"
            movie.unmatched_reason = reason
            self._cache[cache_key] = {"imdb_id": None, "reason": reason}
            return movie

        tmdb_id = best["id"]
        imdb_id = self._external_imdb(tmdb_id)
        if not imdb_id:
            reason = f"tmdb {tmdb_id} has no imdb_id"
            movie.unmatched_reason = reason
            movie.tmdb_id = tmdb_id
            self._cache[cache_key] = {
                "imdb_id": None,
                "tmdb_id": tmdb_id,
                "reason": reason,
            }
            return movie

        movie.tmdb_id = tmdb_id
        movie.imdb_id = imdb_id
        self._cache[cache_key] = {"imdb_id": imdb_id, "tmdb_id": tmdb_id}
        return movie

    def _get(self, path: str, params: dict | None = None) -> dict:
        time.sleep(self.request_delay)
        query = {"api_key": self.api_key}
        if params:
            query.update(params)
        url = f"{TMDB_API}{path}"
        response = self.session.get(url, params=query, timeout=30)
        if response.status_code == 429:
            retry_after = float(response.headers.get("Retry-After", "2"))
            log.warning("TMDB rate limit; waiting %.1fs", retry_after)
            time.sleep(retry_after)
            response = self.session.get(url, params=query, timeout=30)
        response.raise_for_status()
        return response.json()

    def _search(self, title: str, year: int | None) -> list[dict]:
        params: dict = {"query": title, "include_adult": "false", "language": "en-US"}
        if year:
            params["year"] = year
        data = self._get("/search/movie", params)
        results = list(data.get("results") or [])
        if results or not year:
            return results
        # Retry without year if empty
        params.pop("year", None)
        data = self._get("/search/movie", params)
        return list(data.get("results") or [])

    def _external_imdb(self, tmdb_id: int) -> str | None:
        data = self._get(f"/movie/{tmdb_id}/external_ids")
        imdb_id = data.get("imdb_id")
        if imdb_id and str(imdb_id).startswith("tt"):
            return str(imdb_id)
        return None


def _cache_key(title: str, year: int | None) -> str:
    return f"{_normalize(title)}|{year or ''}"


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _pick_best(candidates: list[dict], title: str, year: int | None) -> dict | None:
    if not candidates:
        return None

    target = _normalize(title)
    scored: list[tuple[float, dict]] = []

    for item in candidates:
        names = [
            item.get("title") or "",
            item.get("original_title") or "",
        ]
        name_scores = [_title_score(target, _normalize(n)) for n in names if n]
        if not name_scores:
            continue
        score = max(name_scores)

        release = (item.get("release_date") or "")[:4]
        item_year = int(release) if release.isdigit() else None
        if year and item_year:
            if item_year == year:
                score += 0.25
            elif abs(item_year - year) == 1:
                score += 0.05
            elif abs(item_year - year) > 2:
                score -= 0.4
        elif year and not item_year:
            score -= 0.1

        scored.append((score, item))

    if not scored:
        return None

    scored.sort(key=lambda pair: pair[0], reverse=True)
    best_score, best = scored[0]

    # Conservative: require decent title similarity
    if best_score < 0.72:
        return None

    # Ambiguous top-2
    if len(scored) > 1 and (best_score - scored[1][0]) < 0.05 and best_score < 0.95:
        # Only accept if year seals it
        release = (best.get("release_date") or "")[:4]
        if not (year and release.isdigit() and int(release) == year):
            return None

    return best


def _title_score(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.9
    ta, tb = set(a.split()), set(b.split())
    if not ta or not tb:
        return 0.0
    overlap = len(ta & tb) / max(len(ta), len(tb))
    return overlap
