# Quant Research Workspace

This repository now centers on one primary workflow and two supporting tracks:

1. Portfolio research for A-share equities on a CSI300 universe
2. Traditional rule-based quant strategies
3. Legacy single-asset reinforcement learning experiments

The mainline architecture uses provider-based data ingestion, alpha-style feature engineering, Qlib-style local bundles, portfolio baselines, and a weight-based RL environment. The legacy single-asset PPO starter remains available for backward compatibility, but the default examples and configs now point to the portfolio workflow.

## Repository Layout

- `configs/portfolio/`: portfolio research configs for the new default workflow
- `configs/rule_based/`: configs for human-designed strategies
- `configs/rl/`: legacy single-asset RL configs kept for compatibility
- `scripts/`: data download, portfolio training, and legacy entrypoints
- `src/rl_quant_trading/common/`: shared config, data, env, and backtest code
- `src/rl_quant_trading/portfolio/`: portfolio panel building, baselines, and PPO pipeline
- `src/rl_quant_trading/rule_based/`: traditional strategy implementations and optional `backtesting.py` adapter
- `src/rl_quant_trading/execution/`: mock execution adapters for future `vn.py` integration
- `docs/`: roadmap, automation architecture, and research notes

## Environment Setup

### Main research environment

```powershell
conda env create -f environment.yml
conda activate quant
```

### Optional execution environment

```powershell
conda env create -f environment.execution.yml
conda activate quant-research-execution
```

### Pip-only fallback

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .[dev]
```

## Quick Start

### 1. Download and prepare the default CSI300 portfolio dataset

```powershell
python scripts/download_data.py --config configs/portfolio/cn_csi300_ppo.yaml
```

This writes the processed CSV dataset and a Qlib-style local bundle under `data/qlib/`.

For a broader and longer local A-share research dataset, run:

```powershell
python scripts/expand_market_data.py --config configs/data/cn_csi300_daily_expansion.yaml
```

The expansion job downloads one symbol at a time, tolerates per-symbol failures, exports a feature dataset plus Qlib-style bundle, and writes a coverage manifest under `artifacts/data_expansion/`.

### 2. Run the portfolio research pipeline

```powershell
python scripts/train_portfolio_agent.py --config configs/portfolio/cn_csi300_ppo.yaml
python scripts/train_portfolio_agent.py --config configs/portfolio/cn_csi300_daily_expanded_ppo.yaml
```

This exports signal scores, baseline comparisons, workflow metadata, and, when `stable-baselines3` is installed, PPO portfolio artifacts under `artifacts/portfolio/`. The expanded configuration trains on 2018-2023, validates on 2024, tests on 2025-2026, and rebalances every 20 trading days across a daily CSI300 candidate pool. It uses an equal-weight residual allocation prior, 40 candidates selected by 2021-2024 grouped walk-forward robustness, and the best PPO checkpoint every 5,000 steps using validation return, Sharpe, drawdown, turnover, and blocked trades. A separate 2021-2024 grouped walk-forward comparison selected the 20-day interval over 5-day and 10-day alternatives by robustness score; the 10-candidate experiment remains an aggressive research result rather than the default because its stronger 2025-2026 return was not supported by the multi-year selection score. `workflow.rebalance_frequency` accepts `daily`, `weekly`, `monthly`, or a positive step interval; positions are held unchanged between rebalances in both RL and baseline evaluations.

### 3. Run one automated intraday rebalance cycle

```powershell
python scripts/run_daily_pipeline.py --config configs/automation/cn_intraday_rebalance.yaml
```

This refreshes recent 30-minute historical data, rebuilds features, optionally trains/simulates the portfolio policy, and exports target weights plus mock trade instructions under `artifacts/automation/`.

### 4. Sweep portfolio RL reward settings

```powershell
python scripts/sweep_portfolio_rewards.py --config configs/portfolio/cn_csi300_reward_sweep.yaml
python scripts/sweep_portfolio_rewards.py --config configs/portfolio/cn_csi300_daily_expanded_candidate_sweep.yaml
python scripts/sweep_portfolio_rewards.py --config configs/portfolio/cn_csi300_daily_expanded_candidate_walk_forward.yaml
python scripts/sweep_portfolio_rewards.py --config configs/portfolio/cn_csi300_daily_expanded_rebalance_walk_forward.yaml
```

This runs multiple PPO portfolio experiments with reward or nested configuration overrides, ranks them by a validation-set composite score, and writes `sweep_results.csv`, `sweep_summary.json`, and `best_config.yaml` under `artifacts/portfolio/`. The expanded candidate sweep compares 10-40 daily candidates while retaining validation-only checkpoint selection. Variants can also declare `group` and `fold`; grouped sweeps write `group_results.csv` with cross-fold mean, worst-case, dispersion, positive-fold ratio, and a robustness score. The candidate-count and rebalance-frequency walk-forward configs use yearly 2021-2024 validation folds without consulting the 2025-2026 evaluation period.

### 5. Build the unified RL experiment leaderboard

```powershell
python scripts/build_experiment_leaderboard.py --artifacts-dir artifacts
```

This scans portfolio RL and single-asset RL artifacts, computes a performance `score` from return, excess return, Sharpe, drawdown, turnover, and blocked trades, then ranks by an `objective_score` that also rewards broader symbol coverage, longer calendar coverage, higher data completeness, month-by-month return stability, and optional single-stock walk-forward validation. It also writes a `robust_objective_score`: single-stock scores are confidence-discounted by their profitable walk-forward-fold ratio, receive a modest walk-forward bonus, and are penalized for negative holdout return or fewer than half profitable folds. This keeps peak-return and balanced repeatability rankings visible separately. It writes `experiment_leaderboard.csv` and `experiment_leaderboard_summary.json`.

For older artifacts that were generated before coverage metadata existed, backfill the metadata without retraining:

```powershell
python scripts/backfill_experiment_metadata.py --config configs/portfolio/cn_a_share_intraday_yfinance_sample_ppo.yaml
```

### 6. Run the RL objective suite

```powershell
python scripts/run_rl_objective_suite.py --config configs/objective/cn_rl_objective_suite.yaml
```

This reruns the configured RL sweeps, rebuilds the leaderboard, and writes `rl_objective_report.json` plus `rl_objective_report.md` under `artifacts/objective/`. The report calls out the current best portfolio run, best single-stock run, universe/history coverage, and the next gaps to close.

### 7. Run the rule-based baseline

```powershell
python scripts/download_data.py --config configs/rule_based/us_sma_crossover.yaml
python scripts/run_rule_based.py --config configs/rule_based/us_sma_crossover.yaml
```

### 8. Run the legacy single-asset RL starter

```powershell
python scripts/download_data.py --config configs/rl/us_ppo.yaml
python scripts/train_rl_agent.py --config configs/rl/us_ppo.yaml
```

The legacy single-asset run saves the PPO model plus out-of-sample `eval_trades.csv` and `eval_summary.json` artifacts so single-stock buy/sell policies can be compared by return, drawdown, Sharpe, turnover, and benchmark return.

If `stable-baselines3` is not installed, run the dependency-light tabular Q-learning baseline instead:

```powershell
python scripts/download_data.py --config configs/rl/us_q_learning.yaml
python scripts/train_rl_agent.py --config configs/rl/us_q_learning.yaml
```

To train and compare one Q-learning policy per symbol from a multi-stock dataset:

```powershell
python scripts/sweep_single_asset_q_learning.py --config configs/rl/cn_a_share_q_learning_sweep.yaml
python scripts/sweep_single_asset_q_learning.py --config configs/rl/cn_csi300_daily_q_learning_sweep.yaml
python scripts/build_experiment_leaderboard.py --artifacts-dir artifacts
```

When `sweep.walk_forward.enabled` is true, the single-stock sweep retrains each symbol over rolling train/eval windows and writes `walk_forward_folds.csv` plus `walk_forward_*` summary fields into each artifact's metadata and the leaderboard. Sweep results are ranked by `selection_score`, which combines out-of-sample return, excess return, Sharpe, drawdown, turnover, and walk-forward robustness.

## Current Baselines

- Portfolio benchmark: universe mean return fallback or configured benchmark symbol
- Portfolio baseline 1: top-20 equal weight portfolio
- Portfolio baseline 2: signal-ranked portfolio
- Rule-based baseline: simple moving average crossover
- Legacy RL baseline: single-asset PPO starter

## Notes

- The portfolio pipeline supports daily and intraday A-share research; live trading still requires broker integration and stronger risk controls.
- `vn.py` integration is currently mock/interface-only.
- `backtesting.py`, `akshare`, `lightgbm`, and `scikit-learn` are configured through the research environment.
- The portfolio workflow exports a Qlib-style local bundle under `data/qlib/`; native `pyqlib` can be installed separately if needed later.
- The automated daily pipeline is documented in `docs/automation_trading_system.md`.

## Disclaimer

This project is for research and education only. It is not investment advice.
