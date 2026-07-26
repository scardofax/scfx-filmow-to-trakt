from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from filmow_to_trakt.auth import AuthError, interactive_login, require_storage_state, verify_session
from filmow_to_trakt.exporters.manual_xlsx import (
    write_comments_xlsx,
    write_custom_list_xlsx,
    write_unmatched_xlsx,
)
from filmow_to_trakt.exporters.trakt_csv import write_history_csv, write_watchlist_csv
from filmow_to_trakt.filmow_client import FilmowClient, normalize_custom_list_url
from filmow_to_trakt.id_resolver import IdResolver
from filmow_to_trakt.models import CommentRecord, ListKind, MovieRecord
from filmow_to_trakt.paths import OUTPUT_DIR, ensure_data_dirs

log = logging.getLogger("filmow_to_trakt")


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = _build_parser()
    args = parser.parse_args(argv)
    _configure_logging(args.verbose)

    try:
        if args.command == "login":
            return cmd_login(args)
        if args.command == "export":
            return cmd_export(args)
        parser.print_help()
        return 1
    except AuthError as exc:
        log.error("%s", exc)
        return 2
    except KeyboardInterrupt:
        log.error("Interrupted.")
        return 130


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="filmow-to-trakt",
        description="Export Filmow movie lists to Trakt-compatible CSV files.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose logging")
    sub = parser.add_subparsers(dest="command")

    login = sub.add_parser("login", help="Interactive Filmow login (Playwright)")
    login.add_argument(
        "--timeout",
        type=int,
        default=300,
        help="Seconds to complete login (default: 300)",
    )

    export = sub.add_parser("export", help="Scrape + resolve IDs + write Trakt CSVs / manual Excel")
    export.add_argument("--user", required=True, help="Filmow username")
    export.add_argument(
        "--lists",
        default="ja-vi,quero-ver",
        help="Comma-separated lists: ja-vi,quero-ver",
    )
    export.add_argument(
        "--custom-list",
        action="append",
        default=[],
        dest="custom_lists",
        metavar="URL",
        help="Filmow thematic list URL (/listas/...). Repeatable.",
    )
    export.add_argument(
        "--output-dir",
        type=Path,
        default=OUTPUT_DIR,
        help="Output directory",
    )
    export.add_argument(
        "--skip-comments",
        action="store_true",
        help="Do not export Filmow comments Excel",
    )
    return parser


def _configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(levelname)s %(message)s",
    )


def cmd_login(args: argparse.Namespace) -> int:
    path = interactive_login(timeout_seconds=args.timeout)
    print(f"Login OK. Session saved at: {path}")
    print("You can now run: filmow-to-trakt export --user YOUR_USER")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    ensure_data_dirs()
    require_storage_state()
    if not verify_session():
        raise AuthError("Filmow session invalid or expired. Run: filmow-to-trakt login")

    api_key = os.getenv("TMDB_API_KEY", "").strip()
    if not api_key:
        log.error("TMDB_API_KEY missing. Copy .env.example to .env and set the key.")
        return 1

    lists = _parse_lists(args.lists)
    username = args.user.strip().lstrip("@").lower()
    custom_urls = list(args.custom_lists or [])
    for url in custom_urls:
        normalize_custom_list_url(url)  # validate early

    client = FilmowClient.from_storage_state()
    movies = client.scrape_lists(username, lists)
    log.info("Collected %d movie(s) from Filmow", len(movies))

    comments: list[CommentRecord] = []
    if not args.skip_comments:
        comments = client.scrape_comments(username)
        log.info("Collected %d comment(s) from Filmow", len(comments))

    missing_dates = [
        m for m in movies if m.list_kind == "ja-vi" and m.event_at is None
    ]
    if missing_dates:
        log.warning(
            "%d watched movie(s) have no watch date (we do not invent dates).",
            len(missing_dates),
        )

    resolver = IdResolver(api_key=api_key)
    resolved = resolver.resolve_many(movies)
    log.info(
        "TMDB match: %d ok, %d unmatched",
        len(resolved.matched),
        len(resolved.unmatched),
    )

    if comments:
        _resolve_comments(resolver, comments)

    out_dir: Path = args.output_dir
    history_path = out_dir / f"{username}-history.csv"
    watchlist_path = out_dir / f"{username}-watchlist.csv"
    unmatched_path = out_dir / f"{username}-unmatched.xlsx"
    comments_path = out_dir / f"{username}-comments.xlsx"

    write_history_csv(history_path, resolved.matched)
    write_watchlist_csv(watchlist_path, resolved.matched)
    write_unmatched_xlsx(unmatched_path, resolved.unmatched)
    if not args.skip_comments:
        write_comments_xlsx(comments_path, comments)

    custom_paths: list[tuple[str, Path]] = []
    for list_url in custom_urls:
        _, slug = normalize_custom_list_url(list_url)
        custom_movies = client.scrape_custom_list(list_url)
        log.info("Custom list %s: %d movie(s)", slug, len(custom_movies))
        custom_resolved = resolver.resolve_many(custom_movies)
        path = out_dir / f"{slug}.xlsx"
        write_custom_list_xlsx(path, custom_movies)
        custom_paths.append((slug, path))
        log.info(
            "Custom list %s: %d matched, %d unmatched",
            slug,
            len(custom_resolved.matched),
            len(custom_resolved.unmatched),
        )

    print("Files written:")
    print(f"  history:    {history_path}")
    print(f"  watchlist:  {watchlist_path}")
    print(f"  unmatched:  {unmatched_path}")
    if not args.skip_comments:
        print(f"  comments:   {comments_path}")
    for slug, path in custom_paths:
        print(f"  list:       {path} ({slug})")
    print("Import history/watchlist in Trakt: https://trakt.tv/settings/imports (CSV)")
    print(
        "Excel files (unmatched/comments/lists) are for manual Trakt work — "
        "fill the 'trakt' column as you go; re-export preserves it."
    )
    return 0


def _resolve_comments(resolver: IdResolver, comments: list[CommentRecord]) -> None:
    proxies = [
        MovieRecord(
            list_kind="custom",
            filmow_pk=comment.filmow_pk,
            slug=comment.slug,
            title_pt=comment.title_pt,
            title_original=comment.title_original,
            year=comment.year,
        )
        for comment in comments
    ]
    resolver.resolve_many(proxies)
    for comment, proxy in zip(comments, proxies, strict=True):
        comment.imdb_id = proxy.imdb_id
        if comment.year is None and proxy.year is not None:
            comment.year = proxy.year
    log.info(
        "Comments TMDB: %d with imdb_id / %d total",
        sum(1 for c in comments if c.imdb_id),
        len(comments),
    )


def _parse_lists(raw: str) -> list[ListKind]:
    allowed = {"ja-vi", "quero-ver"}
    parts = [p.strip().lower() for p in raw.split(",") if p.strip()]
    if not parts:
        raise SystemExit("--lists cannot be empty")
    invalid = [p for p in parts if p not in allowed]
    if invalid:
        raise SystemExit(f"Invalid lists: {', '.join(invalid)}")
    return parts  # type: ignore[return-value]


if __name__ == "__main__":
    sys.exit(main())
