# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Run

```bash
pip install -r requirements.txt
python pipeline.py --league mlb --date YYYYMMDD          # full run
python pipeline.py --league mlb --date YYYYMMDD --no-polymarket   # skip the Polymarket leg
```

There are no tests, no linter config, and no build step yet. If you add tests, default to `pytest` and put them under `tests/`.

## The MCP-to-JSON bridge (read this first)

The MLB adapter does **not** call the `optimal` MCP at runtime — the MCP only exists in a Claude Code session, not in the user's long-running Python process. Instead:

1. Claude (you) calls `mcp__optimal__get_events` and `mcp__optimal__get_game_projections` during a session and dumps the JSON to:
   - `data/raw/optimal/mlb/<YYYYMMDD>/events.json` — raw event list as returned by the MCP
   - `data/raw/optimal/mlb/<YYYYMMDD>/projections.json` — `{event_id: {"homeWinProbability": float}}`
2. `adapters/mlb_optimal.py` reads those files and builds `EventSnapshot`s.

Polymarket is different — `markets/polymarket.py` hits Polymarket's public Gamma API directly via `requests`, no MCP, no auth. Sport adapters (model side) come through the JSON bridge; markets (price side) talk to public APIs.

When the user asks for a fresh run, you generally need to refresh the optimal dumps for that date before running the script.

## Critical invariants — don't "fix" these without thinking

These came from real bugs hit during the v1 build and are documented here so they don't get re-broken:

- **`optimal`'s `status` field is unreliable** — it stays `"Scheduled"` long after first pitch. `core/decision.is_pregame()` uses `start_date` vs `datetime.now(UTC)` instead. If you switch any logic back to using `status`, you will reintroduce phantom edges.
- **`optimal`'s `homeWinProbability` is pre-game only** and never updates mid-game. The pipeline filters in-play games out of edge evaluation for this reason. Don't compare in-play Polymarket prices to a stale pre-game model and call the gap an "edge."
- **Polymarket per-game slugs are date-keyed, not time-keyed** — `mlb-{away}-{home}-{YYYY-MM-DD}`. A doubleheader has **one** Polymarket market that tracks the first game. `pipeline.enrich_with_polymarket` deliberately skips Polymarket enrichment for any matchup that appears more than once on the date. Fixing this properly means matching by start time, not slug.
- **Polymarket Gamma API quirks:** the `tag` param is silently ignored; use `tag_slug` (e.g. `tag_slug=mlb`). `q=` free-text search is also ignored — filter client-side after pulling the indexed events.
- **Polymarket `outcomes` and `outcomePrices`** come back as JSON-encoded *strings*, not lists. The client decodes them; preserve that.

## Architecture in one screen

```
Claude session  →  optimal MCP  →  data/raw/optimal/mlb/<date>/*.json
                                              │
                                              ▼
                          adapters/mlb_optimal.py
                                              │  EventSnapshot (model + bookie probs, vig stripped)
                                              ▼
                          pipeline.enrich_with_polymarket()  ◄── markets/polymarket.py (Gamma API live)
                                              │  EventSnapshot now has poly_home_prob + poly_liquidity
                                              ▼
                          core/decision.evaluate_many()
                                              │  list[EdgeSignal] (only on pregame snapshots)
                                              ▼
                          sqlite: data/snapshots.sqlite (snapshots + signals tables)
                          stdout: pre-game / in-play summary + edge list
```

Three signal kinds in `core/decision`: `MODEL_VS_BOOKIE`, `MODEL_VS_POLY`, `POLY_VS_BOOKIE` (cross-venue divergence — the closest thing to an arbitrage candidate).

`core/odds_math.py` handles american↔decimal↔implied conversion plus two-way vig stripping. All probabilities throughout the pipeline are normalized to `P(home wins)`.

## Adding a sport adapter

Implement `adapters/base.SportAdapter` (a `Protocol`): one method, `list_snapshots(date_yyyymmdd) -> list[EventSnapshot]`. Populate `model_home_prob` and the `bookie_home_prob_*` fields; leave `poly_*` for the pipeline to fill in. Register it in `pipeline.get_adapter()`.

Tennis is the planned next adapter. Note that `optimal` does **not** cover tennis (verified — schema lists team-sport leagues only and `get_events(league="atp"|"wta"|"tennis")` returns empty), so a tennis adapter needs its own model (the article's Bayesian serve-percentage approach is the natural starting point) and its own odds source (likely The-Odds-API or Betfair Exchange).

## Reference material

- `x-article-tennis.py` (gitignored) — verbatim copy of the zostaff X article that inspired the architecture. It's plain text saved with a `.py` extension because of embedded code blocks; not runnable. Read it for context on the deferred layers (court CV, Claude intel, auto-execution).
- The article had no backtest or P&L. The repo deliberately ships only the unhyped subset; do not ship the deferred layers without proving edge first.

## Auto-memory

User-level memory for this project lives at:
```
C:\Users\Tap Parker Farms\.claude\projects\C--Users-Tap-Parker-Farms-tennis-trading\memory\
```
Check `MEMORY.md` there at session start for project context the user has accumulated across sessions (current scope, deferred items, prior decisions).
