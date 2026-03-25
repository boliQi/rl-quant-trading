# RL Quant Trading

一个面向“强化学习 + 股票量化交易”的起始仓库，适合从单资产日频实验逐步扩展到多资产组合研究。

## 目标

- 建立可复现的强化学习量化研究流程
- 从最小可运行基线开始，逐步加入特征工程、交易成本和回测评估
- 让数据、环境、训练、实验配置彼此解耦，便于后续扩展

## 当前包含

- `configs/`：实验配置
- `scripts/`：下载数据和训练入口
- `src/rl_quant_trading/`：核心代码
- `tests/`：基础 smoke test
- `docs/`：研究路线图

## 快速开始

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .[dev]
python scripts/download_data.py --ticker AAPL --start-date 2018-01-01 --end-date 2024-12-31
python scripts/train_agent.py --config configs/default.yaml
```

## 推荐迭代路线

1. 先做单资产、日频、单智能体的最小基线
2. 加入交易成本、滑点和持仓约束
3. 增加 walk-forward 切分与多时段评估
4. 扩展到多资产配置和组合层 action space
5. 对比 PPO、A2C、DQN 与非 RL 基线策略

## 免责声明

本仓库仅用于研究和学习，不构成任何投资建议。真实交易前请自行完成风险评估、策略验证与合规审查。

