"""Causal scoring for both offline portfolio training and as-of reports."""
from __future__ import annotations

import numpy as np
import pandas as pd

from rl_quant_trading.common.config import AppConfig
from rl_quant_trading.common.point_in_time import apply_membership, cutoff_time, visible_bars


def build_signal_scores(frame: pd.DataFrame, config: AppConfig, feature_columns: list[str],
                        *, as_of=None) -> tuple[pd.DataFrame, dict[str, object]]:
    if as_of is not None:
        frame = visible_bars(frame, as_of, config)
    frame = frame.drop(columns=["target_return_1d", "next_close", "label_end"], errors="ignore")
    data = apply_membership(frame, config).sort_values(["Symbol", "Date"]).reset_index(drop=True)
    data.loc[data.Symbol.isin([config.workflow.benchmark, config.workflow.price_benchmark]), "is_member"] = False
    data["model_score"] = data["signal_score"].astype(float) if "signal_score" in data else 0.0
    start = pd.Timestamp(config.workflow.train_start)
    end = cutoff_time(config.workflow.train_end, config.app.market)
    member = data.is_member
    if not pd.api.types.is_bool_dtype(member) or member.isna().any():
        raise ValueError("is_member must be boolean")
    # Start the label at the fill. With close-only data the first attainable
    # return ends two bars after the signal. Never jump over a missing bar.
    calendar = pd.DatetimeIndex(data.Date.unique()).sort_values()
    following = pd.Series(calendar[1:], index=calendar[:-1])
    grouped = data.groupby("Symbol")
    entry_date = grouped.Date.shift(-1)
    entry = grouped["Open" if "Open" in data else "Close"].shift(-1)
    horizon = 1 if "Open" in data else 2
    label_end = grouped.Date.shift(-horizon)
    target = grouped.Close.shift(-horizon) / entry - 1
    train = member & data.Date.between(start, end)
    complete = train & label_end.le(end) & entry_date.eq(data.Date.map(following))
    if horizon == 2:
        complete &= label_end.eq(entry_date.map(following))
    complete &= target.notna() & np.isfinite(target) & (entry > 0)
    if "Volume" in data:
        complete &= grouped.Volume.shift(-1).gt(0) & grouped.Volume.shift(-horizon).gt(0)
    details = {
        "backend": "heuristic", "train_rows": int(complete.sum()),
        "boundary_labels_excluded": int((train & label_end.gt(end)).sum()),
        "target": "next_open_to_close" if "Open" in data else "next_close_to_following_close",
        "scoring_windows": [],
    }
    try:
        from lightgbm import LGBMRegressor
    except ImportError:
        return data, details

    # During training, freeze a prior-years model for each calendar year.
    # The first year uses only the causal heuristic. The final model is
    # frozen at train_end for all later validation and test predictions.
    def predict(fit, predict_rows):
        if not predict_rows.any() or not fit.any():
            return
        model = LGBMRegressor(random_state=config.rl.seed, n_estimators=200, learning_rate=0.05,
                              num_leaves=31, colsample_bytree=0.8, verbosity=-1, n_jobs=4)
        model.fit(data.loc[fit, feature_columns], target[fit])
        data.loc[predict_rows, "model_score"] = model.predict(data.loc[predict_rows, feature_columns])
        details["backend"] = "lightgbm"
        details["scoring_windows"].append({
            "fit_rows": int(fit.sum()),
            "last_label": label_end[fit].max().isoformat(),
            "first_prediction": data.Date[predict_rows].min().isoformat(),
            "last_prediction": data.Date[predict_rows].max().isoformat(),
        })

    years = data.Date.dt.year
    for year in sorted(years[train].unique()):
        predict(complete & (label_end < pd.Timestamp(year=int(year), month=1, day=1)),
                train & (years == year))
    predict(complete, member & data.Date.gt(end))
    return data, details
