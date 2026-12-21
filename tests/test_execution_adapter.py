from rl_quant_trading.execution.adapters import (
    ExecutionConstraints,
    MockVnpyExecutionAdapter,
    PortfolioSnapshot,
    TargetAllocation,
)


def test_mock_execution_adapter_generates_lot_sized_orders() -> None:
    adapter = MockVnpyExecutionAdapter()
    snapshot = PortfolioSnapshot(
        cash=100000,
        holdings={"AAA": 500, "BBB": 200},
        prices={"AAA": 10.0, "BBB": 20.0, "CCC": 25.0},
    )
    allocation = TargetAllocation(
        as_of_date="2024-01-31",
        weights={"AAA": 0.10, "BBB": 0.0, "CCC": 0.30},
        cash_weight=0.60,
    )
    constraints = ExecutionConstraints(lot_size=100, allow_short=False)

    orders = adapter.generate_orders(allocation=allocation, snapshot=snapshot, constraints=constraints)
    assert orders
    assert orders[0].side == "SELL"
    assert all(order.shares % 100 == 0 for order in orders)
    assert {order.symbol for order in orders} == {"AAA", "BBB", "CCC"}
