# Research Roadmap

## Track 1: Portfolio Research for A-Share Equities

- The [historical experiment](backtest_integrity.md) uses effective membership intervals, causal ranking, next-open fills and an independent replay command.
- Compare PPO against the zero-residual, equal-weight and signal-ranked portfolios. Track both CSI 300 total return and price return.
- Before reusing rankings in a decision-support product, review missing quotes, corporate actions, and costs. Reserve a fresh forward period for evaluation.

## Local investment research desktop

- [Zhiheng](studio.md) now separates 5-session and 63-session plans across three markets. It includes a searchable equity directory, filings, news, industry observations, watchlists and locally recorded positions.
- Compare four price rankings, delayed constituent snapshots, dated financial reports and opening conditions in the [validation workflow](studio_validation.md). The first pre-open allocation for each date and horizon remains frozen for forward review.
- The next research priority is to grow the point-in-time archive and test full plans prospectively. Track revisions and omitted issuers, compare with simple investable baselines and retain decisions that stayed in cash.
- Any future language model integration should link claims to timestamped sources and expose disagreements. Evaluate omissions and unsupported claims separately from financial performance. Keep allocation and order placement under human control.

## Track 2: Rule-Based Quant

- Keep the SMA crossover baseline intact while expanding to momentum, mean reversion, and breakout systems
- Support both the native backtest engine and an optional `backtesting.py` engine
- Reuse the same artifact layout and summary metrics as the portfolio workflow where possible

## Track 3: Legacy Single-Asset RL

- Preserve the old PPO starter for backward compatibility and quick single-symbol experiments
- Keep it isolated from the new portfolio workflow so research changes do not break legacy configs
- Use it as a migration reference rather than the long-term default path

## Execution Layer

- Keep `vn.py` integration at the mock adapter level until the research workflow is stable
- Standardize target weights, trade instructions, lot size handling, and A-share cost rules before any live adapters

## Shared Infrastructure

- Use one config model for provider, features, workflow segments, RL settings, and market rules
- Keep one download script and one artifact structure across rule-based, portfolio, and legacy paths
- Prefer additive adapters and compatibility shims over destructive rewrites so experiments remain reproducible
