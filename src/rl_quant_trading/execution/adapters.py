from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class ExecutionConstraints:
    lot_size: int = 100
    allow_short: bool = False
    buy_cost_bps: float = 8
    sell_cost_bps: float = 8
    sell_tax_bps: float = 10


@dataclass(slots=True)
class TargetAllocation:
    as_of_date: str
    weights: dict[str, float]
    cash_weight: float = 0.0


@dataclass(slots=True)
class PortfolioSnapshot:
    cash: float
    holdings: dict[str, int] = field(default_factory=dict)
    prices: dict[str, float] = field(default_factory=dict)

    @property
    def equity(self) -> float:
        holdings_value = sum(self.holdings.get(symbol, 0) * self.prices.get(symbol, 0.0) for symbol in self.holdings)
        return float(self.cash + holdings_value)


@dataclass(slots=True)
class TradeInstruction:
    symbol: str
    side: str
    shares: int
    reference_price: float
    target_weight: float


class MockVnpyExecutionAdapter:
    def generate_orders(
        self,
        *,
        allocation: TargetAllocation,
        snapshot: PortfolioSnapshot,
        constraints: ExecutionConstraints,
    ) -> list[TradeInstruction]:
        total_equity = max(snapshot.equity, 0.0)
        lot_size = max(int(constraints.lot_size), 1)
        target_shares: dict[str, int] = {}
        all_symbols = set(snapshot.holdings) | set(allocation.weights)

        for symbol in all_symbols:
            price = snapshot.prices.get(symbol)
            if price is None or price <= 0:
                continue
            desired_value = total_equity * allocation.weights.get(symbol, 0.0)
            desired_shares = int(desired_value / price)
            desired_shares = (desired_shares // lot_size) * lot_size
            if desired_shares < 0 and not constraints.allow_short:
                desired_shares = 0
            target_shares[symbol] = desired_shares

        instructions: list[TradeInstruction] = []
        for symbol in sorted(all_symbols):
            price = snapshot.prices.get(symbol)
            if price is None or price <= 0:
                continue
            current_shares = snapshot.holdings.get(symbol, 0)
            desired_shares = target_shares.get(symbol, 0)
            delta = desired_shares - current_shares
            if delta == 0:
                continue
            side = "BUY" if delta > 0 else "SELL"
            instructions.append(
                TradeInstruction(
                    symbol=symbol,
                    side=side,
                    shares=abs(delta),
                    reference_price=float(price),
                    target_weight=float(allocation.weights.get(symbol, 0.0)),
                )
            )

        instructions.sort(key=lambda instruction: (instruction.side != "SELL", instruction.symbol))
        return instructions
