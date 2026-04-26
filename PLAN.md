# Plan

Living plan for the project. README has the user-facing roadmap; this is the
working document — what's done, what's next, and what's been deliberately
deferred (and why).

## Status — v1 (MLB, read-only)

Shipped:

- `optimal` MCP → JSON dump → `adapters/mlb_optimal.py` reads it
- Polymarket Gamma API → `markets/polymarket.py` (slug-indexed lookup, no orderbook hit)
- Vig stripping, edge math, fractional Kelly in `core/`
- Pre-game wall-clock filter (status field is unreliable)
- Doubleheader detection — Polymarket lookup skipped for repeat matchups
- SQLite log of snapshots + signals
- Side-by-side pre-game / in-play summary

Verified on the 2026-04-26 slate: 17 events ingested, model and best-line
bookmaker within 2–3pp on the two truly pre-game games (no edges flagged), no
phantom signals.

## Next up (in priority order)

### 1. Doubleheader fix

Match Polymarket markets to `optimal` events by start time, not just slug.
Today the second game of any doubleheader is dropped from Polymarket
enrichment. Likely needs Polymarket's per-market `gameId` or `eventDate` field
to disambiguate.

### 2. Tennis adapter

`optimal` does not cover tennis (verified — `get_events(league="atp"|"wta"|"tennis")`
returns empty). Tennis adapter needs its own model + its own odds source.

Plan:

- **Model:** Bayesian serve-percentage approach (Klaassen–Magnus). Beta posterior
  on each player's serve point win %, Monte Carlo of remaining match. The
  zostaff article's Layer 2 is a reasonable starting point but has bugs (final-set
  tiebreak rules, surface-factor application) that need fixing.
- **Odds source:** The-Odds-API (paid, ~$30/mo, easy) or Betfair Exchange
  (free with auth, no account-limiting, takes commission). Start with
  The-Odds-API for v1 reads.
- **Polymarket:** thin liquidity on tennis (often <$5K). Layer in but treat
  as informational, not actionable.
- **Adapter contract:** `list_snapshots(date)` returns one snapshot per
  scheduled match with `model_home_prob` (= P1 wins) populated. The pipeline
  is already sport-agnostic.

### 3. Backtest harness

`optimal` has finished games (`away_score`, `home_score` populated). Pull
historical days, run the pipeline against them, compute realized P&L vs the
flagged signals to actually quantify edge. Until this exists, the "edge" claim
is unproven.

Suggested layout:

- `backtest.py` walks a date range, regenerates snapshots from a
  `data/raw/optimal/mlb/<date>/` cache, evaluates with same `core/decision`
  thresholds, joins to game outcomes, prints hit-rate + ROI per signal kind.

### 4. Multi-snapshot history

Right now each run writes a fresh snapshot row. Useful next move: take
snapshots every N minutes leading up to first pitch and chart how model vs
market drift converges. Reveals whether divergence is real signal or just lag.

### 5. Streamlit dashboard

One-screen view: today's slate, pregame edges sorted, sparkline of
model-vs-market history per game. No betting buttons.

## Deliberately deferred (from the source article)

Each of these was in the zostaff article and was cut from v1. The bar to
re-include: must show measurable edge in backtest first.

- **Layer 1 — Court Vision (YOLO + homography).** Multi-month build, requires
  trained ball/keypoint models that don't ship anywhere, requires legal video
  access, and the predictive value of CV features beyond serve % is unproven.
- **Layer 4 — Claude Intelligence (news/press parsing).** Possibly useful, but
  the market reads press conferences within minutes too; the latency edge is
  not obvious. Cheap to add later when we have a baseline.
- **Auto-execution.** No execution code. Bookmaker accounts get limited fast
  on systematic profit; Betfair Exchange or Polymarket CLOB are the realistic
  venues. Don't wire until the model has a backtested edge that survives
  vig + commission + slippage.

## Open questions

- Does optimal expose live in-game projections anywhere? Right now
  `homeWinProbability` is pre-game only. If yes, the in-play half of the
  pipeline becomes useful too.
- What's Polymarket MLB market resolution look like in practice? Are there
  edge cases (suspended games, weather, etc.) that could trap a position?
- How sticky is `optimal`'s schema? If `homeWinProbability` ever moves under
  `projections.projections[0]` instead of top-level, `mlb_optimal.py` already
  handles both — but worth re-checking after a few weeks of use.
