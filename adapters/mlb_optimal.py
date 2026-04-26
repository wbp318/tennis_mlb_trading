"""MLB adapter that reads JSON snapshots dumped from the optimal MCP.

Workflow:
  1. The Claude session calls optimal MCP tools (get_events, get_game_projections,
     get_game_odds) and writes the raw JSON to data/raw/optimal/mlb/<date>/.
  2. This adapter loads those files and produces EventSnapshots.

Why this split: the MCP isn't directly callable from a long-running Python process,
but the JSON dump is a clean boundary — swap it for a real HTTP client later
without touching the rest of the pipeline.
"""

from __future__ import annotations
import json
from pathlib import Path

from core.models import EventSnapshot
from core.odds_math import parse_american, remove_vig_two_way, vig_pct


class MlbOptimalAdapter:
    league = "mlb"

    def __init__(self, raw_dir: str | Path = "data/raw/optimal/mlb"):
        self.raw_dir = Path(raw_dir)

    def list_snapshots(self, date_yyyymmdd: str) -> list[EventSnapshot]:
        day_dir = self.raw_dir / date_yyyymmdd
        events_path = day_dir / "events.json"
        if not events_path.exists():
            raise FileNotFoundError(
                f"No events dump at {events_path}. "
                f"Generate one by calling optimal MCP and saving to that path."
            )
        events = json.loads(events_path.read_text())

        # Optional per-event projection and odds files keyed by event id.
        projections = self._load_keyed(day_dir / "projections.json")
        odds = self._load_keyed(day_dir / "odds.json")

        snaps: list[EventSnapshot] = []
        for ev in events:
            snaps.append(self._build_snapshot(ev, projections, odds))
        return snaps

    @staticmethod
    def _load_keyed(path: Path) -> dict:
        if not path.exists():
            return {}
        return json.loads(path.read_text())

    def _build_snapshot(self, ev: dict, projections: dict, odds: dict) -> EventSnapshot:
        eid = ev["id"]

        snap = EventSnapshot(
            event_id=eid,
            league="mlb",
            home_team=ev.get("home_team", ""),
            away_team=ev.get("away_team", ""),
            home_display=ev.get("home_display", ""),
            away_display=ev.get("away_display", ""),
            start_date=ev.get("start_date", ""),
            status=ev.get("status", ""),
        )

        # Bookmaker — consensus and best.
        consensus_home = parse_american(ev.get("consensus_home_ml"))
        consensus_away = parse_american(ev.get("consensus_away_ml"))
        if consensus_home is not None and consensus_away is not None:
            home_fair, _ = remove_vig_two_way(consensus_home, consensus_away)
            snap.bookie_home_prob_consensus = home_fair
            snap.bookie_vig_pct = vig_pct(consensus_home, consensus_away)

        best_home = parse_american(ev.get("best_home_ml"))
        best_away = parse_american(ev.get("best_away_ml"))
        if best_home is not None and best_away is not None:
            best_home_fair, _ = remove_vig_two_way(best_home, best_away)
            snap.bookie_home_prob_best = best_home_fair

        # Model — from optimal projections.
        proj = projections.get(eid)
        if proj:
            hwp = proj.get("homeWinProbability")
            # Some payloads nest projections under "projections": {...}; handle both.
            if hwp is None and isinstance(proj.get("projections"), dict):
                hwp = proj["projections"].get("homeWinProbability")
            if hwp is not None:
                snap.model_home_prob = float(hwp)

        return snap
