# Research Roadmap

## Track 1: Portfolio Research for A-Share Equities

- The [historical experiment](backtest_integrity.md) uses effective membership intervals, causal ranking, next-open fills and an independent replay command.
- Compare PPO against the zero-residual, equal-weight and signal-ranked portfolios. Track both CSI 300 total return and price return.
- Before reusing rankings in a decision-support product, review missing quotes, corporate actions, and costs. Reserve a fresh forward period for evaluation.

## Planned investment research software

- Keep research and replay callable without a UI. The first integration points are the data manifest, workflow metadata, daily return files and replay report.
- Add time-stamped filings and events with source links and correction history. Filter by the time information became available.
- Show a watchlist and portfolio review with supporting evidence, uncertainty and risk. Leave investment decisions to the user. Evaluate any added model against the existing controls.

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
