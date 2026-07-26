# Filmow → Trakt

Python CLI that exports your **movie** lists from [Filmow](https://filmow.com/) into CSVs compatible with the native [Trakt](https://trakt.tv/settings/imports) importer, plus Excel worksheets for anything you need to add manually on Trakt.

TV shows are out of scope.

## What it does

1. Interactive Filmow login (Playwright) — required for “watched” dates
2. Scrapes `filmes/ja-vi` (watched) and `filmes/quero-ver` (watchlist)
3. Optionally scrapes thematic Filmow lists (`/listas/...`)
4. Resolves IDs via TMDB → `imdb_id`
5. Generates:
   - `{user}-history.csv` — watch history + ratings (**Trakt import**)
   - `{user}-watchlist.csv` — want to watch (**Trakt import**)
   - `{user}-unmatched.xlsx` — titles without a confident match (manual)
   - `{user}-comments.xlsx` — your Filmow comments + `imdb_id` when matched (manual)
   - `{list-slug}.xlsx` — thematic lists (manual)

Manual Excel files include a `trakt` column so you can mark progress while adding items on Trakt. Re-running export **preserves** values you already filled in that column.

## Requirements

- Python 3.11+
- Google Chrome (used for Filmow login; Cloudflare blocks Playwright’s bundled browser)
- Filmow account
- Free TMDB API key (see below)

## How to get a TMDB API key

1. Create a free account at [themoviedb.org](https://www.themoviedb.org/signup)
2. Confirm the verification email
3. Open [Settings → API](https://www.themoviedb.org/settings/api)
4. Click **Create** / request an API key and choose **Developer**
5. Fill in the form (for personal use, something like “Personal project / Filmow to Trakt export” is enough)
6. Copy the **API Key (v3 auth)** — an alphanumeric string

Store it in `.env` as `TMDB_API_KEY` (do not commit that file).

## Installation

### With uv (recommended)

```bash
uv venv
uv pip install -e ".[dev]"
uv run playwright install chromium
cp .env.example .env
```

Then run commands with `uv run`, e.g. `uv run filmow-to-trakt login`.

### With pip

```bash
python -m venv .venv

# Windows (PowerShell)
.venv\Scripts\activate
# If you get ExecutionPolicy error:
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
#   .venv\Scripts\activate
# Or use cmd-style activation / call python directly:
#   .venv\Scripts\activate.bat
#   .venv\Scripts\python.exe -m pip install -e ".[dev]"

# Linux/macOS
source .venv/bin/activate

python -m pip install -e ".[dev]"
playwright install chromium
cp .env.example .env
```

Edit `.env` and paste your API key:

```env
TMDB_API_KEY=your_key_here
```

## Usage

```bash
# 1) Login (opens system Chrome; complete Cloudflare if shown, then log in)
uv run filmow-to-trakt login

# 2) Export CSVs + manual Excel
uv run filmow-to-trakt export --user YOUR_USER

# Optional: one profile list only
uv run filmow-to-trakt export --user YOUR_USER --lists ja-vi

# Optional: thematic Filmow lists (repeat --custom-list as needed)
uv run filmow-to-trakt export --user YOUR_USER \
  --custom-list https://filmow.com/listas/oscar-ganhadores-de-melhor-filme-l103152/
```

Files are written to `output/`.

### Import into Trakt

1. Open [Settings → Import](https://trakt.tv/settings/imports)
2. Choose the **CSV** source
3. Upload `*-history.csv` and/or `*-watchlist.csv`
4. Use the Excel files for everything else (unmatched, comments, thematic lists): search by `imdb_id` / title on Trakt and mark the `trakt` column as you go

Generated CSV format (official Trakt fields):

```csv
imdb_id,watched_at,watchlisted_at,rating,rated_at
tt0068646,2020-03-15T00:00:00Z,,9,2020-03-15T00:00:00Z
tt1160419,,2024-04-30T11:00:00Z,,
```

- Filmow rating (0.5–5) → Trakt (1–10): `round(rating * 2)`
- Dates come from authenticated Filmow (`#watched-in`). **We do not invent** missing dates.

## Session and privacy

- The CLI **never asks for or stores your password**
- Login opens **system Chrome** with a dedicated profile under `data/chrome_profile/` (gitignored)
- The session is saved at `data/filmow_storage_state.json` (gitignored)
- Do not share those files; if the session expires, run `filmow-to-trakt login` again

## Development

```bash
pytest
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup details and how to open issues or pull requests.

## Contributing

Issues and pull requests are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md). For security-sensitive reports, see [SECURITY.md](SECURITY.md).

## Limitations

- Movies only (no TV shows)
- Depends on Filmow’s current HTML — site changes may break the parser
- ID matching is conservative: when unsure, the title goes to `unmatched`
- Watchlist add date (`watchlisted_at`) only appears if Filmow exposes it in the authenticated HTML
- Thematic / custom lists are Excel-only (Trakt has no native CSV import for custom lists)

## License

This project is licensed under the [MIT License](LICENSE).
