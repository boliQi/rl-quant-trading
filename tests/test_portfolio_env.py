import numpy as np
import pandas as pd

from rl_quant_trading.common.config import MarketConfig, RewardConfig
from rl_quant_trading.common.data import build_features, get_feature_columns
from rl_quant_trading.portfolio.env import PortfolioAllocationEnv, build_candidate_panel, project_action_to_weights


def _make_portfolio_frame() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=30, freq="D")
    rows = []
    symbols = ["AAA", "BBB", "CCC"]
    for symbol_index, symbol in enumerate(symbols):
        base_price = 10 + symbol_index * 5
        for offset, date in enumerate(dates):
            close = base_price + offset * (1 + symbol_index * 0.1)
            rows.append(
                {
                    "Date": date,
                    "Symbol": symbol,
                    "Open": close * 0.99,
                    "High": close * 1.01,
                    "Low": close * 0.98,
                    "Close": close,
                    "Volume": 100000 + symbol_index * 1000 + offset * 10,
                }
            )
    frame = pd.DataFrame(rows)
    features = build_features(frame, "alpha158")
    features["model_score"] = features["signal_score"]
    return features


def test_project_action_to_weights_is_valid_simplex() -> None:
    weights = project_action_to_weights(np.array([0.2, -0.1, 0.0], dtype=np.float32))
    assert np.isclose(weights.sum(), 1.0)
    assert np.all(weights >= 0.0)


def test_equal_weight_residual_projection_anchors_candidate_weights() -> None:
    weights = project_action_to_weights(
        np.zeros(4, dtype=np.float32),
        allocation_mode="equal_weight_residual",
        residual_scale=0.1,
        include_cash=True,
        cash_logit_bias=-4.0,
    )

    assert np.isclose(weights.sum(), 1.0)
    assert np.allclose(weights[:3], weights[0])
    assert weights[-1] < 0.01


def test_portfolio_env_respects_lot_size() -> None:
    frame = _make_portfolio_frame()
    panel = build_candidate_panel(
        frame,
        feature_columns=get_feature_columns("alpha158"),
        candidate_count=2,
    )
    env = PortfolioAllocationEnv(
        panel,
        initial_cash=100000,
        market_config=MarketConfig(lot_size=100, allow_short=False, buy_cost_bps=8, sell_cost_bps=8, sell_tax_bps=10),
        include_cash=True,
    )

    observation, info = env.reset()
    assert observation.size == env.observation_space.shape[0]
    assert info["portfolio_value"] == 100000

    _, reward, terminated, _, step_info = env.step(np.zeros(env.action_size, dtype=np.float32))
    assert np.isfinite(reward)
    assert not terminated
    for shares in env._state.holdings.values():
        assert shares % 100 == 0
    assert step_info["turnover"] >= 0.0


def test_portfolio_env_applies_configurable_reward_penalties() -> None:
    frame = _make_portfolio_frame()
    panel = build_candidate_panel(
        frame,
        feature_columns=get_feature_columns("alpha158"),
        candidate_count=2,
    )
    env = PortfolioAllocationEnv(
        panel,
        initial_cash=100000,
        market_config=MarketConfig(lot_size=100),
        include_cash=True,
        reward_config=RewardConfig(cash_penalty=0.01, clip_min=-0.1, clip_max=0.1),
    )

    env.reset()
    _, reward, _, _, info = env.step(np.array([-10.0, -10.0, 10.0], dtype=np.float32))

    assert np.isclose(reward, info["reward"])
    assert info["raw_return"] >= reward
    assert info["reward_cash_penalty"] > 0.0
    assert "drawdown" in info


def test_portfolio_env_holds_positions_between_rebalances() -> None:
    frame = _make_portfolio_frame()
    panel = build_candidate_panel(
        frame,
        feature_columns=get_feature_columns("alpha158"),
        candidate_count=2,
    )
    env = PortfolioAllocationEnv(
        panel,
        initial_cash=100000,
        market_config=MarketConfig(lot_size=100),
        include_cash=True,
        rebalance_interval=2,
    )

    env.reset()
    env.step(np.array([10.0, -10.0, -10.0], dtype=np.float32))
    holdings_after_rebalance = dict(env._state.holdings)
    _, _, _, _, info = env.step(np.array([-10.0, -10.0, 10.0], dtype=np.float32))

    assert info["turnover"] == 0.0
    assert env._state.holdings == holdings_after_rebalance


def test_candidate_panel_marks_limit_and_liquidity_constraints() -> None:
    frame = pd.DataFrame(
        [
            {"Date": "2024-01-01", "Symbol": "AAA", "Close": 10.0, "Volume": 3_000_000, "return_1d": 0.0, "model_score": 2.0},
            {"Date": "2024-01-02", "Symbol": "AAA", "Close": 11.0, "Volume": 3_000_000, "return_1d": 0.1, "model_score": 2.0},
            {"Date": "2024-01-03", "Symbol": "AAA", "Close": 12.0, "Volume": 3_000_000, "return_1d": 0.09, "model_score": 2.0},
            {"Date": "2024-01-01", "Symbol": "BBB", "Close": 10.0, "Volume": 3_000_000, "return_1d": 0.0, "model_score": 1.0},
            {"Date": "2024-01-02", "Symbol": "BBB", "Close": 9.0, "Volume": 3_000_000, "return_1d": -0.1, "model_score": 1.0},
            {"Date": "2024-01-03", "Symbol": "BBB", "Close": 9.5, "Volume": 3_000_000, "return_1d": 0.05, "model_score": 1.0},
            {"Date": "2024-01-01", "Symbol": "CCC", "Close": 10.0, "Volume": 1, "return_1d": 0.0, "model_score": 3.0},
            {"Date": "2024-01-02", "Symbol": "CCC", "Close": 10.1, "Volume": 1, "return_1d": 0.01, "model_score": 3.0},
            {"Date": "2024-01-03", "Symbol": "CCC", "Close": 10.2, "Volume": 1, "return_1d": 0.01, "model_score": 3.0},
        ]
    )
    panel = build_candidate_panel(
        frame,
        feature_columns=["return_1d"],
        candidate_count=2,
        market_config=MarketConfig(
            t_plus_one=True,
            limit_up_bps=1000,
            limit_down_bps=1000,
            min_liquidity_amount=1_000_000,
        ),
    )

    # Signal on Jan 1, execution at the Jan 2 limit.
    constrained_day = 0
    aaa_slot = panel.symbols[constrained_day].index("AAA")
    assert "CCC" not in panel.symbols[constrained_day]
    assert not panel.buyable[constrained_day, aaa_slot]
    assert not panel.sellable_maps[constrained_day]["BBB"]


def test_portfolio_env_blocks_a_share_trade_constraints() -> None:
    frame = pd.DataFrame(
        [
            {"Date": "2024-01-01", "Symbol": "AAA", "Close": 10.0, "Volume": 3_000_000, "return_1d": 0.0, "model_score": 2.0},
            {"Date": "2024-01-02", "Symbol": "AAA", "Close": 11.0, "Volume": 3_000_000, "return_1d": 0.1, "model_score": 2.0},
            {"Date": "2024-01-03", "Symbol": "AAA", "Close": 12.0, "Volume": 3_000_000, "return_1d": 0.09, "model_score": 2.0},
            {"Date": "2024-01-01", "Symbol": "BBB", "Close": 10.0, "Volume": 3_000_000, "return_1d": 0.0, "model_score": 1.0},
            {"Date": "2024-01-02", "Symbol": "BBB", "Close": 9.0, "Volume": 3_000_000, "return_1d": -0.1, "model_score": 1.0},
            {"Date": "2024-01-03", "Symbol": "BBB", "Close": 9.5, "Volume": 3_000_000, "return_1d": 0.05, "model_score": 1.0},
        ]
    )
    market = MarketConfig(
        lot_size=100,
        t_plus_one=True,
        limit_up_bps=1000,
        limit_down_bps=1000,
        min_liquidity_amount=1_000_000,
    )
    panel = build_candidate_panel(frame, feature_columns=["return_1d"], candidate_count=2, market_config=market)
    env = PortfolioAllocationEnv(panel, initial_cash=10_000, market_config=market, include_cash=True)
    env.reset()
    assert panel.execution_dates[0] == pd.Timestamp("2024-01-02")
    env._state.holdings = {"BBB": 1000}

    action = np.array([10.0, -10.0, -10.0], dtype=np.float32)
    _, _, _, _, info = env.step(action)

    assert env._state.holdings["BBB"] == 1000
    assert "AAA" not in env._state.holdings
    assert info["blocked_buys_market"] == 1
    assert info["blocked_sells_limit_down"] == 1


def test_portfolio_env_blocks_t_plus_one_same_day_sale() -> None:
    frame = pd.DataFrame(
        [
            {"Date": "2024-01-01", "Symbol": "AAA", "Close": 10.0, "Volume": 3_000_000, "return_1d": 0.0, "model_score": 1.0},
            {"Date": "2024-01-02", "Symbol": "AAA", "Close": 10.1, "Volume": 3_000_000, "return_1d": 0.01, "model_score": 1.0},
        ]
    )
    market = MarketConfig(lot_size=100, t_plus_one=True)
    panel = build_candidate_panel(frame, feature_columns=["return_1d"], candidate_count=1, market_config=market)
    env = PortfolioAllocationEnv(panel, initial_cash=10_000, market_config=market, include_cash=True)
    env.reset()
    env._state.holdings = {"AAA": 100}
    env._state.purchase_steps = {"AAA": 0}

    action = np.array([-10.0, 10.0], dtype=np.float32)
    _, _, _, _, info = env.step(action)

    assert env._state.holdings["AAA"] == 100
    assert info["blocked_sells_t_plus_one"] == 1


def test_portfolio_env_blocks_t_plus_one_intraday_same_session_sale() -> None:
    frame = pd.DataFrame(
        [
            {"Date": "2024-01-02 10:00:00", "Symbol": "AAA", "Close": 10.0, "Volume": 3_000_000, "return_1d": 0.0, "model_score": 1.0},
            {"Date": "2024-01-02 10:30:00", "Symbol": "AAA", "Close": 10.1, "Volume": 3_000_000, "return_1d": 0.01, "model_score": 1.0},
            {"Date": "2024-01-02 11:00:00", "Symbol": "AAA", "Close": 10.2, "Volume": 3_000_000, "return_1d": 0.01, "model_score": 1.0},
        ]
    )
    market = MarketConfig(lot_size=100, t_plus_one=True)
    panel = build_candidate_panel(frame, feature_columns=["return_1d"], candidate_count=1, market_config=market)
    env = PortfolioAllocationEnv(panel, initial_cash=10_000, market_config=market, include_cash=True)
    env.reset()

    env.step(np.array([10.0, -10.0], dtype=np.float32))
    assert env._state.holdings["AAA"] > 0

    _, _, _, _, info = env.step(np.array([-10.0, 10.0], dtype=np.float32))

    assert env._state.holdings["AAA"] > 0
    assert info["blocked_sells_t_plus_one"] == 1
