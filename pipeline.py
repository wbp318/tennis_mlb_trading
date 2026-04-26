"""End-to-end pipeline: load adapter snapshots, layer Polymarket prices on top,
evaluate divergence, persist to sqlite, print a one-screen summary.

Usage:
    python pipeline.py --league mlb --date 20260426
    python pipeline.py --league mlb --date 20260426 --no-polymarket
"""

from __future__ import annotations
import argparse
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from core.decision import evaluate_many, is_pregame
from core.models import EventSnapshot
from adapters.mlb_optimal import MlbOptimalAdapter
from markets.polymarket import PolymarketClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("pipeline")

DB_PATH = Path("data/snapshots.sqlite")


def get_adapter(league: str):
    if league == "mlb":
        return MlbOptimalAdapter()
    raise ValueError(f"No adapter registered for league {league!r}")


def enrich_with_polymarket(snaps: list[EventSnapshot]) -> None:
    client = PolymarketClient()
    client.refresh_mlb_index()

    # Polymarket per-game slugs are date-based (no game-of-day suffix), so a
    # doubleheader has only one market — and it tracks the earlier game. Skip
    # Polymarket enrichment for any matchup that appears more than once today
    # to avoid attributing the first game's market state to the second game.
    counts: dict[tuple[str, str, str], int] = {}
    for s in snaps:
        key = (s.away_team, s.home_team, (s.start_date or "")[:10])
        counts[key] = counts.get(key, 0) + 1

    for s in snaps:
        game_date = (s.start_date or "")[:10]
        if not game_date:
            continue
        if counts.get((s.away_team, s.home_team, game_date), 0) > 1:
            logger.info("Skipping Polymarket for doubleheader entry %s @ %s",
                        s.away_display, s.home_display)
            continue
        try:
            quote = client.quote_for(s.away_team, s.home_team, game_date, s.home_display)
        except Exception as e:
            logger.warning("Polymarket lookup failed for %s @ %s: %s",
                           s.away_display, s.home_display, e)
            continue
        if not quote:
            continue
        s.poly_home_prob = quote.home_prob
        s.poly_liquidity_usd = quote.liquidity_usd
        s.poly_market_slug = quote.market_slug


def init_db(path: Path = DB_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS snapshots (
            snapshot_ts TEXT,
            event_id TEXT,
            league TEXT,
            home_team TEXT, away_team TEXT,
            home_display TEXT, away_display TEXT,
            start_date TEXT, status TEXT,
            model_home_prob REAL,
            bookie_home_prob_consensus REAL,
            bookie_home_prob_best REAL,
            bookie_vig_pct REAL,
            poly_home_prob REAL,
            poly_liquidity_usd REAL,
            poly_market_slug TEXT,
            PRIMARY KEY (snapshot_ts, event_id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS signals (
            snapshot_ts TEXT,
            event_id TEXT,
            matchup TEXT,
            kind TEXT,
            side TEXT,
            edge REAL,
            model_prob REAL,
            bookie_prob REAL,
            poly_prob REAL,
            poly_liquidity_usd REAL,
            note TEXT
        )
    """)
    return conn


def persist(conn: sqlite3.Connection, snaps: list[EventSnapshot], signals) -> None:
    snap_rows = [
        (s.snapshot_ts, s.event_id, s.league, s.home_team, s.away_team,
         s.home_display, s.away_display, s.start_date, s.status,
         s.model_home_prob, s.bookie_home_prob_consensus, s.bookie_home_prob_best,
         s.bookie_vig_pct, s.poly_home_prob, s.poly_liquidity_usd, s.poly_market_slug)
        for s in snaps
    ]
    conn.executemany("""
        INSERT OR REPLACE INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, snap_rows)

    ts = datetime.now(timezone.utc).isoformat()
    sig_rows = [
        (ts, sig.event_id, sig.matchup, sig.kind, sig.side, sig.edge,
         sig.model_prob, sig.bookie_prob, sig.poly_prob, sig.poly_liquidity_usd, sig.note)
        for sig in signals
    ]
    conn.executemany("""
        INSERT INTO signals VALUES (?,?,?,?,?,?,?,?,?,?,?)
    """, sig_rows)
    conn.commit()


def fmt_pct(p):
    return f"{p:.1%}" if p is not None else "  --  "


def print_summary(snaps: list[EventSnapshot], signals) -> None:
    pregame = [s for s in snaps if is_pregame(s)]
    inplay = [s for s in snaps if not is_pregame(s)]

    def _row(s):
        matchup = f"{s.away_team.upper()} @ {s.home_team.upper()}"
        vig = f"{s.bookie_vig_pct:.1%}" if s.bookie_vig_pct is not None else "  -- "
        liq = f"{s.poly_liquidity_usd:,.0f}" if s.poly_liquidity_usd else "    --"
        return (f"{s.status[:14]:<14} {matchup:<32} "
                f"{fmt_pct(s.model_home_prob):>7} "
                f"{fmt_pct(s.bookie_home_prob_best):>7} "
                f"{fmt_pct(s.poly_home_prob):>7} "
                f"{liq:>9} {vig:>6}")

    header = f"{'STATUS':<14} {'AWAY @ HOME':<32} {'MODEL':>7} {'BOOK':>7} {'POLY':>7} {'LIQ$':>9} {'VIG':>6}"

    print()
    print("== PRE-GAME ==")
    print(header)
    print("-" * len(header))
    for s in sorted(pregame, key=lambda x: x.start_date):
        print(_row(s))

    print()
    print("== IN-PLAY / FINAL  (model is pre-game only — POLY/BOOK shown for reference, no edge flags) ==")
    print(header)
    print("-" * len(header))
    for s in sorted(inplay, key=lambda x: x.start_date):
        print(_row(s))

    print()
    if not signals:
        print("No pre-game edges flagged at current thresholds.")
        return
    print(f"{'KIND':<18} {'SIDE':<5} {'EDGE':>6}  MATCHUP                          NOTE")
    print("-" * 100)
    for sig in sorted(signals, key=lambda x: -x.edge):
        print(f"{sig.kind:<18} {sig.side:<5} {sig.edge:>5.1%}  {sig.matchup:<32}  {sig.note}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--league", default="mlb")
    ap.add_argument("--date", required=True, help="YYYYMMDD")
    ap.add_argument("--no-polymarket", action="store_true",
                    help="Skip the Polymarket enrichment step")
    args = ap.parse_args()

    adapter = get_adapter(args.league)
    snaps = adapter.list_snapshots(args.date)
    logger.info("Loaded %d snapshots for %s on %s", len(snaps), args.league, args.date)

    if not args.no_polymarket:
        enrich_with_polymarket(snaps)

    signals = evaluate_many(snaps)
    logger.info("Flagged %d signals", len(signals))

    conn = init_db()
    try:
        persist(conn, snaps, signals)
    finally:
        conn.close()

    print_summary(snaps, signals)


if __name__ == "__main__":
    main()
