from __future__ import annotations

import csv
import json
from dataclasses import asdict
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from rl_quant_trading.common.config import AppConfig, load_config
from rl_quant_trading.common.data import (
    add_market_microstructure_columns,
    build_features,
    download_ohlcv,
    download_universe_data,
    export_qlib_bundle,
    get_feature_columns,
    load_dataset,
    save_dataset,
    validate_columns,
)
from rl_quant_trading.common.point_in_time import cutoff_time, visible_bars
from rl_quant_trading.execution.adapters import (
    ExecutionConstraints,
    MockVnpyExecutionAdapter,
    PortfolioSnapshot,
    TargetAllocation,
    TradeInstruction,
)
from rl_quant_trading.portfolio.pipeline import run_portfolio_research
from rl_quant_trading.portfolio.scoring import build_signal_scores


def run_daily_pipeline(
    config_path: str | Path,
    *,
    as_of_date: str | None = None,
    skip_download: bool = False,
    skip_training: bool = False,
) -> dict[str, Path]:
    config = load_config(config_path)
    if config.app.mode != "portfolio":
        raise ValueError("Daily pipeline currently expects app.mode='portfolio'.")

    value = as_of_date or config.automation.as_of_date
    zone = "Asia/Shanghai" if config.app.market == "cn" else "America/New_York"
    cutoff = cutoff_time(value or pd.Timestamp.now(tz=zone), config.app.market)
    run_date = cutoff.date()
    output_dir = Path(config.automation.output_dir) / config.app.market / config.app.experiment_name
    output_dir.mkdir(parents=True, exist_ok=True)

    outputs: dict[str, Path] = {}
    if config.automation.refresh_data and not skip_download:
        outputs.update(_refresh_dataset(config, cutoff))

    dataset_path = Path(config.data.dataset_path)
    if not dataset_path.exists():
        raise FileNotFoundError(f"Dataset not found at {dataset_path}. Run with data refresh enabled first.")

    if config.automation.run_training and not skip_training:
        outputs.update(run_portfolio_research(config_path, as_of=cutoff))
        scores_path = outputs["scores_path"]
    else:
        scores_path = _score_current_dataset(config, output_dir, cutoff)
        outputs["scores_path"] = scores_path

    if config.automation.generate_orders:
        if "metadata_path" in outputs:
            metadata = json.loads(outputs["metadata_path"].read_text(encoding="utf-8"))
            backend = metadata["score_backend"]["backend"]
        else:
            metadata = json.loads((output_dir / "score_metadata.json").read_text(encoding="utf-8"))
            backend = metadata["backend"]
        decision_outputs = _write_rebalance_decision(config, scores_path, output_dir, cutoff, backend)
        outputs.update(decision_outputs)

    summary_path = output_dir / "run_summary.json"
    summary_path.write_text(
        json.dumps(
            {
                "as_of_date": run_date.isoformat(),
                "cutoff": cutoff.isoformat(),
                "config_path": str(Path(config_path)),
                "dataset_path": str(dataset_path),
                "interval": config.data.interval,
                "outputs": {key: str(value) for key, value in outputs.items()},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    outputs["summary_path"] = summary_path
    return outputs


def _resolve_data_window(config: AppConfig, run_date: date) -> tuple[str, str]:
    end_date = run_date if str(config.data.end_date).lower() in {"today", "now", "auto"} else _parse_date(config.data.end_date)
    end_date = min(run_date, end_date)
    if config.data.lookback_days:
        start_date = end_date - timedelta(days=int(config.data.lookback_days))
    elif str(config.data.start_date).lower() in {"auto", "lookback"}:
        start_date = end_date - timedelta(days=730)
    else:
        start_date = _parse_date(config.data.start_date)
    return start_date.isoformat(), end_date.isoformat()


def _parse_date(raw_value: str) -> date:
    return datetime.strptime(str(raw_value), "%Y-%m-%d").date()


def _refresh_dataset(config: AppConfig, cutoff: pd.Timestamp) -> dict[str, Path]:
    start_date, end_date = _resolve_data_window(config, cutoff.date())
    if config.data.universe != "single_asset":
        frame = download_universe_data(
            provider=config.data.provider,
            universe=config.data.universe,
            start_date=start_date,
            end_date=end_date,
            market=config.app.market,
            symbols=config.data.symbols,
            interval=config.data.interval,
        )
    else:
        frame = download_ohlcv(
            config.data.ticker,
            start_date,
            end_date,
            provider=config.data.provider,
            market=config.app.market,
            interval=config.data.interval,
        )

    dataset = build_features(visible_bars(frame, cutoff, config), config.features.feature_set)
    dataset_path = Path(config.data.dataset_path)
    save_dataset(dataset, dataset_path)
    qlib_path = export_qlib_bundle(
        dataset,
        config.data.qlib_data_dir,
        universe=config.data.universe,
        feature_set=config.features.feature_set,
    )
    return {"dataset_path": dataset_path, "qlib_bundle_path": Path(qlib_path)}


def _score_current_dataset(config: AppConfig, output_dir: Path, cutoff: pd.Timestamp) -> Path:
    frame = load_dataset(config.data.dataset_path, market=config.app.market)
    validate_columns(frame, ["Date", "Symbol", "Close"])
    feature_columns = get_feature_columns(config.features.feature_set)
    scored_frame, score_metadata = build_signal_scores(frame, config, feature_columns, as_of=cutoff)
    scores_path = output_dir / "scores.csv"
    scored_frame.to_csv(scores_path, index=False)
    (output_dir / "score_metadata.json").write_text(
        json.dumps(score_metadata, indent=2),
        encoding="utf-8",
    )
    return scores_path


def _write_rebalance_decision(
    config: AppConfig,
    scores_path: Path,
    output_dir: Path,
    run_date: date | pd.Timestamp,
    score_backend: str,
) -> dict[str, Path]:
    scores = pd.read_csv(scores_path, parse_dates=["Date"])
    validate_columns(scores, ["Date", "Symbol", "Close", "model_score"])
    cutoff = cutoff_time(run_date, config.app.market)
    scores = visible_bars(scores, cutoff, config)
    constrained_scores = _with_tradeability_flags(scores, config)
    latest_date = constrained_scores["Date"].max()
    latest_full = constrained_scores.loc[constrained_scores["Date"] == latest_date].copy()
    latest = latest_full.loc[latest_full["is_investable"]].copy()
    if "is_member" in latest:
        latest = latest[latest.is_member]
    latest = latest.sort_values(["model_score", "liquidity_score", "Symbol"], ascending=[False, False, True])
    latest = latest.head(config.decision.max_positions).reset_index(drop=True)
    if latest.empty:
        raise ValueError("No latest candidates are available for rebalance decision.")

    weights = _build_target_weights(latest, cash_weight=config.decision.cash_weight, method=config.decision.weighting)
    allocation = TargetAllocation(
        as_of_date=pd.Timestamp(latest_date).strftime("%Y-%m-%d"),
        weights=weights,
        cash_weight=float(config.decision.cash_weight),
    )

    latest_prices = dict(zip(latest_full["Symbol"], latest_full["Close"].astype(float)))
    snapshot = _load_snapshot(config.decision.current_positions_path, config.env.initial_cash, latest_prices)
    position_metadata = _load_position_metadata(config.decision.current_positions_path)
    constraints = ExecutionConstraints(
        lot_size=config.market.lot_size,
        allow_short=config.market.allow_short,
        buy_cost_bps=config.market.buy_cost_bps,
        sell_cost_bps=config.market.sell_cost_bps,
        sell_tax_bps=config.market.sell_tax_bps,
    )
    orders = MockVnpyExecutionAdapter().generate_orders(
        allocation=allocation,
        snapshot=snapshot,
        constraints=constraints,
    )
    orders, blocked_orders = _filter_orders_for_market_constraints(
        orders,
        latest_full,
        bought_today=position_metadata["bought_today"],
        config=config,
    )

    allocation_path = output_dir / "target_allocation.json"
    orders_path = output_dir / "orders.csv"
    blocked_orders_path = output_dir / "blocked_orders.csv"
    decision_path = output_dir / "decision_summary.json"
    allocation_path.write_text(json.dumps(asdict(allocation), indent=2), encoding="utf-8")
    _write_orders_csv(orders_path, orders)
    _write_blocked_orders_csv(blocked_orders_path, blocked_orders)
    decision_path.write_text(
        json.dumps(
            {
                "run_date": cutoff.date().isoformat(),
                "cutoff": cutoff.isoformat(),
                "market_data_timestamp": latest_date.isoformat(),
                "stale_market_date": latest_date.date() < cutoff.date(),
                "positions_source": "file" if config.decision.current_positions_path
                and Path(config.decision.current_positions_path).is_file() else "simulated_cash",
                "market_data_date": allocation.as_of_date,
                "score_backend": score_backend,
                "weighting": config.decision.weighting,
                "uses_ppo_weights": False,
                "interval": config.data.interval,
                "raw_candidate_count": int(len(latest_full)),
                "candidate_count": int(len(latest)),
                "filtered_low_liquidity_count": int((~latest_full["is_liquid"]).sum()),
                "filtered_limit_up_count": int((latest_full["is_liquid"] & latest_full["is_limit_up"]).sum()),
                "cash_weight": allocation.cash_weight,
                "snapshot_equity": snapshot.equity,
                "order_count": len(orders),
                "blocked_order_count": len(blocked_orders),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        "target_allocation_path": allocation_path,
        "orders_path": orders_path,
        "blocked_orders_path": blocked_orders_path,
        "decision_summary_path": decision_path,
    }


def _build_target_weights(frame: pd.DataFrame, *, cash_weight: float, method: str) -> dict[str, float]:
    investable_weight = max(0.0, 1.0 - float(cash_weight))
    if method == "equal":
        weight = investable_weight / len(frame)
        return {symbol: float(weight) for symbol in frame["Symbol"].tolist()}
    if method != "softmax":
        raise ValueError("decision.weighting must be 'softmax' or 'equal'.")

    scores = frame["model_score"].to_numpy(dtype=float)
    if np.allclose(scores, scores[0]):
        weights = np.full(len(frame), 1.0 / len(frame), dtype=float)
    else:
        logits = scores - np.max(scores)
        weights = np.exp(logits) / np.sum(np.exp(logits))
    weights = weights * investable_weight
    return {
        symbol: float(weight)
        for symbol, weight in zip(frame["Symbol"].tolist(), weights.tolist())
    }


def _with_tradeability_flags(frame: pd.DataFrame, config: AppConfig) -> pd.DataFrame:
    dataset = add_market_microstructure_columns(
        frame,
        limit_up_bps=config.market.limit_up_bps,
        limit_down_bps=config.market.limit_down_bps,
        limit_tolerance_bps=config.market.limit_tolerance_bps,
    )
    if "liquidity_score" not in dataset.columns:
        dataset["liquidity_score"] = np.log1p(dataset["Amount"].clip(lower=0)).astype(float)
    min_amount = max(float(config.market.min_liquidity_amount), 0.0)
    dataset["is_liquid"] = True if min_amount <= 0 else dataset["Amount"] >= min_amount
    if "Volume" in frame:
        dataset["is_liquid"] &= dataset.Volume.gt(0)
    dataset["is_investable"] = dataset["is_liquid"] & ~dataset["is_limit_up"]
    return dataset


def _load_snapshot(path: str, initial_cash: float, latest_prices: dict[str, float]) -> PortfolioSnapshot:
    if not path:
        return PortfolioSnapshot(cash=float(initial_cash), holdings={}, prices=latest_prices)
    snapshot_path = Path(path)
    if not snapshot_path.exists():
        return PortfolioSnapshot(cash=float(initial_cash), holdings={}, prices=latest_prices)
    raw = json.loads(snapshot_path.read_text(encoding="utf-8"))
    prices = {**{key: float(value) for key, value in raw.get("prices", {}).items()}, **latest_prices}
    holdings = {key: int(value) for key, value in raw.get("holdings", {}).items()}
    return PortfolioSnapshot(cash=float(raw.get("cash", initial_cash)), holdings=holdings, prices=prices)


def _load_position_metadata(path: str) -> dict[str, set[str]]:
    if not path:
        return {"bought_today": set()}
    snapshot_path = Path(path)
    if not snapshot_path.exists():
        return {"bought_today": set()}
    raw = json.loads(snapshot_path.read_text(encoding="utf-8"))
    bought_today = raw.get("bought_today", [])
    if isinstance(bought_today, dict):
        symbols = {symbol for symbol, value in bought_today.items() if value}
    else:
        symbols = set(bought_today)
    return {"bought_today": {str(symbol) for symbol in symbols}}


def _filter_orders_for_market_constraints(
    orders: list[TradeInstruction],
    latest_frame: pd.DataFrame,
    *,
    bought_today: set[str],
    config: AppConfig,
) -> tuple[list[TradeInstruction], list[dict[str, object]]]:
    status_by_symbol = latest_frame.set_index("Symbol").to_dict(orient="index")
    allowed: list[TradeInstruction] = []
    blocked: list[dict[str, object]] = []

    for order in orders:
        status = status_by_symbol.get(order.symbol, {})
        reason = ""
        if order.side == "BUY":
            if not bool(status.get("is_liquid", True)):
                reason = "liquidity_filter"
            elif bool(status.get("is_limit_up", False)):
                reason = "limit_up"
        elif order.side == "SELL":
            if bool(status.get("is_limit_down", False)):
                reason = "limit_down"
            elif config.market.t_plus_one and order.symbol in bought_today:
                reason = "t_plus_one"

        if reason:
            blocked.append({**asdict(order), "reason": reason})
        else:
            allowed.append(order)

    return allowed, blocked


def _write_orders_csv(path: Path, orders) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["symbol", "side", "shares", "reference_price", "target_weight"]
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for order in orders:
            writer.writerow(asdict(order))


def _write_blocked_orders_csv(path: Path, blocked_orders: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["symbol", "side", "shares", "reference_price", "target_weight", "reason"]
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for order in blocked_orders:
            writer.writerow(order)
