"""Verify the daily baseline and PPO records of a trusted local training run."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rl_quant_trading.common.config import load_config
from rl_quant_trading.portfolio.audit import audit_portfolio_run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/portfolio/cn_csi300_daily_expanded_ppo.yaml")
    args = parser.parse_args()
    config = load_config(args.config)
    root = Path("artifacts/portfolio") / config.app.market / config.app.experiment_name
    report = root / "replay_audit.json"
    report.unlink(missing_ok=True)
    result = audit_portfolio_run(args.config)
    report.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Verified {result['return_periods']} periods. Report saved to {report}")


if __name__ == "__main__":
    main()
