# Security Policy

## Supported versions

Security fixes are applied on a best-effort basis to the latest code on the
default branch (`main`).

## Reporting a vulnerability

This project is a local CLI. Typical concerns include accidental logging of
secrets, unsafe handling of session files, or dependency issues.

Please report security-sensitive findings by opening a [GitHub issue](https://github.com/scardofax/scfx-filmow-to-trakt/issues)
and marking it clearly as a security report (or use GitHub's private vulnerability
reporting if enabled on this repository).

**Do not** include:

- Filmow session cookies or `data/filmow_storage_state.json`
- TMDB API keys or `.env` contents
- Personal account passwords

Include steps to reproduce, affected versions/commits, and impact when possible.
We will acknowledge the report and aim to address valid issues promptly.
