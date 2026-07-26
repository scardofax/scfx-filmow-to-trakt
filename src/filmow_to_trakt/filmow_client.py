from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timezone
from typing import Iterable
from urllib.parse import urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

from filmow_to_trakt.auth import AuthError, load_session_cookies
from filmow_to_trakt.models import CommentRecord, ListKind, MovieRecord
from filmow_to_trakt.rating import parse_filmow_rating

log = logging.getLogger(__name__)

FILMOW_BASE = "https://filmow.com"
TOOLTIP_URL = f"{FILMOW_BASE}/async/tooltip/movie/"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36 filmow-to-trakt/0.1"
)

PT_MONTHS = {
    "janeiro": 1,
    "fevereiro": 2,
    "março": 3,
    "marco": 3,
    "abril": 4,
    "maio": 5,
    "junho": 6,
    "julho": 7,
    "agosto": 8,
    "setembro": 9,
    "outubro": 10,
    "novembro": 11,
    "dezembro": 12,
}


class FilmowClient:
    def __init__(
        self,
        session: requests.Session,
        request_delay: float = 0.4,
        timeout: tuple[float, float] = (10, 60),
        max_retries: int = 5,
    ) -> None:
        self.session = session
        self.request_delay = request_delay
        self.timeout = timeout
        self.max_retries = max_retries

    @classmethod
    def from_storage_state(
        cls,
        request_delay: float = 0.4,
        timeout: tuple[float, float] = (10, 60),
        max_retries: int = 5,
    ) -> FilmowClient:
        cookies = load_session_cookies()
        session = requests.Session()
        session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
                "Connection": "keep-alive",
            }
        )
        for cookie in cookies:
            name = cookie.get("name")
            value = cookie.get("value")
            if not name or value is None:
                continue
            session.cookies.set(
                name,
                value,
                domain=cookie.get("domain") or "filmow.com",
                path=cookie.get("path") or "/",
            )
        return cls(
            session=session,
            request_delay=request_delay,
            timeout=timeout,
            max_retries=max_retries,
        )

    def _get(self, url: str, **kwargs) -> requests.Response:
        timeout = kwargs.pop("timeout", self.timeout)
        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                time.sleep(self.request_delay)
                response = self.session.get(url, timeout=timeout, **kwargs)
                if response.status_code == 429:
                    retry_after = float(response.headers.get("Retry-After", "5"))
                    log.warning("Filmow rate limit; waiting %.1fs", retry_after)
                    time.sleep(retry_after)
                    response = self.session.get(url, timeout=timeout, **kwargs)
                if response.status_code >= 500:
                    raise requests.HTTPError(
                        f"{response.status_code} server error for {url}",
                        response=response,
                    )
                response.raise_for_status()
                return response
            except (
                requests.Timeout,
                requests.ConnectionError,
                requests.HTTPError,
            ) as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    break
                wait = min(2**attempt, 30)
                log.warning(
                    "Filmow request failed (%s) %d/%d; retry in %ds — %s",
                    type(exc).__name__,
                    attempt,
                    self.max_retries,
                    wait,
                    url,
                )
                time.sleep(wait)

        assert last_error is not None
        raise last_error

    def is_authenticated(self) -> bool:
        response = self._get(FILMOW_BASE)
        html = response.text.lower()
        if "filmow_sessionid" in self.session.cookies.get_dict():
            # Logged-in UI usually exposes logout / account menu
            if "sair" in html or "minha conta" in html or "/logout" in html:
                return True
            # Cookie present and homepage loads without hard login wall
            if "/login" not in response.url:
                return True
        raise AuthError(
            "Filmow session invalid or expired. Run: filmow-to-trakt login"
        )

    def scrape_lists(
        self,
        username: str,
        lists: Iterable[ListKind] = ("ja-vi", "quero-ver"),
    ) -> list[MovieRecord]:
        self.is_authenticated()
        results: list[MovieRecord] = []
        for kind in lists:
            log.info("Scraping %s/%s …", username, kind)
            results.extend(self.scrape_list(username, kind))
        return results

    def scrape_comments(self, username: str) -> list[CommentRecord]:
        """Scrape the user's movie comments feed (not Trakt-importable)."""
        self.is_authenticated()
        base = f"{FILMOW_BASE}/usuario/{username}/filmes/comentarios/"
        last_page = self._last_page(base)
        log.info("comments: %d page(s)", last_page)

        comments: list[CommentRecord] = []
        for page_num in range(1, last_page + 1):
            url = f"{base}?pagina={page_num}"
            response = self._get(url)
            soup = BeautifulSoup(response.text, "html.parser")
            blocks = soup.select("div.movie_comment_item")
            if not blocks:
                log.info("Comments page %d/%d: no items", page_num, last_page)
                continue

            page_items = 0
            for block in blocks:
                record = parse_comment_block(block)
                if record is None:
                    continue
                comments.append(record)
                page_items += 1

            log.info(
                "Comments page %d/%d: %d item(s), total %d",
                page_num,
                last_page,
                page_items,
                len(comments),
            )
        return comments

    def scrape_list(self, username: str, kind: ListKind) -> list[MovieRecord]:
        if kind == "custom":
            raise ValueError("Use scrape_custom_list() for thematic Filmow lists")
        base = f"{FILMOW_BASE}/usuario/{username}/filmes/{kind}/"
        last_page = self._last_page(base)
        log.info("%s: %d page(s)", kind, last_page)

        movies: list[MovieRecord] = []
        for page_num in range(1, last_page + 1):
            url = f"{base}?pagina={page_num}"
            response = self._get(url)
            soup = BeautifulSoup(response.text, "html.parser")
            h1 = soup.find("h1")
            if h1 and "não encontrada" in h1.get_text(strip=True).lower():
                raise AuthError(f"Profile or list not found: {username}/{kind}")

            movies_ul = soup.find("ul", id="movies-list")
            if not movies_ul:
                log.info("Page %d/%d: no movies", page_num, last_page)
                continue

            page_items = 0
            for li in movies_ul.find_all("li", recursive=False):
                record = self._parse_list_item(li, kind)
                if record is None:
                    continue
                try:
                    self._enrich_record(record, fetch_watched_date=(kind == "ja-vi"))
                except requests.RequestException as exc:
                    log.warning(
                        "Enrich failed for %s (%s); continuing without full metadata",
                        record.title_pt or record.slug,
                        exc,
                    )
                movies.append(record)
                page_items += 1

            log.info(
                "Page %d/%d: %d item(s), total %d",
                page_num,
                last_page,
                page_items,
                len(movies),
            )
        return movies

    def scrape_custom_list(self, list_url: str) -> list[MovieRecord]:
        """Scrape a public thematic list at /listas/<slug>/."""
        base, slug = normalize_custom_list_url(list_url)
        log.info("Scraping custom list %s …", slug)

        movies: list[MovieRecord] = []
        page_num = 1
        max_pages = 500
        while page_num <= max_pages:
            url = f"{base}?pagina={page_num}"
            response = self._get(url)
            soup = BeautifulSoup(response.text, "html.parser")
            h1 = soup.find("h1")
            if h1 and "não encontrada" in h1.get_text(strip=True).lower():
                raise AuthError(f"Custom list not found: {list_url}")

            items = soup.select('#list-movies-wrapper [id^="item-"]')
            if not items:
                # Fallback: some layouts nest movie-item without item- ids
                items = soup.select("#list-movies-wrapper .movie-item")

            page_items = 0
            for item in items:
                record = parse_custom_list_item(item)
                if record is None:
                    continue
                try:
                    self._enrich_record(record, fetch_watched_date=False)
                except requests.RequestException as exc:
                    log.warning(
                        "Enrich failed for %s (%s); continuing without full metadata",
                        record.title_pt or record.slug,
                        exc,
                    )
                movies.append(record)
                page_items += 1

            has_next = soup.select_one('a[rel="next"]') is not None
            log.info(
                "Custom list page %d: %d item(s), total %d%s",
                page_num,
                page_items,
                len(movies),
                " (more…)" if has_next else "",
            )
            if not page_items or not has_next:
                break
            page_num += 1

        return movies

    def _last_page(self, list_url: str) -> int:
        response = self._get(list_url)
        soup = BeautifulSoup(response.text, "html.parser")
        last_page = 1

        last_link = soup.select_one('a[title="última página"]')
        if last_link and last_link.get("href"):
            match = re.search(r"[?&]pagina=(\d+)", last_link["href"])
            if match:
                return max(1, int(match.group(1)))

        pag = soup.find("div", class_="pagination")
        if pag:
            for a in pag.find_all("a", href=True):
                match = re.search(r"[?&]pagina=(\d+)", a["href"])
                if match:
                    last_page = max(last_page, int(match.group(1)))
        return last_page

    def _parse_list_item(self, li, kind: ListKind) -> MovieRecord | None:
        anchor = li.find("a", class_="tip-movie")
        if not anchor or not anchor.get("href"):
            return None

        href = anchor["href"]
        pk = None
        pk_raw = anchor.get("data-movie-pk") or li.get("data-movie-pk")
        if pk_raw and str(pk_raw).isdigit():
            pk = int(pk_raw)

        title_el = li.select_one(".title") or anchor
        title_pt = title_el.get_text(" ", strip=True) if title_el else ""
        title_pt = re.sub(r"\s+", " ", title_pt).strip()

        rating = None
        if kind == "ja-vi":
            star = li.find("span", class_="star-rating")
            if star and star.get("title"):
                rating = parse_filmow_rating(star["title"])

        return MovieRecord(
            list_kind=kind,
            filmow_pk=pk,
            slug=href,
            title_pt=title_pt,
            rating_filmow=rating,
        )

    def _enrich_record(self, record: MovieRecord, fetch_watched_date: bool) -> None:
        if record.filmow_pk is not None:
            self._apply_tooltip(record)

        if fetch_watched_date or not record.title_original or record.year is None:
            self._apply_detail_page(record, fetch_watched_date=fetch_watched_date)

    def _apply_tooltip(self, record: MovieRecord) -> None:
        assert record.filmow_pk is not None
        try:
            response = self._get(TOOLTIP_URL, params={"movie_pk": record.filmow_pk})
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            log.debug("Tooltip failed for pk=%s: %s", record.filmow_pk, exc)
            return

        movie = payload.get("movie") or {}
        title = movie.get("title")
        title_orig = movie.get("title_orig")
        if title and not record.title_pt:
            record.title_pt = str(title).strip()
        if title_orig:
            record.title_original = str(title_orig).strip()

        html = payload.get("html") or ""
        year = _year_from_tooltip_html(html)
        if year:
            record.year = year

    def _apply_detail_page(self, record: MovieRecord, fetch_watched_date: bool) -> None:
        url = urljoin(FILMOW_BASE, record.slug)
        try:
            response = self._get(url)
        except requests.RequestException as exc:
            log.warning("Failed to open %s: %s", url, exc)
            return

        soup = BeautifulSoup(response.text, "html.parser")

        if not record.title_original:
            orig = soup.select_one("h3.movie__original-title, h2.movie-original-title")
            if orig:
                record.title_original = orig.get_text(strip=True)

        if record.year is None:
            year_el = soup.select_one(
                "h1.movie__title span.movie__year, "
                "span.movie__year, "
                "div.movie-title small.release"
            )
            if year_el:
                match = re.search(r"\b(\d{4})\b", year_el.get_text())
                if match:
                    record.year = int(match.group(1))

        if fetch_watched_date:
            watched = soup.select_one(
                "#watched-in, span.watched-in, span.movie__watched-value.watched-in"
            )
            if watched:
                record.event_at = parse_filmow_pt_date(watched.get_text(" ", strip=True))


def normalize_custom_list_url(list_url: str) -> tuple[str, str]:
    """Return (canonical base URL without query, list slug)."""
    raw = list_url.strip()
    if not raw:
        raise ValueError("Custom list URL cannot be empty")
    if raw.startswith("/"):
        raw = urljoin(FILMOW_BASE, raw)
    parsed = urlparse(raw)
    if not parsed.netloc:
        raise ValueError(f"Invalid custom list URL: {list_url}")
    path = parsed.path.rstrip("/") + "/"
    match = re.search(r"/listas/([^/]+)/?", path)
    if not match:
        raise ValueError(
            f"URL must be a Filmow thematic list (/listas/<slug>/): {list_url}"
        )
    slug = match.group(1)
    base = urlunparse(
        (parsed.scheme or "https", parsed.netloc, f"/listas/{slug}/", "", "", "")
    )
    return base, slug


def parse_custom_list_item(item) -> MovieRecord | None:
    """Parse a thematic-list movie card (`#item-*` or `.movie-item`)."""
    classes = item.get("class") or []
    movie_item = item if "movie-item" in classes else item.select_one(".movie-item")
    if movie_item is None:
        movie_item = item

    pk = None
    pk_raw = item.get("data-movie-pk") or movie_item.get("data-movie-pk")
    anchor = movie_item.select_one("a[href][data-movie-pk]") or movie_item.select_one(
        "a[href]"
    )
    if anchor and not pk_raw:
        pk_raw = anchor.get("data-movie-pk")
    if pk_raw and str(pk_raw).isdigit():
        pk = int(pk_raw)

    if not anchor or not anchor.get("href"):
        return None
    href = anchor["href"]

    title_pt = ""
    year = None
    label = movie_item.select_one(".movie-item__title-label")
    if label:
        full = re.sub(r"\s+", " ", label.get_text(" ", strip=True)).strip()
        year_match = re.search(r"\((\d{4})\)\s*$", full)
        if year_match:
            year = int(year_match.group(1))
            title_pt = full[: year_match.start()].strip()
        else:
            title_pt = full
    if not title_pt:
        title_attr = (anchor.get("title") or "").strip()
        # e.g. "Anora (2024), Sean Baker (II)"
        year_match = re.search(r"\((\d{4})\)", title_attr)
        if year_match and year is None:
            year = int(year_match.group(1))
        title_pt = re.split(r"\s*\(\d{4}\)", title_attr, maxsplit=1)[0].strip()
        title_pt = title_pt.split(",")[0].strip()

    title_pt = re.sub(r"\s+", " ", title_pt).strip()
    if not title_pt:
        return None

    return MovieRecord(
        list_kind="custom",
        filmow_pk=pk,
        slug=href,
        title_pt=title_pt,
        year=year,
    )


def parse_comment_block(block) -> CommentRecord | None:
    """Parse a `div.movie_comment_item` from the user comments feed."""
    movie_anchor = block.select_one("a.tip-movie[href]")
    if not movie_anchor:
        return None

    slug = movie_anchor.get("href") or ""
    pk = None
    pk_raw = movie_anchor.get("data-movie-pk") or block.select_one(
        "[data-movie-pk]"
    )
    if hasattr(pk_raw, "get"):
        pk_raw = pk_raw.get("data-movie-pk")
    if pk_raw and str(pk_raw).isdigit():
        pk = int(pk_raw)

    title_el = block.select_one("span.title")
    title_pt = title_el.get_text(" ", strip=True) if title_el else ""
    if not title_pt:
        title_pt = (movie_anchor.get("title") or "").strip()

    title_original = None
    img = block.select_one("img[alt]")
    if img and img.get("alt"):
        title_original = _original_title_from_alt(img["alt"], title_pt)

    rating = None
    rating_el = block.select_one("span.movie-rating-average")
    if rating_el:
        rating = parse_filmow_rating(rating_el.get_text(" ", strip=True))

    comment_li = block.select_one("li.comments-list-item")
    if not comment_li:
        return None

    comment_id = None
    pk_comment = comment_li.get("data-comment-pk") or ""
    if str(pk_comment).isdigit():
        comment_id = int(pk_comment)
    elif comment_li.get("id", "").startswith("comment_id-"):
        raw = comment_li["id"].split("-", 1)[-1]
        if raw.isdigit():
            comment_id = int(raw)

    text_el = comment_li.select_one("div.comment-text")
    comment_text = text_el.get_text("\n", strip=True) if text_el else ""
    if not comment_text:
        return None

    age = comment_li.select_one("a.age")
    commented_at_relative = age.get_text(" ", strip=True) if age else None
    comment_url = None
    if age and age.get("href"):
        href = age["href"]
        comment_url = urljoin(FILMOW_BASE, href)

    return CommentRecord(
        comment_id=comment_id,
        filmow_pk=pk,
        slug=slug,
        title_pt=title_pt,
        title_original=title_original,
        rating_filmow=rating,
        comment_text=comment_text,
        commented_at_relative=commented_at_relative,
        comment_url=comment_url,
    )


def _original_title_from_alt(alt: str, title_pt: str) -> str | None:
    # e.g. "Devoradores de Estrelas (Project Hail Mary)"
    match = re.match(r"^(.*?)\s*\((.+)\)\s*$", alt.strip())
    if not match:
        return None
    outer, inner = match.group(1).strip(), match.group(2).strip()
    if title_pt and outer.lower() == title_pt.lower() and inner:
        return inner
    if inner:
        return inner
    return None


def _year_from_tooltip_html(html: str) -> int | None:
    # Prefer explicit release year; avoid matching years in list names (e.g. "Oscar 2015").
    match = re.search(
        r"Lan.?amento\s+Mundial:\s*(?:</?[^>]+>\s*)*(\d{4})",
        html,
        flags=re.IGNORECASE,
    )
    if match:
        return int(match.group(1))
    match = re.search(
        r"Mundial:\s*(?:</?[^>]+>\s*)*(\d{4})",
        html,
        flags=re.IGNORECASE,
    )
    if match:
        return int(match.group(1))
    return None


def parse_filmow_pt_date(text: str) -> datetime | None:
    """Parse Filmow dates into UTC midnight datetime.

    Supports:
    - legacy: '15 de março de 2020'
    - current: '19/04/26' or '19/04/2026'
    """
    if not text:
        return None
    cleaned = re.sub(r"\s+", " ", text.strip().lower())
    cleaned = re.sub(r"^(assistido\s+em|visto\s+em|em)\s+", "", cleaned)
    cleaned = cleaned.replace("visto em:", "").replace("avaliado em:", "").strip()

    slash = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b", cleaned)
    if slash:
        day = int(slash.group(1))
        month = int(slash.group(2))
        year = int(slash.group(3))
        if year < 100:
            year += 2000 if year < 70 else 1900
        try:
            return datetime(year, month, day, tzinfo=timezone.utc)
        except ValueError:
            return None

    match = re.search(
        r"(\d{1,2})\s+de\s+([a-zçã]+)\s+de\s+(\d{4})",
        cleaned,
    )
    if not match:
        iso = re.search(r"(\d{4})-(\d{2})-(\d{2})", cleaned)
        if iso:
            return datetime(
                int(iso.group(1)),
                int(iso.group(2)),
                int(iso.group(3)),
                tzinfo=timezone.utc,
            )
        return None

    day = int(match.group(1))
    month_name = match.group(2)
    year = int(match.group(3))
    month = PT_MONTHS.get(month_name)
    if not month:
        return None
    try:
        return datetime(year, month, day, tzinfo=timezone.utc)
    except ValueError:
        return None
