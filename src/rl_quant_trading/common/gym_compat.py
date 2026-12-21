from __future__ import annotations

from dataclasses import dataclass

import numpy as np

try:
    import gymnasium as gym
    from gymnasium import spaces
except ImportError:
    class _Env:
        metadata: dict[str, object] = {}

        def reset(self, *, seed: int | None = None, options: dict | None = None) -> tuple[object, dict]:
            if seed is not None:
                np.random.seed(seed)
            return None, {}

    @dataclass(slots=True)
    class _Box:
        low: float | np.ndarray
        high: float | np.ndarray
        shape: tuple[int, ...]
        dtype: type[np.floating] | type[np.integer] | np.dtype

        def sample(self) -> np.ndarray:
            low = np.full(self.shape, self.low, dtype=np.float32)
            high = np.full(self.shape, self.high, dtype=np.float32)
            return np.random.uniform(low, high).astype(self.dtype)

    @dataclass(slots=True)
    class _Discrete:
        n: int

        def sample(self) -> int:
            return int(np.random.randint(0, self.n))

    class _Spaces:
        Box = _Box
        Discrete = _Discrete

    class _GymModule:
        Env = _Env

    gym = _GymModule()
    spaces = _Spaces()
