"""Edge detection: compare model vs bookmaker vs Polymarket and flag divergences."""

from __future__ import annotations
from datetime import datetime, timezone
from typing import Iterable, Optional

from .models import EventSnapshot, EdgeSignal


# Defaults — tune later from real data.
MIN_MODEL_EDGE = 0.04        # model must beat market by 4 pp
MIN_CROSS_EDGE = 0.03        # poly vs bookie divergence
MIN_POLY_LIQUIDITY = 500.0   # USD across top orderbook levels


def is_pregame(snap: EventSnapshot, now: Optional[datetime] = None, grace_seconds: int = 60) -> bool:
    """A game is pre-game if its start_date is in the future. Optimal's `status`
    field is unreliable (stays 'Scheduled' even after first pitch), so we go by
    the wall clock instead."""
    if not snap.start_date:
        return False
    try:
        start = datetime.fromisoformat(snap.start_date.replace("Z", "+00:00"))
    except ValueError:
        return False
    now = now or datetime.now(timezone.utc)
    return (start - now).total_seconds() > -grace_seconds


def kelly_fraction(prob: float, decimal_odds: float, fraction: float = 0.25, cap: float = 0.05) -> float:
    """Fractional Kelly. Returns 0 if no edge."""
    if decimal_odds <= 1.0:
        return 0.0
    b = decimal_odds - 1.0
    f = (b * prob - (1.0 - prob)) / b
    if f <= 0:
        return 0.0
    return min(f * fraction, cap)


def evaluate(snap: EventSnapshot,
             min_model_edge: float = MIN_MODEL_EDGE,
             min_cross_edge: float = MIN_CROSS_EDGE,
             min_liquidity: float = MIN_POLY_LIQUIDITY,
             pregame_only: bool = True) -> list[EdgeSignal]:
    """Emit zero or more EdgeSignals for a snapshot.

    pregame_only=True (default): skips games that have already started, since
    optimal's homeWinProbability isn't updated mid-game and would generate
    spurious "edges" against in-play market prices.
    """
    out: list[EdgeSignal] = []
    if pregame_only and not is_pregame(snap):
        return out
    matchup = f"{snap.away_team.upper()} @ {snap.home_team.upper()}"

    # Model vs best bookmaker line.
    if snap.model_home_prob is not None and snap.bookie_home_prob_best is not None:
        diff = snap.model_home_prob - snap.bookie_home_prob_best
        if abs(diff) >= min_model_edge:
            side = "HOME" if diff > 0 else "AWAY"
            out.append(EdgeSignal(
                event_id=snap.event_id,
                matchup=matchup,
                kind="MODEL_VS_BOOKIE",
                side=side,
                edge=abs(diff),
                model_prob=snap.model_home_prob,
                bookie_prob=snap.bookie_home_prob_best,
                poly_prob=snap.poly_home_prob,
                poly_liquidity_usd=snap.poly_liquidity_usd,
                note=f"model {snap.model_home_prob:.1%} vs best bookie {snap.bookie_home_prob_best:.1%}",
            ))

    # Model vs Polymarket (only if liquid).
    if (snap.model_home_prob is not None and snap.poly_home_prob is not None
            and snap.poly_liquidity_usd >= min_liquidity):
        diff = snap.model_home_prob - snap.poly_home_prob
        if abs(diff) >= min_model_edge:
            side = "HOME" if diff > 0 else "AWAY"
            out.append(EdgeSignal(
                event_id=snap.event_id,
                matchup=matchup,
                kind="MODEL_VS_POLY",
                side=side,
                edge=abs(diff),
                model_prob=snap.model_home_prob,
                bookie_prob=snap.bookie_home_prob_best,
                poly_prob=snap.poly_home_prob,
                poly_liquidity_usd=snap.poly_liquidity_usd,
                note=f"model {snap.model_home_prob:.1%} vs poly {snap.poly_home_prob:.1%}",
            ))

    # Polymarket vs bookmaker (cross-venue divergence — possible arb candidate).
    if (snap.poly_home_prob is not None and snap.bookie_home_prob_consensus is not None
            and snap.poly_liquidity_usd >= min_liquidity):
        diff = snap.poly_home_prob - snap.bookie_home_prob_consensus
        if abs(diff) >= min_cross_edge:
            side = "HOME" if diff > 0 else "AWAY"
            out.append(EdgeSignal(
                event_id=snap.event_id,
                matchup=matchup,
                kind="POLY_VS_BOOKIE",
                side=side,
                edge=abs(diff),
                model_prob=snap.model_home_prob,
                bookie_prob=snap.bookie_home_prob_consensus,
                poly_prob=snap.poly_home_prob,
                poly_liquidity_usd=snap.poly_liquidity_usd,
                note=f"poly {snap.poly_home_prob:.1%} vs bookie consensus {snap.bookie_home_prob_consensus:.1%}",
            ))

    return out


def evaluate_many(snaps: Iterable[EventSnapshot], pregame_only: bool = True) -> list[EdgeSignal]:
    out: list[EdgeSignal] = []
    for s in snaps:
        out.extend(evaluate(s, pregame_only=pregame_only))
    return out
