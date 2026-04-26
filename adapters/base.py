"""Sport adapter protocol.

A sport adapter knows how to produce EventSnapshots for a given league/date,
populated with the model's home-win probability and the vig-stripped bookmaker
probability. Polymarket data is layered in by the pipeline (sport-agnostic).
"""

from __future__ import annotations
from typing import Protocol

from core.models import EventSnapshot


class SportAdapter(Protocol):
    league: str

    def list_snapshots(self, date_yyyymmdd: str) -> list[EventSnapshot]:
        """Return one EventSnapshot per game on the given date.

        Snapshots should have model_home_prob, bookie_home_prob_*, and bookie_vig_pct
        populated where available. Polymarket fields are left None for the pipeline
        to fill in.
        """
        ...
