from pathlib import Path

from rl_quant_trading.config import load_config


def test_load_config() -> None:
    config = load_config(Path("configs/default.yaml"))
    assert config.data.ticker == "AAPL"
    assert config.env.window_size == 20
    assert config.train.algo == "PPO"

