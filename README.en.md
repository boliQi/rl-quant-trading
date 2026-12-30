# RL Quant Trading · Experiment guide

[中文首页](README.md) · [Automation](docs/automation_trading_system.md) · [Roadmap](docs/roadmap.md)

The local Chinese-language research desktop covers mainland China, Hong Kong and US equities. It separates 5-session observations from 63-session plans and links filings, industry data and economic calendars. The separate portfolio experiments compare rule-based strategies, equity selection and PPO allocation on historical data. All trading is simulated.

## Local desktop

The [local report shelf](docs/studio.md#研究报告) under 历史验证 → 研究报告 groups registered studies by date, topic, market and horizon. Review findings and limitations together, verify local files, and open the HTML report on Windows. The repository ships without personal reports.

After a daily refresh, use 数据中心 → 历史库管理 → 个股长历史 → 仅用本机 to extend existing archives from matching local quotes. The panel shows how many stocks and benchmarks advanced. Choose 联网补查 for the first download, missing histories and index membership updates.

Use Python 3.11 and Node.js 24 from the repository root.

```sh
python -m pip install -e ".[dev,studio]"
npm --prefix studio-ui ci
npm --prefix studio-ui run build
python -m rl_quant_trading.studio
```

On Windows, use `studio.cmd` after building. Run `./scripts/install_studio_shortcut.ps1` to install a desktop shortcut. With the x64 .NET 10 SDK it also builds a WebView2 window, isolated from your personal browser profile. Without this optional host the loopback service opens a dedicated Edge window or the default browser. Use `python -m rl_quant_trading.studio --serve` to open the printed local address manually. The public repository contains no market database. Populate each market from the desktop or use `--refresh all`. Data access depends on provider availability. A full history expansion can take hours and resumes from local checkpoints. See the [guide](docs/studio.md) and [validation notes](docs/studio_validation.md).

The market terminal links stock lists, multi-chart comparisons, historical filings and issuer financials. Optional daily checks run while the app is open. An optional offline model selects evidence for review without controlling position sizes. The phone brief supports a one-time transfer on a trusted private network or an offline PDF. It excludes personal positions and budgets.

The [archive guide](docs/studio_history.md) covers reproducible multi-decade studies, the two-horizon portfolio, turnover and exit constraints. Index history can start much earlier than the stock selection tests. The two sets of results are separate.

![Local market terminal with the same synthetic index series for each region](docs/images/studio-market.png)

![Zhiheng desktop comparison using synthetic data](docs/images/studio-comparison.png)

The screenshot uses synthetic companies, prices and index levels. The desktop compares up to four stocks on the same exchange calendar. It also tracks changes to the first published plan and lists upcoming events, disclosure checks and local opening times.

Use **开盘核对** to check the original plan and its last pre-open publication. You can request an opening snapshot from Tencent and, at least 15 minutes after the first open, request a second reading from Yahoo Finance. Only published tickers and public quote parameters are sent. Discrepancies suspend the range check. The [experiment guide](docs/studio_experiments.md) covers rank groups, delayed entry, fund distributions and the distinction between simulated fills and observed opening prices.

**全池分组** compares the same rated securities in ten groups by composite and price rank. It retains pre-open positions even when a quote is missing. Inspect the overnight gap, first session and full holding period separately, with an optional industry adjustment. Only completed intervals with verified local data are shown.

**排名稳定性** reruns both horizons on the same data and compares five fixed seeds for the tree model. Switch between the experimental blend and the selected composite. A stock's appearance count measures sensitivity to feature sampling. The published plan stays unchanged. **当期日线待补** separates pending close checks, missing quote fields, conflicting price ranges and outstanding daily bars. Each group links to the stock screener and CSV export.

**计划复盘 → 逐日复盘** follows the first published list at each market close. Compare all picks, positions that opened inside the original price bands, and the original paper budget. Scrub the timeline or export the daily observations. The view separates overnight gaps from subsequent returns and flags prices affected by entry-day corporate action clues or changes in the adjustment factor. Marks before expiry are interim estimates.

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
python -m pip install -e ".[dev,studio]"
python -m pip install akshare lightgbm scikit-learn backtesting requests
```

## Offline check

From the project root, run the synthetic portfolio example and the test suite.

```bash
python examples/offline_portfolio.py
python -m pytest -q
```

## Research workflows

### 1. Prepare the historical CSI 300 dataset

```powershell
python scripts/prepare_csi300_history.py
```

The downloader caches historical membership intervals, unadjusted quotes, corporate actions, and the CSI price and total return indices in `data/csi300_history/`. See the [sources and limitations](docs/backtest_integrity.md). The separate `download_data.py` and `expand_market_data.py` sample workflows use static universes.

### 2. Run and verify the portfolio experiment

```powershell
python scripts/train_portfolio_agent.py
python scripts/audit_portfolio_run.py
```

The default run trains on 2018–2023, validates on 2024 and evaluates from January 2025 through August 19, 2026. It scores candidates at the close and matches orders at the next open. The first training year uses a heuristic. Subsequent training years use models fitted on earlier years, then the final ranker stays frozen throughout validation and testing. Check the actual backend in `workflow_metadata.json`.

Every 20 trading days PPO adjusts the weights of 40 candidates. Compare its performance to the zero-residual control under the same cash, fees, trading limits and missing-quote rules. The audit replays saved scores and the locally trained model and checks dates, daily returns, turnover, equity and aggregate metrics. Only load trusted models. For a shorter baseline run use `python scripts/train_portfolio_agent.py --as-of 2025-06-30 --baselines-only`.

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

- Portfolio benchmark: CSI 300 Total Return Index (H00300) with a separate price reference. Sample configs can opt into a universe mean. Missing named benchmarks stop the run.
- Portfolio baseline 1: equal weights for the configured candidate count (20 by default, 40 in the expanded run)
- Portfolio baseline 2: signal-ranked portfolio
- Portfolio baseline 3: zero PPO action with the configured cash prior
- Rule-based baseline: simple moving average crossover
- Legacy RL baseline: single-asset PPO starter

## Notes

- The portfolio pipeline supports daily and intraday A-share research. Live trading would require broker integration and stronger risk controls.
- `vn.py` integration is currently mock/interface-only.
- `backtesting.py`, `akshare`, `lightgbm`, and `scikit-learn` are configured through the research environment.
- The portfolio workflow exports a Qlib-style local bundle under `data/qlib/`; native `pyqlib` can be installed separately if needed later.
- The [automation guide](docs/automation_trading_system.md) covers local positions and order generation. Keep real positions in `data/positions/current_positions.json` and leave the tracked example empty.

## Disclaimer

This project is for research and education only. It is not investment advice.
