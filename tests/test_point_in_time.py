from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import yaml

from rl_quant_trading.automation.daily_pipeline import run_daily_pipeline
from rl_quant_trading.common.backtest import backtest_positions
from rl_quant_trading.common.config import MarketConfig, load_config
from rl_quant_trading.common.data import build_features, export_qlib_bundle
from rl_quant_trading.common.point_in_time import apply_membership, visible_bars
from rl_quant_trading.portfolio.env import PortfolioAllocationEnv, build_candidate_panel
from rl_quant_trading.portfolio.pipeline import (
    evaluate_baselines, evaluate_rl_policy, run_portfolio_research, summarize_return_frame,
)
from rl_quant_trading.portfolio.scoring import build_signal_scores


def config():
    cfg = load_config("configs/portfolio/cn_csi300_ppo.yaml")
    cfg.market = MarketConfig(lot_size=1, buy_cost_bps=0, sell_cost_bps=0, sell_tax_bps=0)
    cfg.rl.candidate_count = 1
    cfg.env.initial_cash = 1000
    cfg.workflow.benchmark = "universe_mean"
    return cfg


def quotes(symbol="A"):
    return pd.DataFrame({
        "Date": pd.date_range("2024-01-01", periods=4), "Symbol": symbol,
        "Open": [10., 20., 24., 24.], "Close": [10., 22., 24., 25.],
        "Volume": 1_000_000, "model_score": 1., "signal_score": 1.,
    })


def test_price_jump_before_entry_is_excluded_and_terminal_value_is_current():
    df = quotes()
    cfg = config()
    history, summary = evaluate_baselines(df, cfg)
    assert list(history.Date) == list(df.Date[1:])
    assert list(history.signal_date) == list(df.Date[:-1])
    assert history.equal_weight_return.iloc[0] == pytest.approx(.10)
    assert summary["equal_weight"]["final_equity"] == pytest.approx(1250.)
    panel = build_candidate_panel(df, feature_columns=["signal_score"], candidate_count=1)
    model = SimpleNamespace(predict=lambda observation, deterministic: (np.zeros(2), None))
    result, trades = evaluate_rl_policy(model, panel, cfg)
    assert result["final_equity"] == pytest.approx(trades.portfolio_value.iloc[-1])
    np.testing.assert_allclose(trades.strategy_return, history.zero_residual_return)
    np.testing.assert_allclose(trades.turnover, history.zero_residual_turnover)
    native = backtest_positions(df.assign(signal=1), position_column="signal",
                                initial_cash=1000, trading_cost_bps=0)
    assert native.frame.strategy_return.iloc[1] == pytest.approx(.10)


def test_missing_bars_do_not_change_rank_or_borrow_future_prices():
    a = quotes().drop(index=2)
    b = quotes("B").assign(model_score=0.)
    panel = build_candidate_panel(pd.concat([a, b]), feature_columns=["signal_score"], candidate_count=1)
    env = PortfolioAllocationEnv(panel, initial_cash=1000, market_config=config().market,
                                 include_cash=False, rebalance_interval=10)
    env.reset()
    assert panel.symbols[1] == ["A"]
    assert not panel.buyable[1, 0]
    env.step(np.zeros(1))
    *_, info = env.step(np.zeros(1))
    assert info["portfolio_value"] == 1100
    assert info["raw_return"] == 0
    assert info["unpriced_holdings"] == 1
    *_, info = env.step(np.zeros(1))
    assert info["portfolio_value"] == 1250


def test_dividend_and_bonus_shares_credit_only_prior_holdings():
    frame = quotes()
    frame["Open"] = frame["Close"] = [20., 20., 9., 9.]
    frame["Dividend"] = [0., 0., 2., 0.]
    frame["ShareFactor"] = [1., 1., 2., 1.]
    cfg = config()
    cfg.workflow.rebalance_frequency = 20
    history, summary = evaluate_baselines(frame, cfg)
    assert summary["equal_weight"]["total_return"] == 0
    assert history.benchmark_return.iloc[1] == 0


def test_membership_exit_reentry_and_qlib_ranges(tmp_path):
    cfg = config()
    path = tmp_path / "intervals.csv"
    path.write_text("Symbol,start_date,end_date\nA,2024-01-01,2024-01-03\n"
                    "B,2024-01-03,2024-01-04\nA,2024-01-04,\n", encoding="utf8")
    cfg.data.membership_path = str(path)
    cfg.data.expected_members = 1
    data = apply_membership(pd.concat([quotes(), quotes("B")]).sample(frac=1, random_state=2), cfg)
    assert data[data.is_member].sort_values("Date").Symbol.tolist() == ["A", "A", "B", "A"]
    panel = build_candidate_panel(data, feature_columns=["signal_score"], candidate_count=1)
    assert panel.symbols == [["A"], ["A"], ["B"]]
    assert not panel.buyable[1, 0]  # A leaves before the next open.
    assert panel.sellable_maps[1]["A"]
    export_qlib_bundle(data, tmp_path, universe="test", feature_set="alpha158")
    ranges = pd.read_csv(tmp_path / "instruments/test.csv")
    assert len(ranges[ranges.instrument == "A"]) == 2
    cfg.data.membership_valid_through = "2024-01-03"
    with pytest.raises(ValueError, match="stale"):
        apply_membership(data, cfg)
    cfg.data.membership_valid_through = ""
    with path.open("a", encoding="utf8") as stream:
        stream.write("A,2024-01-02,2024-01-03\n")
    with pytest.raises(ValueError, match="Overlapping"):
        apply_membership(data, cfg)


def test_named_benchmark_fails_closed_and_is_never_a_candidate(tmp_path):
    cfg = config()
    cfg.workflow.benchmark = "INDEX"
    with pytest.raises(ValueError, match="Benchmark INDEX missing"):
        evaluate_baselines(quotes(), cfg)
    index = quotes("INDEX").assign(Close=[100, 100, 90, 90], model_score=1000.)
    _, summary = evaluate_baselines(pd.concat([quotes(), index]), cfg)
    assert summary["benchmark"]["total_return"] == pytest.approx(-.1)
    assert summary["equal_weight"]["total_return"] == pytest.approx(.25)
    path = tmp_path / "index.csv"
    cfg.data.benchmark_path = str(path)
    index.drop(index=2).to_csv(path, index=False)
    with pytest.raises(ValueError, match="missing or invalid"):
        evaluate_baselines(quotes(), cfg)
    index.iloc[::-1].to_csv(path, index=False)
    _, external = evaluate_baselines(quotes(), cfg)
    assert external == summary


def test_time_ordered_scoring_does_not_leak_into_training(monkeypatch):
    records = []

    class Spy:
        def __init__(self, **kwargs):
            pass

        def fit(self, x, y):
            records.append(list(x.day_id))
            self.score = float(y.mean())

        def predict(self, x):
            return np.full(len(x), self.score)

    monkeypatch.setitem(sys.modules, "lightgbm", SimpleNamespace(LGBMRegressor=Spy))
    cfg = config()
    cfg.workflow.train_start, cfg.workflow.train_end = "2022-01-01", "2023-12-31"
    frame = pd.DataFrame({
        "Date": pd.to_datetime(["2022-12-29", "2022-12-30", "2023-01-03", "2023-12-29",
                                "2024-01-02", "2024-01-03"]),
        "Symbol": "A", "Open": 10., "Close": [10., 11., 9., 11., 12., 13.],
        "day_id": range(6), "target_return_1d": 999.,
    })
    scored, meta = build_signal_scores(frame, cfg, ["day_id"])
    assert records == [[0], [0, 1, 2]]
    assert meta["boundary_labels_excluded"] == 1
    assert meta["train_rows"] == 3
    assert "target_return_1d" not in scored
    assert all(w["last_label"] < w["first_prediction"] for w in meta["scoring_windows"])
    frame.loc[4:, "Close"] = 800.
    changed, _ = build_signal_scores(frame, cfg, ["day_id"])
    np.testing.assert_array_equal(changed.model_score, scored.model_score)


def test_as_of_filters_before_scoring_and_order_generation(tmp_path):
    df = build_features(quotes(), "alpha158")
    data = tmp_path / "data.csv"
    cfg = tmp_path / "run.yaml"
    cfg.write_text(f"""
app:
  mode: portfolio
  experiment_name: cutoff
data:
  provider: csv
  universe: csi300
  dataset_path: {data.as_posix()}
market:
  limit_up_bps: 0
automation:
  output_dir: {tmp_path.as_posix()}
  refresh_data: false
  run_training: false
  generate_orders: true
""", encoding="utf8")
    df.to_csv(data, index=False)
    out = run_daily_pipeline(cfg, as_of_date="2024-01-02")
    assert pd.read_csv(out["scores_path"]).Date.max() == "2024-01-02"
    assert json.loads(out["decision_summary_path"].read_text())["market_data_date"] == "2024-01-02"
    before = {k: out[k].read_bytes() for k in ("scores_path", "orders_path", "target_allocation_path")}
    df.loc[2:, "Close"] = 0.01
    df.to_csv(data, index=False)
    out = run_daily_pipeline(cfg, as_of_date="2024-01-02")
    assert all(out[k].read_bytes() == expected for k, expected in before.items())
    with pytest.raises(ValueError, match="No completed"):
        run_daily_pipeline(cfg, as_of_date="2023-12-31")


def test_intraday_and_daily_cutoffs_respect_exchange_time():
    cfg = config()
    daily = visible_bars(quotes(), "2024-01-02T06:59:00Z", cfg)
    assert len(daily) == 1
    cfg.data.interval = "30m"
    bars = quotes().assign(Date=pd.date_range("2024-01-02 10:00", periods=4, freq="30min"))
    assert len(visible_bars(bars, "2024-01-02T02:30:00Z", cfg)) == 2
    utc_bars = bars.assign(Date=bars.Date.dt.tz_localize("Asia/Shanghai").dt.tz_convert("UTC"))
    cfg.data.provider = "yfinance"
    visible = visible_bars(utc_bars, "2024-01-02T02:30:00Z", cfg)
    assert visible.Date.tolist() == [pd.Timestamp("2024-01-02 10:00")]


def test_intraday_automation_with_training_uses_only_completed_bars(tmp_path, monkeypatch):
    template = Path("configs/automation/cn_intraday_rebalance.yaml")
    settings = yaml.safe_load(template.read_text(encoding="utf8"))
    settings["rl"]["total_timesteps"] = 16
    path = tmp_path / "replay.yaml"
    path.write_text(yaml.safe_dump(settings), encoding="utf8")
    dates = pd.to_datetime([
        "2026-03-31 10:00", "2026-03-31 10:30", "2026-03-31 11:00",
        "2026-04-01 10:00", "2026-04-01 10:30", "2026-04-01 11:00",
        "2026-06-01 10:00", "2026-06-01 10:30", "2026-06-01 11:00",
    ])
    bars = pd.DataFrame({"Date": dates, "Symbol": "AAA", "Close": 10.0, "Open": 10.0,
                         "Volume": 1_000_000})
    monkeypatch.setattr("rl_quant_trading.automation.daily_pipeline.download_universe_data",
                        lambda **kwargs: bars)
    monkeypatch.chdir(tmp_path)
    out = run_daily_pipeline(path, as_of_date="2026-06-01T10:30:00+08:00")
    meta = json.loads(out["metadata_path"].read_text())
    decision = json.loads(out["decision_summary_path"].read_text())
    assert meta["rebalance_interval"] == 1
    assert meta["segment_coverage"]["test"]["calendar_count"] == 2
    assert meta["rl"]["status"] == "trained"
    assert decision["score_backend"] == meta["score_backend"]["backend"]
    assert decision["weighting"] == "softmax" and not decision["uses_ppo_weights"]
    assert decision["market_data_timestamp"] == "2026-06-01T10:30:00"
    assert decision["positions_source"] == "simulated_cash"
    assert pd.read_csv(out["dataset_path"]).Date.max() == "2026-06-01 10:30:00"


def test_total_return_and_price_benchmarks_use_same_calendar(tmp_path):
    cfg = config()
    cfg.workflow.benchmark, cfg.workflow.price_benchmark = "H00300", "000300.SH"
    path = tmp_path / "benchmarks.csv"
    cfg.data.benchmark_path = str(path)
    index = pd.concat([
        quotes("H00300").assign(Close=[100, 101, 102, 103]),
        quotes("000300.SH").assign(Close=[100, 101, 101, 102]),
    ])
    index.iloc[::-1].to_csv(path, index=False)
    _, summary = evaluate_baselines(quotes(), cfg)
    assert summary["benchmark"]["total_return"] == pytest.approx(.03)
    assert summary["price_benchmark"]["total_return"] == pytest.approx(.02)
    with pytest.raises(ValueError, match="absent from the portfolio"):
        evaluate_baselines(quotes().drop(index=2), cfg)
    index[index.Symbol == "H00300"].to_csv(path, index=False)
    with pytest.raises(ValueError, match="000300.SH missing"):
        evaluate_baselines(quotes(), cfg)


def test_open_allocation_uses_rank_order_when_a_sale_is_blocked():
    cfg = config()
    cfg.rl.candidate_count = 2
    cfg.workflow.rebalance_frequency = 1
    stocks = []
    for symbol, scores in [("A", [2, 0, 0, 0]), ("B", [1, 0, 0, 0]),
                           ("Z", [0, 2, 2, 2]), ("C", [0, 1, 1, 1])]:
        stock = quotes(symbol).assign(Open=10., Close=10., model_score=scores)
        if symbol == "A":
            stock = stock.drop(index=2)
        stocks.append(stock)
    df = pd.concat(stocks).sample(frac=1, random_state=42)
    panel = build_candidate_panel(df, feature_columns=[], candidate_count=2, market_config=cfg.market)
    env = PortfolioAllocationEnv(panel, initial_cash=1000, market_config=cfg.market, include_cash=False)
    env.reset()
    env.step(np.zeros(2))
    env.step(np.zeros(2))
    assert env._state.holdings == {"A": 50, "Z": 50}


def test_momentum_control_changes_only_the_ranking_signal():
    cfg = config()
    a = quotes("A").assign(return_20d=0.)
    b = quotes("B").assign(return_20d=.1, model_score=0., Open=10., Close=10.)
    frame = pd.concat([a, b])
    history, summary = evaluate_baselines(frame, cfg)
    assert summary["equal_weight"]["total_return"] == pytest.approx(.25)
    assert summary["momentum_20_equal"]["total_return"] == 0.
    manual, _ = evaluate_baselines(frame.assign(model_score=frame.return_20d), cfg)
    np.testing.assert_array_equal(history.momentum_20_equal_return, manual.equal_weight_return)
    np.testing.assert_array_equal(history.momentum_20_equal_turnover, manual.equal_weight_turnover)


def test_drawdown_includes_loss_on_first_trade():
    result = summarize_return_frame(pd.DataFrame({"strategy_return": [-.1, .2]}), 100)
    assert result["max_drawdown"] == pytest.approx(-.1)


def test_close_only_labels_start_at_the_next_close():
    cfg = config()
    cfg.workflow.train_start, cfg.workflow.train_end = "2024-01-01", "2024-01-03"
    frame = quotes().drop(columns="Open")
    _, meta = build_signal_scores(frame, cfg, ["signal_score"])
    assert meta["train_rows"] == 1
    assert meta["target"] == "next_close_to_following_close"
    history, _ = evaluate_baselines(frame, cfg)
    assert history.equal_weight_return.iloc[0] == 0
    assert history.equal_weight_return.iloc[1] == pytest.approx(.09)


def test_missing_or_incomplete_membership_stops_run(tmp_path):
    cfg = config()
    cfg.data.expected_members = 2
    with pytest.raises(ValueError, match="historical membership file"):
        apply_membership(quotes(), cfg)
    path = tmp_path / "members.csv"
    cfg.data.membership_path = str(path)
    path.write_text("Symbol,start_date,end_date\nA,2024-01-01,\n", encoding="utf8")
    with pytest.raises(ValueError, match="Incomplete"):
        apply_membership(quotes(), cfg)
    with path.open("a", encoding="utf8") as stream:
        stream.write("B,2024-01-01,\n")
    with pytest.raises(ValueError, match="Missing price histories"):
        apply_membership(quotes(), cfg)


def test_overlapping_training_and_validation_rejected(tmp_path):
    path = tmp_path / "bad.yaml"
    quotes().to_csv(tmp_path / "d.csv", index=False)
    path.write_text(f"""
app:
  mode: portfolio
data:
  dataset_path: {(tmp_path / 'd.csv').as_posix()}
workflow:
  train_end: 2024-01-03
  valid_start: 2024-01-03
  valid_end: 2024-01-04
""", encoding="utf8")
    with pytest.raises(ValueError, match="chronological"):
        run_portfolio_research(path)
