from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from rl_quant_trading.common.config import load_config
from rl_quant_trading.common.data import (
    build_features,
    download_symbol_data,
    export_qlib_bundle,
    load_dataset,
    resolve_universe_symbols,
    save_dataset,
    summarize_dataset_coverage,
)


def expand_market_dataset(config_path: str | Path) -> dict[str, Path]:
    expansion_config_path = Path(config_path)
    raw = yaml.safe_load(expansion_config_path.read_text(encoding="utf-8")) or {}
    config = load_config(expansion_config_path)
    expansion = raw.get("expansion", {})
    output_path = Path(config.data.dataset_path)
    run_dir = Path(
        expansion.get(
            "output_dir",
            Path("artifacts/data_expansion") / config.app.market / config.app.experiment_name,
        )
    )
    run_dir.mkdir(parents=True, exist_ok=True)

    symbols = _resolve_symbols(raw, config)
    max_symbols = int(expansion.get("max_symbols", 0))
    if max_symbols > 0:
        symbols = symbols[:max_symbols]
    min_rows_per_symbol = int(expansion.get("min_rows_per_symbol", 1))
    continue_on_error = bool(expansion.get("continue_on_error", True))
    append_existing = bool(expansion.get("append_existing", False))
    reuse_existing = bool(expansion.get("reuse_existing", append_existing))
    cache_raw = bool(expansion.get("cache_raw", True))
    cache_dir = Path(expansion.get("cache_dir", run_dir / "raw_symbols"))
    if cache_raw:
        cache_dir.mkdir(parents=True, exist_ok=True)
    export_qlib = bool(expansion.get("export_qlib", bool(config.data.qlib_data_dir)))
    existing_frame = load_dataset(output_path) if append_existing and output_path.exists() else pd.DataFrame()

    records: list[dict[str, Any]] = []
    frames: list[pd.DataFrame] = [existing_frame] if not existing_frame.empty else []
    for symbol in symbols:
        existing_symbol_frame = _existing_symbol_frame(existing_frame, symbol)
        if reuse_existing and len(existing_symbol_frame) >= min_rows_per_symbol:
            records.append(
                {
                    "symbol": symbol,
                    "status": "reused_existing",
                    "rows": int(len(existing_symbol_frame)),
                    "start_date": _date_value(existing_symbol_frame["Date"].min()),
                    "end_date": _date_value(existing_symbol_frame["Date"].max()),
                }
            )
            continue
        cached_symbol_frame = _cached_symbol_frame(cache_dir, symbol) if cache_raw else pd.DataFrame()
        if len(cached_symbol_frame) >= min_rows_per_symbol:
            frames.append(cached_symbol_frame)
            records.append(
                {
                    "symbol": symbol,
                    "status": "reused_cache",
                    "rows": int(len(cached_symbol_frame)),
                    "start_date": _date_value(cached_symbol_frame["Date"].min()),
                    "end_date": _date_value(cached_symbol_frame["Date"].max()),
                }
            )
            continue
        try:
            frame = download_symbol_data(
                provider=config.data.provider,
                symbol=symbol,
                start_date=config.data.start_date,
                end_date=config.data.end_date,
                market=config.app.market,
                interval=config.data.interval,
            )
            status = "downloaded" if len(frame) >= min_rows_per_symbol else "skipped_insufficient_rows"
            record = {
                "symbol": symbol,
                "status": status,
                "rows": int(len(frame)),
                "start_date": _date_value(frame["Date"].min()) if not frame.empty else "",
                "end_date": _date_value(frame["Date"].max()) if not frame.empty else "",
            }
            if status == "downloaded":
                frames.append(frame)
                if cache_raw:
                    save_dataset(frame, _symbol_cache_path(cache_dir, symbol))
            records.append(record)
        except Exception as exc:
            records.append({"symbol": symbol, "status": "failed", "rows": 0, "error": str(exc)})
            if not continue_on_error:
                raise

    if not frames:
        _write_manifest(
            run_dir / "data_expansion_manifest.json",
            config_path=expansion_config_path,
            config=config,
            symbols=symbols,
            records=records,
            dataset_path=output_path,
            qlib_data_dir=None,
            coverage={},
        )
        raise ValueError("No symbols were downloaded or reused successfully.")

    combined = pd.concat(frames, ignore_index=True).sort_values(["Date", "Symbol"]).reset_index(drop=True)
    combined = (
        combined.drop_duplicates(["Date", "Symbol"], keep="last")
        .sort_values(["Date", "Symbol"])
        .reset_index(drop=True)
    )

    dataset = build_features(combined, config.features.feature_set)
    save_dataset(dataset, output_path)

    qlib_data_dir: Path | None = None
    if export_qlib and config.data.qlib_data_dir:
        qlib_data_dir = Path(config.data.qlib_data_dir)
        export_qlib_bundle(
            dataset,
            qlib_data_dir,
            universe=config.data.universe,
            feature_set=config.features.feature_set,
        )

    symbol_report_path = run_dir / "symbol_downloads.csv"
    manifest_path = run_dir / "data_expansion_manifest.json"
    pd.DataFrame(records).to_csv(symbol_report_path, index=False)
    _write_manifest(
        manifest_path,
        config_path=expansion_config_path,
        config=config,
        symbols=symbols,
        records=records,
        dataset_path=output_path,
        qlib_data_dir=qlib_data_dir,
        coverage=summarize_dataset_coverage(dataset),
    )
    return {
        "dataset_path": output_path,
        "manifest_path": manifest_path,
        "symbol_report_path": symbol_report_path,
        **({"qlib_data_dir": qlib_data_dir} if qlib_data_dir is not None else {}),
    }


def _resolve_symbols(raw: dict[str, Any], config) -> list[str]:
    expansion = raw.get("expansion", {})
    symbols_path = expansion.get("symbols_path", "")
    if symbols_path:
        path = Path(symbols_path)
        values = [
            line.strip()
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        if values:
            return values
    if config.data.universe == "single_asset":
        return [config.data.ticker] if config.data.ticker else []
    return resolve_universe_symbols(config.data.universe, config.data.provider, config.data.symbols)


def _write_manifest(
    manifest_path: Path,
    *,
    config_path: Path,
    config,
    symbols: list[str],
    records: list[dict[str, Any]],
    dataset_path: Path,
    qlib_data_dir: Path | None,
    coverage: dict[str, Any],
) -> None:
    status_counts = pd.Series([record["status"] for record in records], dtype=str).value_counts().to_dict()
    manifest = {
        "config_path": str(config_path),
        "generated_at": datetime.now(tz=UTC).isoformat(),
        "provider": config.data.provider,
        "market": config.app.market,
        "universe": config.data.universe,
        "interval": config.data.interval,
        "start_date": config.data.start_date,
        "end_date": config.data.end_date,
        "requested_symbol_count": int(len(symbols)),
        "status_counts": {str(key): int(value) for key, value in status_counts.items()},
        "downloaded_symbols": [record["symbol"] for record in records if record.get("status") == "downloaded"],
        "reused_symbols": [record["symbol"] for record in records if record.get("status") == "reused_existing"],
        "cached_symbols": [record["symbol"] for record in records if record.get("status") == "reused_cache"],
        "available_symbols": [
            record["symbol"]
            for record in records
            if record.get("status") in {"downloaded", "reused_existing", "reused_cache"}
        ],
        "failed_symbols": [record["symbol"] for record in records if record.get("status") == "failed"],
        "dataset_path": str(dataset_path),
        "qlib_data_dir": str(qlib_data_dir) if qlib_data_dir is not None else "",
        "coverage": coverage,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")


def _existing_symbol_frame(existing_frame: pd.DataFrame, symbol: str) -> pd.DataFrame:
    if existing_frame.empty or "Symbol" not in existing_frame.columns:
        return pd.DataFrame()
    return existing_frame.loc[existing_frame["Symbol"] == symbol].copy()


def _cached_symbol_frame(cache_dir: Path, symbol: str) -> pd.DataFrame:
    cache_path = _symbol_cache_path(cache_dir, symbol)
    if not cache_path.exists():
        return pd.DataFrame()
    try:
        return load_dataset(cache_path)
    except (OSError, ValueError):
        return pd.DataFrame()


def _symbol_cache_path(cache_dir: Path, symbol: str) -> Path:
    safe_symbol = str(symbol).replace(".", "_").replace("/", "_").replace("\\", "_")
    return cache_dir / f"{safe_symbol}.csv"


def _date_value(value: Any) -> str:
    if pd.isna(value):
        return ""
    return pd.Timestamp(value).isoformat()
