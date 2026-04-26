# tennis_mlb_trading

Sport-agnostic edge-detection pipeline that compares a fair-value model probability
to bookmaker odds and Polymarket prices, flags divergence, and logs everything to
SQLite. **MLB first; tennis adapter to follow.** Read-only — no betting, no
auto-execution.

The pipeline answers one question per game per snapshot: *does the model
disagree with the market enough to be worth a closer look?*

## What it does

- Pulls game projections and per-sportsbook moneyline odds for today's MLB slate
  from the `optimal` MCP (model side) and from Polymarket's public Gamma API
  (prediction-market side).
- Strips bookmaker vig with a simple two-way normalization, computes implied home
  win probability for each source.
- Filters out games that have already started — `optimal`'s `homeWinProbability`
  is pre-game and never updates, so comparing it to live in-play prices is
  meaningless and produces phantom edges.
- Skips doubleheader entries — Polymarket only has one market per matchup per
  day, so the second game of a doubleheader can't be priced this way without
  more work.
- Flags three signal kinds: model vs best bookmaker, model vs Polymarket,
  Polymarket vs bookmaker (cross-venue divergence — possible arb candidate if
  liquidity is real).

## Quick start

```bash
pip install -r requirements.txt
python pipeline.py --league mlb --date YYYYMMDD
```

The MLB adapter reads from `data/raw/optimal/mlb/<date>/{events,projections}.json`,
which are dumped from the `optimal` MCP. To refresh today's dumps you currently
need a Claude Code session with MCP access — the pipeline itself is a normal
Python script and can be wired to any data source by writing a new file in
`adapters/`.

Useful flags:

- `--no-polymarket` — skip the Polymarket enrichment step (faster, fewer external
  calls).

Snapshots and signals are written to `data/snapshots.sqlite`.

## Architecture

```
core/
  models.py        EventSnapshot, EdgeSignal dataclasses
  odds_math.py     american ↔ decimal ↔ implied, vig stripping
  decision.py      edge thresholds, pregame filter, fractional Kelly

adapters/
  base.py          SportAdapter protocol
  mlb_optimal.py   reads JSON dumped from the optimal MCP

markets/
  polymarket.py    Gamma API client; one call indexes all active MLB events
                   by slug (mlb-{away}-{home}-{YYYY-MM-DD})

pipeline.py        orchestrator: load → enrich with Polymarket → evaluate → log
```

Adding a new sport is a matter of writing one adapter that satisfies
`SportAdapter` — the rest of the pipeline is sport-agnostic.

## Known limitations (read this before trusting the output)

- **Model staleness mid-game.** `optimal`'s `homeWinProbability` reflects
  pre-game state only. The pipeline filters in-play games out of edge
  evaluation; in-play rows are still printed for reference.
- **Doubleheaders.** Polymarket has one moneyline market per `(home, away, date)`
  tuple, so the second game of a doubleheader is currently dropped from
  Polymarket enrichment. A real fix would map by start time, not slug.
- **Polymarket liquidity.** Looks healthy on top-tier MLB markets ($30K–$650K)
  but the `liquidityNum` field is a rough indicator, not the same as actually
  filling a meaningful position. Treat as "is there a market here at all?" not
  "can I trade size."
- **No execution.** This is read-only on purpose. Don't wire it to an
  exchange or sportsbook before backtesting properly. The article that
  inspired this had no backtest or P&L either; the edge claim is unproven.
- **Tennis is not yet implemented.** `optimal` doesn't cover tennis, so the
  tennis adapter will need a different model and odds source (likely the
  Bayesian serve-percentage approach from the source article plus a third-party
  odds API).

## Roadmap

- Tennis adapter using a Bayesian serve-percentage model (Klaassen–Magnus style)
  + Betfair Exchange or The-Odds-API for moneyline odds.
- Better doubleheader handling — match Polymarket markets to `optimal` events
  by start time.
- Multi-run history view: drift of model vs market over the days leading up to
  a game.
- Simple Streamlit dashboard.
- Backtest harness against finished games to actually quantify edge.

## Credits

Architecture inspired by a five-layer concept piece on tennis trading by
@zostaff on X. The original article proposes computer vision + Bayesian live
updates + Polymarket + bookmaker arbitrage + Claude. This repo deliberately
ships only the unhyped subset (data + market bridge + decision + log) and
defers CV, intel, and execution as unproven.

## License

MIT — see `LICENSE`.
