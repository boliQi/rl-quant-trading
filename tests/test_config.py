from pathlib import Path

from rl_quant_trading.common.config import load_config


def test_load_rule_based_config() -> None:
    config = load_config(Path("configs/rule_based/us_sma_crossover.yaml"))
    assert config.app.mode == "rule_based"
    assert config.app.market == "us"
    assert config.strategy is not None
    assert config.strategy.name == "sma_crossover"
    assert config.strategy.fast_window == 10


def test_load_rl_cn_config() -> None:
    config = load_config(Path("configs/rl/cn_ppo.yaml"))
    assert config.app.mode == "rl"
    assert config.app.market == "cn"
    assert config.train is not None
    assert config.train.algo == "PPO"
