from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from rl_quant_trading.common.gym_compat import gym, spaces


@dataclass(slots=True)
class TradingState:
    cash: float
    shares: int


class TradingEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(
        self,
        frame: pd.DataFrame,
        feature_columns: list[str],
        window_size: int,
        initial_cash: float,
        trading_cost_bps: float,
    ) -> None:
        super().__init__()
        if len(frame) <= window_size:
            raise ValueError("Frame length must be larger than window size.")

        self.frame = frame.reset_index(drop=True)
        self.feature_columns = feature_columns
        self.window_size = window_size
        self.initial_cash = float(initial_cash)
        self.trading_cost = float(trading_cost_bps) / 10_000

        obs_width = len(feature_columns) + 2
        self.action_space = spaces.Discrete(3)
        self.observation_space = spaces.Box(
            low=-np.inf,
            high=np.inf,
            shape=(window_size, obs_width),
            dtype=np.float32,
        )
        self._state = TradingState(cash=self.initial_cash, shares=0)
        self._current_step = window_size - 1

    def reset(self, *, seed: int | None = None, options: dict | None = None) -> tuple[np.ndarray, dict]:
        super().reset(seed=seed)
        self._state = TradingState(cash=self.initial_cash, shares=0)
        self._current_step = self.window_size - 1
        return self._get_observation(), self._get_info()

    def step(self, action: int) -> tuple[np.ndarray, float, bool, bool, dict]:
        price = float(self.frame.loc[self._current_step, "Close"])
        previous_value = self._portfolio_value(price)
        self._current_step += 1
        fill = self.frame.loc[self._current_step, "Open" if "Open" in self.frame else "Close"]
        self._apply_action(action, float(fill))
        terminated = self._current_step >= len(self.frame) - 1
        next_price = float(self.frame.loc[self._current_step, "Close"])
        current_value = self._portfolio_value(next_price)
        reward = (current_value - previous_value) / self.initial_cash
        return self._get_observation(), float(reward), terminated, False, self._get_info()

    def _apply_action(self, action: int, price: float) -> None:
        trade_price = price * (1 + self.trading_cost)
        sell_price = price * (1 - self.trading_cost)

        if action == 1 and self._state.shares == 0:
            shares_to_buy = int(self._state.cash // trade_price)
            if shares_to_buy > 0:
                self._state.cash -= shares_to_buy * trade_price
                self._state.shares += shares_to_buy
        elif action == 2 and self._state.shares > 0:
            self._state.cash += self._state.shares * sell_price
            self._state.shares = 0

    def _portfolio_value(self, price: float) -> float:
        return self._state.cash + self._state.shares * price

    def _get_observation(self) -> np.ndarray:
        start = self._current_step - self.window_size + 1
        history = self.frame.loc[start : self._current_step, self.feature_columns].to_numpy(dtype=np.float32)
        position_column = np.full((self.window_size, 1), float(self._state.shares > 0), dtype=np.float32)
        cash_ratio = np.full(
            (self.window_size, 1),
            self._portfolio_value(float(self.frame.loc[self._current_step, "Close"])) / self.initial_cash,
            dtype=np.float32,
        )
        return np.concatenate([history, position_column, cash_ratio], axis=1)

    def _get_info(self) -> dict[str, float]:
        price = float(self.frame.loc[self._current_step, "Close"])
        return {
            "step": float(self._current_step),
            "price": price,
            "cash": float(self._state.cash),
            "shares": float(self._state.shares),
            "portfolio_value": float(self._portfolio_value(price)),
        }
