from __future__ import annotations

import math


def filmow_rating_to_trakt(rating: float | None) -> int | None:
    """Map Filmow stars (0.5–5) to Trakt scale (1–10)."""
    if rating is None:
        return None
    if rating <= 0:
        return None
    value = int(round(rating * 2))
    return max(1, min(10, value))


def parse_filmow_rating(raw: str | None) -> float | None:
    if not raw:
        return None
    text = raw.replace(",", ".")
    digits = []
    started = False
    for ch in text:
        if ch.isdigit() or ch == ".":
            digits.append(ch)
            started = True
        elif started:
            break
    if not digits:
        return None
    try:
        value = float("".join(digits))
    except ValueError:
        return None
    if math.isnan(value) or value < 0 or value > 5:
        return None
    return value
