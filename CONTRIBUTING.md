# Contributing

Thanks for your interest in **filmow-to-trakt**. Issues and pull requests are welcome.

## Before you start

- Open an **issue** before large features so we can align on scope.
- Small bug fixes and documentation PRs can go straight to a pull request.
- Scope today: **movies only** (no TV shows). Scraping depends on Filmow’s HTML and can break when the site changes.

## Development setup

Requirements: Python 3.11+, a free [TMDB API key](https://www.themoviedb.org/settings/api) for export runs (not needed for unit tests).

```bash
# with uv
uv venv
uv pip install -e ".[dev]"

# or with pip
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

Copy `.env.example` to `.env` and set `TMDB_API_KEY` only when you run a live export.
For Filmow login flows you also need Google Chrome and:

```bash
playwright install chromium
```

## Do not commit

- `.env` or any API keys
- `data/` (session, Chrome profile, ID cache)
- `output/` (personal CSVs / Excel exports)

## Tests

```bash
pytest
```

CI runs the same suite on pull requests. Please keep tests green.

## Pull requests

1. Fork the repository and create a branch from `main`.
2. Make focused changes with a clear description.
3. Run `pytest`.
4. Open a PR using the template checklist.

By contributing, you agree that your contributions will be licensed under the
[MIT License](LICENSE).

## Code of Conduct

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).
