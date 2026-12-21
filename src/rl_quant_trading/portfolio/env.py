from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from rl_quant_trading.common.config import MarketConfig, RewardConfig
from rl_quant_trading.common.data import add_market_microstructure_columns, validate_columns
from rl_quant_trading.common.gym_compat import gym, spaces


@dataclass(slots=True)
class PortfolioPanel:
    dates: list[pd.Timestamp]
    execution_dates: list[pd.Timestamp]
    fill_maps: list[dict[str, float]]
    corporate_actions: list[dict[str, tuple[float, float]]]
    scores: np.ndarray
    symbols: list[list[str]]
    prices: np.ndarray
    next_prices: np.ndarray
    features: np.ndarray
    buyable: np.ndarray
    price_maps: list[dict[str, float]]
    next_price_maps: list[dict[str, float]]
    sellable_maps: list[dict[str, bool]]
    feature_columns: list[str]
    candidate_count: int


@dataclass(slots=True)
class PortfolioState:
    cash: float
    holdings: dict[str, int]
    purchase_steps: dict[str, int]
    purchase_dates: dict[str, pd.Timestamp]


def project_action_to_weights(
    action: np.ndarray,
    *,
    allocation_mode: str = "softmax",
    residual_scale: float = 1.0,
    include_cash: bool = False,
    cash_logit_bias: float = 0.0,
) -> np.ndarray:
    logits = np.asarray(action, dtype=np.float64)
    if logits.ndim != 1:
        raise ValueError("Action must be a 1D array of logits.")
    if allocation_mode == "equal_weight_residual":
        logits = max(float(residual_scale), 0.0) * logits
        if include_cash and logits.size:
            logits = logits.copy()
            logits[-1] += float(cash_logit_bias)
    elif allocation_mode != "softmax":
        raise ValueError(f"Unsupported allocation_mode: {allocation_mode}")
    shifted = logits - np.max(logits)
    exp_logits = np.exp(shifted)
    weights = exp_logits / np.sum(exp_logits)
    return weights.astype(np.float32)


def build_candidate_panel(
    frame: pd.DataFrame,
    *,
    feature_columns: list[str],
    candidate_count: int,
    score_column: str = "model_score",
    market_config: MarketConfig | None = None,
) -> PortfolioPanel:
    validate_columns(frame, ["Date", "Symbol", "Close", score_column])
    required = [column for column in feature_columns if column not in frame.columns]
    if required:
        raise ValueError(f"Candidate panel is missing feature columns: {required}")

    market = market_config or MarketConfig()
    data = add_market_microstructure_columns(frame).sort_values(["Date", "Symbol"])
    if candidate_count < 1 or data.duplicated(["Date", "Symbol"]).any():
        raise ValueError("Expected positive candidate count and unique Date/Symbol rows")
    if (data.Close <= 0).any() or not np.isfinite(data.Close).all():
        raise ValueError("Close prices must be positive and finite")
    if "liquidity_score" not in data:
        data["liquidity_score"] = np.log1p(data.Amount.clip(lower=0))
    if "is_member" not in data:
        data["is_member"] = True
    if "Dividend" not in data:
        data["Dividend"] = 0.0
    if "ShareFactor" not in data:
        data["ShareFactor"] = 1.0
    if not np.isfinite(data[["Dividend", "ShareFactor"]]).all().all() or (data.ShareFactor <= 0).any():
        raise ValueError("Invalid corporate action")
    # Keep the complete market calendar. Never use the availability of a
    # future quote to choose today's candidates.
    dates = list(pd.DatetimeIndex(data.Date.unique()))
    if len(dates) < 2:
        raise ValueError("Candidate panel requires at least two trading bars")
    liquid = data.Amount.ge(market.min_liquidity_amount)
    if "Volume" in frame:
        liquid &= data.Volume.gt(0)
    ranked = data[liquid & data.is_member & data[score_column].notna()].sort_values(
        ["Date", score_column, "liquidity_score", "Symbol"], ascending=[True, False, False, True]
    ).groupby("Date", sort=False).head(candidate_count)
    slots = ranked.groupby("Date").cumcount().to_numpy()
    positions = pd.DatetimeIndex(dates).get_indexer(ranked.Date)
    shape = (len(dates), candidate_count)
    names = np.full(shape, "", dtype=object)
    scores = np.full(shape, -np.inf)
    features = np.zeros((*shape, len(feature_columns)), dtype=np.float32)
    names[positions, slots] = ranked.Symbol
    scores[positions, slots] = ranked[score_column].to_numpy(dtype=float)
    features[positions, slots] = ranked[feature_columns].to_numpy(dtype=np.float32)

    # Quotes at the next open are only consumed by the matching engine.
    # Close-only input uses the next close, never the signal close.
    fill = data.Open if "Open" in data else data.Close
    trading = fill.gt(0) & np.isfinite(fill)
    if "Volume" in frame:
        trading &= data.Volume.gt(0)
    reference = (data.prev_close - data.Dividend) / data.ShareFactor
    tolerance = max(market.limit_tolerance_bps, 0) / 10_000
    up = data.get("LimitUpBps", market.limit_up_bps)
    down = data.get("LimitDownBps", market.limit_down_bps)
    limited_up = (up > 0) & (fill >= reference * (1 + up / 10_000) * (1 - tolerance))
    limited_down = (down > 0) & (fill <= reference * (1 - down / 10_000) * (1 + tolerance))
    data["fill"] = fill.where(trading)
    data["can_buy"] = trading & data.is_member & ~limited_up
    data["can_sell"] = trading & ~limited_down
    data["event"] = data.Dividend.ne(0) | data.ShareFactor.ne(1)

    marks, fills, sells, actions = [], [], [], []
    buyable = np.zeros((len(dates) - 1, candidate_count), dtype=bool)
    last = {}
    for i, (_, day) in enumerate(data.groupby("Date", sort=True)):
        # Carry suspended positions at their last mark but never trade on it.
        last.update(zip(day.Symbol, day.Close))
        marks.append(last.copy())
        if i == 0:
            continue
        quotes = day[day["fill"].notna()]
        fills.append(dict(zip(quotes.Symbol, quotes["fill"])))
        sells.append(dict(zip(day.Symbol, day.can_sell)))
        buyers = set(day.loc[day.can_buy, "Symbol"])
        buyable[i - 1] = [s in buyers for s in names[i - 1]]
        actions.append({row.Symbol: (row.Dividend, row.ShareFactor)
                        for row in day.loc[day.event].itertuples()})

    symbols = names[:-1].tolist()

    def slot_prices(maps):
        return np.array([[m.get(s, 0.0) for s in row] for m, row in zip(maps, symbols)],
                        dtype=np.float32)

    return PortfolioPanel(
        dates=dates[:-1], execution_dates=dates[1:], symbols=symbols,
        prices=slot_prices(marks[:-1]), next_prices=slot_prices(marks[1:]),
        features=features[:-1], scores=scores[:-1], buyable=buyable,
        price_maps=marks[:-1], next_price_maps=marks[1:], fill_maps=fills,
        corporate_actions=actions, sellable_maps=sells,
        feature_columns=feature_columns, candidate_count=candidate_count,
    )


class PortfolioAllocationEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(
        self,
        panel: PortfolioPanel,
        *,
        initial_cash: float,
        market_config: MarketConfig,
        include_cash: bool,
        reward_config: RewardConfig | None = None,
        rebalance_interval: int = 1,
        allocation_mode: str = "softmax",
        residual_scale: float = 1.0,
        cash_logit_bias: float = 0.0,
    ) -> None:
        super().__init__()
        self.panel = panel
        self.initial_cash = float(initial_cash)
        self.market_config = market_config
        self.include_cash = include_cash
        self.reward_config = reward_config or RewardConfig()
        self.rebalance_interval = max(int(rebalance_interval), 1)
        self.allocation_mode = allocation_mode
        self.residual_scale = max(float(residual_scale), 0.0)
        self.cash_logit_bias = float(cash_logit_bias)
        self.action_size = panel.candidate_count + (1 if include_cash else 0)
        self.action_space = spaces.Box(
            low=-10.0,
            high=10.0,
            shape=(self.action_size,),
            dtype=np.float32,
        )
        observation_rows = panel.candidate_count + (1 if include_cash else 0)
        observation_cols = len(panel.feature_columns) + 2
        self.observation_space = spaces.Box(
            low=-np.inf,
            high=np.inf,
            shape=(observation_rows * observation_cols,),
            dtype=np.float32,
        )
        self._state = PortfolioState(cash=self.initial_cash, holdings={}, purchase_steps={}, purchase_dates={})
        self._current_step = 0
        self._peak_portfolio_value = self.initial_cash
        self._recent_returns: list[float] = []
        self._last_weights = np.zeros(self.action_size, dtype=np.float32)
        self._last_trade_constraints = {
            "blocked_buys_market": 0,
            "blocked_sells_limit_down": 0,
            "blocked_sells_t_plus_one": 0,
        }

    def reset(self, *, seed: int | None = None, options: dict | None = None) -> tuple[np.ndarray, dict]:
        super().reset(seed=seed)
        self._state = PortfolioState(cash=self.initial_cash, holdings={}, purchase_steps={}, purchase_dates={})
        self._current_step = 0
        self._peak_portfolio_value = self.initial_cash
        self._recent_returns = []
        self._last_weights = np.zeros(self.action_size, dtype=np.float32)
        self._last_trade_constraints = {
            "blocked_buys_market": 0,
            "blocked_sells_limit_down": 0,
            "blocked_sells_t_plus_one": 0,
        }
        if self.include_cash:
            self._last_weights[-1] = 1.0
        return self._get_observation(), self._get_info()

    def step(self, action: np.ndarray) -> tuple[np.ndarray, float, bool, bool, dict]:
        if self._current_step >= len(self.panel.dates):
            raise RuntimeError("Environment step called after termination.")

        projected_weights = project_action_to_weights(
            action,
            allocation_mode=self.allocation_mode,
            residual_scale=self.residual_scale,
            include_cash=self.include_cash,
            cash_logit_bias=self.cash_logit_bias,
        )
        return self.step_weights(projected_weights)

    def step_weights(self, projected_weights: np.ndarray):
        """Apply a fixed allocation or a learned action through the same execution path."""
        if self._current_step >= len(self.panel.dates):
            raise RuntimeError("Environment step called after termination.")
        current_prices = self.panel.price_maps[self._current_step]
        next_prices = self.panel.next_price_maps[self._current_step]
        portfolio_value_before = self._portfolio_value(current_prices)
        execution_prices = self.panel.fill_maps[self._current_step]
        valuation = current_prices | execution_prices
        for symbol, (dividend, factor) in self.panel.corporate_actions[self._current_step].items():
            shares = self._state.holdings.get(symbol, 0)
            if shares:
                self._state.cash += shares * dividend
                self._state.holdings[symbol] = int(round(shares * factor))
        should_rebalance = self._current_step % self.rebalance_interval == 0
        if should_rebalance:
            turnover = self._rebalance(projected_weights, execution_prices, self._portfolio_value(valuation))
            self._last_weights = projected_weights
        else:
            turnover = 0.0
            self._last_trade_constraints = {
                "blocked_buys_market": 0,
                "blocked_sells_limit_down": 0,
                "blocked_sells_t_plus_one": 0,
            }
        portfolio_value_after = self._portfolio_value(next_prices)
        raw_return = portfolio_value_after / max(portfolio_value_before, 1e-9) - 1.0
        cash_weight = self._state.cash / max(portfolio_value_after, 1e-9)
        reward, reward_info = self._compute_reward(raw_return, turnover, portfolio_value_after, cash_weight)

        self._current_step += 1
        terminated = self._current_step >= len(self.panel.dates)
        observation = self._get_observation() if not terminated else self._terminal_observation()
        info = self._get_info()
        info["portfolio_value"] = portfolio_value_after
        info["unpriced_holdings"] = sum(s not in execution_prices for s in self._state.holdings)
        info["turnover"] = float(turnover)
        info.update(reward_info)
        info["reward"] = float(reward)
        return observation, float(reward), terminated, False, info

    def _portfolio_value(self, price_map: dict[str, float]) -> float:
        holdings_value = 0.0
        for symbol, shares in self._state.holdings.items():
            holdings_value += shares * float(price_map[symbol])
        return float(self._state.cash + holdings_value)

    def _rebalance(self, weights: np.ndarray, current_prices: dict[str, float], portfolio_value: float) -> float:
        candidate_symbols = self.panel.symbols[self._current_step]
        current_session = self.panel.execution_dates[self._current_step].normalize()
        candidate_buyable = {
            symbol: bool(self.panel.buyable[self._current_step, slot])
            for slot, symbol in enumerate(candidate_symbols)
            if symbol
        }
        sellable_symbols = self.panel.sellable_maps[self._current_step]
        target_weights = {
            symbol: float(weight)
            for symbol, weight in zip(candidate_symbols, weights[: self.panel.candidate_count])
            if symbol
        }
        cash_weight = float(weights[-1]) if self.include_cash else 0.0
        desired_cash = portfolio_value * cash_weight

        target_shares: dict[str, int] = {}
        lot_size = max(int(self.market_config.lot_size), 1)
        # Buy in rank order, with a stable tie break assigned by the panel.
        # A blocked sale must never make allocation depend on Python hash order.
        for symbol in target_weights:
            if symbol not in current_prices:
                continue
            target_value = portfolio_value * target_weights.get(symbol, 0.0)
            raw_shares = int(target_value / max(current_prices[symbol], 1e-9))
            target_shares[symbol] = (raw_shares // lot_size) * lot_size

        traded_value = 0.0
        blocked_buys_market = 0
        blocked_sells_limit_down = 0
        blocked_sells_t_plus_one = 0
        for symbol, current_shares in list(self._state.holdings.items()):
            target = target_shares.get(symbol, 0)
            if current_shares > target:
                shares_to_sell = current_shares - target
                price = current_prices.get(symbol)
                if price is None:
                    continue
                if not sellable_symbols.get(symbol, False):
                    blocked_sells_limit_down += 1
                    continue
                bought_this_step = self._state.purchase_steps.get(symbol) == self._current_step
                bought_this_session = self._state.purchase_dates.get(symbol) == current_session
                if self.market_config.t_plus_one and (bought_this_step or bought_this_session):
                    blocked_sells_t_plus_one += 1
                    continue
                proceeds = shares_to_sell * price
                net_proceeds = proceeds * (
                    1.0 - self.market_config.sell_cost_bps / 10_000 - self.market_config.sell_tax_bps / 10_000
                )
                self._state.cash += net_proceeds
                traded_value += proceeds
                if target == 0:
                    self._state.holdings.pop(symbol, None)
                    self._state.purchase_steps.pop(symbol, None)
                    self._state.purchase_dates.pop(symbol, None)
                else:
                    self._state.holdings[symbol] = target

        for symbol, target in target_shares.items():
            current_shares = self._state.holdings.get(symbol, 0)
            if target <= current_shares:
                continue
            if not candidate_buyable.get(symbol, True):
                blocked_buys_market += 1
                continue
            price = current_prices[symbol]
            shares_to_buy = target - current_shares
            cost_per_share = price * (1.0 + self.market_config.buy_cost_bps / 10_000)
            affordable = int(max(0.0, self._state.cash - desired_cash) / max(cost_per_share, 1e-9))
            affordable = (affordable // lot_size) * lot_size
            executed = min(shares_to_buy, affordable)
            if executed <= 0:
                continue
            trade_cost = executed * cost_per_share
            self._state.cash -= trade_cost
            traded_value += executed * price
            self._state.holdings[symbol] = current_shares + executed
            self._state.purchase_steps[symbol] = self._current_step
            self._state.purchase_dates[symbol] = current_session

        for symbol in [symbol for symbol, shares in self._state.holdings.items() if shares <= 0]:
            self._state.holdings.pop(symbol, None)
            self._state.purchase_steps.pop(symbol, None)
            self._state.purchase_dates.pop(symbol, None)
        self._last_trade_constraints = {
            "blocked_buys_market": blocked_buys_market,
            "blocked_sells_limit_down": blocked_sells_limit_down,
            "blocked_sells_t_plus_one": blocked_sells_t_plus_one,
        }
        return traded_value / max(portfolio_value, 1e-9)

    def _compute_reward(
        self,
        raw_return: float,
        turnover: float,
        portfolio_value_after: float,
        cash_weight: float,
    ) -> tuple[float, dict[str, float]]:
        reward_config = self.reward_config
        peak_value = max(self._peak_portfolio_value, portfolio_value_after)
        drawdown = max(0.0, 1.0 - portfolio_value_after / max(peak_value, 1e-9))
        blocked_trade_count = float(sum(self._last_trade_constraints.values()))
        volatility_window = max(int(reward_config.volatility_window), 1)
        recent_returns = (self._recent_returns + [float(raw_return)])[-volatility_window:]
        realized_volatility = float(np.std(recent_returns, ddof=0)) if len(recent_returns) > 1 else 0.0

        return_component = float(reward_config.return_weight * raw_return)
        turnover_cost = float(reward_config.turnover_penalty * turnover)
        drawdown_cost = float(reward_config.drawdown_penalty * drawdown)
        volatility_cost = float(reward_config.volatility_penalty * realized_volatility)
        constraint_cost = float(reward_config.constraint_penalty * blocked_trade_count)
        cash_cost = float(reward_config.cash_penalty * max(cash_weight, 0.0))
        reward = return_component - turnover_cost - drawdown_cost - volatility_cost - constraint_cost - cash_cost

        if reward_config.clip_min is not None:
            reward = max(float(reward_config.clip_min), reward)
        if reward_config.clip_max is not None:
            reward = min(float(reward_config.clip_max), reward)

        self._peak_portfolio_value = peak_value
        self._recent_returns = recent_returns
        return reward, {
            "raw_return": float(raw_return),
            "reward_return_component": return_component,
            "reward_turnover_penalty": turnover_cost,
            "reward_drawdown_penalty": drawdown_cost,
            "reward_volatility_penalty": volatility_cost,
            "reward_constraint_penalty": constraint_cost,
            "reward_cash_penalty": cash_cost,
            "drawdown": float(drawdown),
            "realized_volatility": realized_volatility,
            "blocked_trade_count": blocked_trade_count,
            "cash_weight": float(cash_weight),
        }

    def _get_observation(self) -> np.ndarray:
        index = min(self._current_step, len(self.panel.dates) - 1)
        feature_matrix = self.panel.features[index]
        price_map = self.panel.price_maps[index]
        portfolio_value = max(self._portfolio_value(price_map), 1e-9)
        rows: list[np.ndarray] = []
        for slot, symbol in enumerate(self.panel.symbols[index]):
            if not symbol:
                row = np.zeros(len(self.panel.feature_columns) + 2, dtype=np.float32)
            else:
                holding_value = self._state.holdings.get(symbol, 0) * price_map.get(symbol, 0.0)
                row = np.concatenate(
                    [
                        feature_matrix[slot],
                        np.array([holding_value / portfolio_value, self._state.cash / portfolio_value], dtype=np.float32),
                    ]
                )
            rows.append(row.astype(np.float32))
        if self.include_cash:
            cash_row = np.zeros(len(self.panel.feature_columns) + 2, dtype=np.float32)
            cash_row[-2] = self._state.cash / portfolio_value
            cash_row[-1] = self._state.cash / portfolio_value
            rows.append(cash_row)
        return np.concatenate(rows, axis=0)

    def _terminal_observation(self) -> np.ndarray:
        return np.zeros(self.observation_space.shape, dtype=np.float32)

    def _get_info(self) -> dict[str, float | int]:
        index = min(self._current_step, len(self.panel.dates) - 1)
        price_map = self.panel.price_maps[index]
        info = {
            "step": int(self._current_step),
            "portfolio_value": float(self._portfolio_value(price_map)),
            "cash": float(self._state.cash),
            "positions": int(len(self._state.holdings)),
        }
        info.update(self._last_trade_constraints)
        return info
