# Quant Research Workspace

This repository now uses one codebase for three product directions:

1. Traditional rule-based quant strategies
2. Reinforcement learning for US equities
3. Reinforcement learning for A-share equities

The goal is to share data loading, feature engineering, evaluation, and experiment structure while keeping each research track isolated through configs and modules instead of long-lived Git branches.

## Repository Layout

- `configs/rule_based/`: configs for human-designed strategies
- `configs/rl/`: configs for reinforcement learning experiments
- `scripts/`: data download and execution entrypoints
- `src/rl_quant_trading/common/`: shared config, data, env, and backtest code
- `src/rl_quant_trading/rule_based/`: traditional strategy implementations
- `src/rl_quant_trading/rl/`: RL training pipeline
- `docs/`: roadmap and architecture notes

## Suggested Git Workflow

- Keep `main` stable
- Use short-lived feature branches such as `feature/rule-based`, `feature/rl-us`, and `feature/rl-cn`
- Merge back into `main` after each sub-feature is validated

This keeps the three directions visible in one repository and avoids using branches as permanent storage for separate projects.

## Quick Start

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .[dev]
python scripts/download_data.py --config configs/rule_based/us_sma_crossover.yaml
python scripts/run_rule_based.py --config configs/rule_based/us_sma_crossover.yaml
python scripts/download_data.py --config configs/rl/us_ppo.yaml
python scripts/train_rl_agent.py --config configs/rl/us_ppo.yaml
```

## Example Tickers

- US equities: `AAPL`, `MSFT`, `SPY`
- A-share equities on Yahoo Finance: `600519.SS`, `000001.SZ`

## Current Baselines

- Rule-based: simple moving average crossover
- RL US: PPO starter on daily US equity data
- RL CN: PPO starter on daily A-share data

## Disclaimer

This project is for research and education only. It is not investment advice.
