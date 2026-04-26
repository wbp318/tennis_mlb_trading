"""Polymarket read-only client for MLB per-game moneylines.

Polymarket's Gamma API serves per-game events with deterministic slugs:
    mlb-{away_abbr}-{home_abbr}-{YYYY-MM-DD}

Each event has multiple markets (moneyline, spread, total, NRFI). The moneyline
market shares the event slug. `outcomes` and `outcomePrices` are JSON-encoded
strings inside the market dict.

We pull all active MLB events in one call and look matchups up by slug — no
orderbook fetch needed for v1 since the event payload already carries
outcomePrices and liquidity.
"""

from __future__ import annotations
import json
import logging
import re
from dataclasses import dataclass
from typing import Optional, Any

import requests

PER_GAME_SLUG = re.compile(r"^mlb-[a-z]{2,4}-[a-z]{2,4}-\d{4}-\d{2}-\d{2}$")

logger = logging.getLogger(__name__)

GAMMA_URL = "https://gamma-api.polymarket.com"
DEFAULT_TIMEOUT = 15


@dataclass
class PolymarketQuote:
    market_slug: str
    home_prob: Optional[float]      # 0..1
    away_prob: Optional[float]
    liquidity_usd: float
    volume_usd: float


class PolymarketClient:
    def __init__(self, timeout: int = DEFAULT_TIMEOUT):
        self.timeout = timeout
        self.session = requests.Session()
        self._mlb_index: dict[str, dict] = {}

    def _fetch_mlb_events(self) -> list[dict]:
        try:
            r = self.session.get(
                f"{GAMMA_URL}/events",
                params={"tag_slug": "mlb", "active": "true", "closed": "false", "limit": 500},
                timeout=self.timeout,
            )
            r.raise_for_status()
            return r.json() or []
        except requests.RequestException as e:
            logger.warning("Gamma fetch failed: %s", e)
            return []

    def refresh_mlb_index(self) -> None:
        """Pull all active MLB events and index per-game ones by slug."""
        events = self._fetch_mlb_events()
        self._mlb_index = {
            ev["slug"]: ev for ev in events
            if ev.get("slug") and PER_GAME_SLUG.match(ev["slug"])
        }
        logger.info("Polymarket index: %d per-game MLB events", len(self._mlb_index))

    @staticmethod
    def _decode(value: Any) -> Any:
        """Polymarket sometimes returns lists as JSON-encoded strings. Normalize."""
        if isinstance(value, str):
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return None
        return value

    def quote_for(self, away_abbr: str, home_abbr: str, game_date: str,
                   home_display: str) -> Optional[PolymarketQuote]:
        """game_date in YYYY-MM-DD."""
        if not self._mlb_index:
            self.refresh_mlb_index()

        slug = f"mlb-{away_abbr.lower()}-{home_abbr.lower()}-{game_date}"
        event = self._mlb_index.get(slug)
        if not event:
            return None

        # The moneyline market shares the event slug. Find it.
        ml_market = None
        for m in event.get("markets") or []:
            if m.get("slug") == slug:
                ml_market = m
                break
        if not ml_market:
            return None

        outcomes = self._decode(ml_market.get("outcomes")) or []
        prices = self._decode(ml_market.get("outcomePrices")) or []
        if len(outcomes) != 2 or len(prices) != 2:
            return None

        # Match home by alias/name. home_display from optimal looks like "Atlanta Braves".
        home_idx = None
        for i, name in enumerate(outcomes):
            if name and name.lower() in home_display.lower():
                home_idx = i
                break
        if home_idx is None:
            # Fallback: the second outcome is conventionally home in these slugs.
            home_idx = 1

        try:
            home_p = float(prices[home_idx])
            away_p = float(prices[1 - home_idx])
        except (TypeError, ValueError):
            return None

        liquidity = float(ml_market.get("liquidityNum") or ml_market.get("liquidity") or 0)
        volume = float(ml_market.get("volumeNum") or ml_market.get("volume") or 0)

        return PolymarketQuote(
            market_slug=slug,
            home_prob=home_p,
            away_prob=away_p,
            liquidity_usd=liquidity,
            volume_usd=volume,
        )
