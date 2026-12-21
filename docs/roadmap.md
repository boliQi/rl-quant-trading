# Research Roadmap

## Track 1: Portfolio Research for A-Share Equities

- Use CSI300 as the initial research universe with a static constituent snapshot
- Standardize on provider-based ingestion and alpha-style feature generation
- Export a Qlib-style local bundle for research workflows and offline analysis
- Compare PPO portfolio allocation against benchmark, equal-weight, and signal-ranked baselines
- Keep the action universe constrained to top-20 candidates plus cash for the first iteration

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
