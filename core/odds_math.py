"""American/decimal odds, implied probability, and vig removal."""

from __future__ import annotations


def american_to_decimal(american: int | float) -> float:
    a = float(american)
    if a > 0:
        return 1.0 + a / 100.0
    return 1.0 + 100.0 / abs(a)


def american_to_implied(american: int | float) -> float:
    a = float(american)
    if a > 0:
        return 100.0 / (a + 100.0)
    return abs(a) / (abs(a) + 100.0)


def decimal_to_implied(decimal_odds: float) -> float:
    return 1.0 / decimal_odds


def remove_vig_two_way(home_american: int | float, away_american: int | float) -> tuple[float, float]:
    """Strip the bookmaker margin from a two-way market and return (home, away) fair probs."""
    h = american_to_implied(home_american)
    a = american_to_implied(away_american)
    total = h + a
    return h / total, a / total


def vig_pct(home_american: int | float, away_american: int | float) -> float:
    return american_to_implied(home_american) + american_to_implied(away_american) - 1.0


def parse_american(value) -> int | None:
    """Parse optimal's American odds (often strings like '-215' or '179'). Returns None if missing."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value)
    s = str(value).strip().replace("+", "")
    try:
        return int(s)
    except ValueError:
        return None
