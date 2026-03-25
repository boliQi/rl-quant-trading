# Research Roadmap

## Track 1: Rule-Based Quant

- Expand from SMA crossover to momentum, mean reversion, and breakout systems
- Add portfolio constraints, turnover limits, and benchmark comparison
- Build reusable backtest reports for non-RL baselines

## Track 2: RL for US Equities

- Start with single-asset daily PPO experiments
- Add transaction costs, walk-forward evaluation, and benchmark tracking
- Compare PPO against non-RL baselines in the same market regime

## Track 3: RL for A-Share Equities

- Start with Yahoo Finance compatible tickers such as `600519.SS` and `000001.SZ`
- Encode market-specific cost and liquidity assumptions in configs
- Add A-share specific rules later, such as lot size and trading session constraints

## Shared Infrastructure

- Reuse one data pipeline, one config model, and one artifact layout
- Keep short-lived feature branches for development, not long-lived product branches
- Grow toward multi-asset, portfolio-level decision making after the single-asset baselines are stable
