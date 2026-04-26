"""Shared dataclasses for the edge pipeline."""

from __future__ import annotations
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Optional, Any


@dataclass
class EventSnapshot:
    """A single point-in-time view of one game across model + bookmaker + Polymarket."""
    event_id: str
    league: str
    home_team: str
    away_team: str
    home_display: str
    away_display: str
    start_date: str
    status: str

    # All probabilities are P(home wins).
    model_home_prob: Optional[float] = None         # from optimal projections
    bookie_home_prob_consensus: Optional[float] = None  # vig-stripped consensus
    bookie_home_prob_best: Optional[float] = None       # vig-stripped best line
    bookie_vig_pct: Optional[float] = None
    poly_home_prob: Optional[float] = None
    poly_liquidity_usd: float = 0.0
    poly_market_slug: Optional[str] = None

    snapshot_ts: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EdgeSignal:
    """A flagged divergence between sources."""
    event_id: str
    matchup: str  # "AWAY @ HOME"
    kind: str     # "MODEL_VS_BOOKIE" | "MODEL_VS_POLY" | "POLY_VS_BOOKIE"
    side: str     # "HOME" | "AWAY"
    edge: float   # model_or_truer - market, in probability points
    model_prob: Optional[float]
    bookie_prob: Optional[float]
    poly_prob: Optional[float]
    poly_liquidity_usd: float
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
