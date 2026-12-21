# Simulated portfolio rebalancing

The pipeline produces local files and uses a mock adapter. An external scheduler can invoke the profiles below.

```text
scheduled trigger
  -> refresh historical daily or intraday data through today
  -> rebuild features and local research bundle
  -> score candidates and optionally run PPO research
  -> apply equal or softmax weights to eligible candidates
  -> generate mock trade instructions
  -> review before any real execution
```

## Current Implementation

The first operational entrypoint is:

```powershell
conda activate quant
python scripts/run_daily_pipeline.py --config configs/automation/cn_intraday_rebalance.yaml
```

For fast smoke tests with an existing dataset:

```powershell
python scripts/run_daily_pipeline.py --config <config> --skip-download --skip-training
```

The default automation config uses 30-minute A-share bars:

```yaml
data:
  interval: 30m
```

For another bar size, update both the dataset interval and the rebalance frequency. Use an integer frequency of `1` to rebalance every bar.

**Historical runs.** Use `--as-of-date 2025-06-30` for the end of a session or `--as-of-date 2025-06-30T10:30:00+08:00` for an intraday cutoff. The pipeline filters completed bars before scoring, training and generating mock orders. The decision summary records the actual quote timestamp and the stale-date flag. Without a cutoff the pipeline uses the exchange clock. With insufficient dates for a full training run, use `--skip-training` for a score-only replay.

Use `--skip-download` for a prepared historical CSV. Supply a matching historical positions snapshot or an empty account. A cutoff cannot reconstruct earlier holdings or remove survivorship bias from a static universe. The example automation configurations still use static universes. See the [historical portfolio guide](backtest_integrity.md) for the main research workflow.

For scheduled runs, use one of the profile shortcuts:

```powershell
python scripts/run_daily_pipeline.py --profile pre_market
python scripts/run_daily_pipeline.py --profile midday
python scripts/run_daily_pipeline.py --profile after_close
```

## Outputs

Each run writes artifacts under:

```text
artifacts/automation/<market>/<experiment_name>/
```

Important files:

- `scores.csv`: latest model scores for the universe.
- `target_allocation.json`: target portfolio weights.
- `orders.csv`: mock buy/sell instructions generated from current holdings and target weights.
- `blocked_orders.csv`: orders blocked by market rules such as T+1, limit up/down, or liquidity.
- `decision_summary.json` records the scoring backend, weighting method, whether PPO weights were used, the origin of the positions and the latest visible bar.
- `run_summary.json`: paths and metadata for the full run.

If full training is enabled, portfolio research artifacts are also written under:

```text
artifacts/portfolio/<market>/<experiment_name>/
```

## Current Position Snapshot

The automation pipeline can read a current-position JSON file. Missing files default to the configured initial cash and no holdings. Keep private quantities in the ignored local file and leave the example unchanged.

```json
{
  "cash": 1000000,
  "holdings": {
    "000001.SZ": 1000,
    "600519.SH": 100
  },
  "bought_today": [],
  "prices": {}
}
```

The configured default path is:

```text
data/positions/current_positions.json
```

An example file is provided at:

```text
data/positions/current_positions.example.json
```

## Scheduling Recommendation

For research and paper trading, start with 3 daily runs on trading days. These are schedule
profiles, not separate strategies or branches:

- `pre_market`: refresh the dataset and generate a light rebalance plan without retraining the RL policy.
- `midday`: reuse the existing dataset and recompute scores without running PPO training.
- `after_close`: refresh data and run the heavier training/evaluation workflow after the market closes.

The split is mainly operational. Data refresh, model training, and order generation have different
costs and failure modes, so separating them avoids doing expensive training during trading hours
while still allowing repeated risk checks.

With `30m` or `1h` bars, the same profiles can be scheduled several times per trading day. The
model still sees the same portfolio-allocation task, but each step now represents a bar instead
of a full day.

## A-share Trading Constraints

The current A-share pipeline models the following constraints:

- `T+1`: symbols listed in `bought_today` are blocked from sell orders.
- `limit_up_bps`: stocks near the daily upper price limit are excluded from new buy targets.
- `limit_down_bps`: sell orders are blocked when the stock is near the daily lower price limit.
- `min_liquidity_amount`: low-turnover stocks are filtered out of the candidate pool.
- `lot_size`: generated orders are rounded to exchange lot requirements.

For intraday bars, limit up/down checks use the previous session close as the reference price,
not the previous 30-minute or 1-hour bar.

Suspension handling is intentionally not included yet.

For live trading later, keep a manual approval step between `orders.csv` and any real broker adapter. The current `execution` module intentionally uses a mock adapter.

## RL and MARL Roadmap

The research pipeline evaluates single-agent PPO allocation. The mock order path uses score-based weights. Possible multi-agent experiments include the following roles.

- sector agents produce sector-level candidates
- strategy agents produce momentum, reversal, quality, and risk-aware views
- a coordinator agent allocates final capital and cash

Before MARL, the environment should first model A-share details more faithfully:

- T+1 sell restrictions
- limit up/down constraints
- lot size and liquidity filters
- transaction costs and turnover penalties
