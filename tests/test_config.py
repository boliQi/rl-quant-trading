from pathlib import Path

from rl_quant_trading.common.config import load_config


def test_load_rule_based_config() -> None:
    config = load_config(Path("configs/rule_based/us_sma_crossover.yaml"))
    assert config.app.mode == "rule_based"
    assert config.app.market == "us"
    assert config.strategy is not None
    assert config.strategy.name == "sma_crossover"
    assert config.strategy.fast_window == 10
    assert config.strategy.backtest_engine == "native"
    assert config.features.feature_set == "legacy_basic"


def test_load_legacy_rl_config() -> None:
    config = load_config(Path("configs/rl/cn_ppo.yaml"))
    assert config.app.mode == "rl"
    assert config.app.market == "cn"
    assert config.train is not None
    assert config.train.algo == "PPO"
    assert config.is_legacy_rl
    assert config.rl.task_type == "legacy_single_asset"


def test_load_portfolio_config() -> None:
    config = load_config(Path("configs/portfolio/cn_csi300_ppo.yaml"))
    assert config.app.mode == "portfolio"
    assert config.app.market == "cn"
    assert config.data.provider == "akshare"
    assert config.data.universe == "csi300"
    assert config.data.interval == "1d"
    assert config.features.feature_set == "alpha158"
    assert config.rl.task_type == "portfolio_allocation"
    assert config.rl.candidate_count == 20
    assert config.rl.allocation_mode == "softmax"
    assert config.rl.residual_scale == 1.0
    assert config.rl.cash_logit_bias == 0.0
    assert config.rl.validation_eval_freq == 0
    assert config.reward.return_weight == 1.0
    assert config.reward.turnover_penalty == 0.001
    assert config.reward.drawdown_penalty == 0.05
    assert config.market.t_plus_one
    assert config.market.limit_up_bps == 1000
    assert config.market.limit_down_bps == 1000


def test_load_daily_automation_config() -> None:
    config = load_config(Path("configs/automation/cn_daily_rebalance.yaml"))
    assert config.app.mode == "portfolio"
    assert config.data.end_date == "today"
    assert config.data.interval == "1d"
    assert config.data.lookback_days == 1095
    assert config.automation.run_training
    assert config.decision.max_positions == 20
    assert config.market.min_liquidity_amount == 20000000


def test_load_intraday_automation_config() -> None:
    config = load_config(Path("configs/automation/cn_intraday_rebalance.yaml"))
    assert config.app.mode == "portfolio"
    assert config.data.interval == "30m"
    assert config.workflow.rebalance_frequency == "30m"
    assert config.data.dataset_path.endswith("csi300_30m.csv")
    assert config.market.min_liquidity_amount == 5000000
