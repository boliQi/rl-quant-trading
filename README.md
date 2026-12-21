# RL Quant Trading

[![Tests](https://github.com/boliQi/rl-quant-trading/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/boliQi/rl-quant-trading/actions/workflows/tests.yml)
[English guide](README.en.md) · [研究路线](docs/roadmap.md) · [实验笔记](docs/research/README.md) · [模拟调仓](docs/automation_trading_system.md)

面向 A 股的量化研究项目。用同一组候选股票比较等权、按信号配权和 PPO 调权，观察收益、回撤、换手和交易约束的影响。仓库还保留了美股均线策略和单股强化学习实验。

**当前阶段为研究与模拟。** 交易适配器仅输出本地模拟指令，没有连接券商。历史模拟结果不能代表未来收益。

## 先跑一个离线示例

安装依赖后，无需行情下载、账号或 GPU 即可运行。建议用 Python 3.11，在仓库根目录执行命令。

```bash
git clone https://github.com/boliQi/rl-quant-trading.git
cd rl-quant-trading
conda env create -f environment.yml
conda activate quant
python examples/offline_portfolio.py
python -m pytest -q
```

如果已有独立的 Python 环境，可以用 `python -m pip install -e ".[dev]"` 安装离线示例和测试所需的依赖。要运行下面的 A 股研究流程，再安装 `python -m pip install akshare lightgbm scikit-learn`。

若 Windows 提示无权访问 pytest 默认临时目录，可在 PowerShell 中为本次测试指定一个全新的临时目录。pytest 会清空指定目录，请勿指向已有数据。

```powershell
python -m pytest -q --basetemp "$env:TEMP/quant-$(New-Guid)"
```

[离线示例](examples/offline_portfolio.py)用固定随机种子生成 30 只虚拟股票的价格和成交量。前 60 个工作日用于计算滚动指标，随后 60 个日期用于比较股票池平均收益、前 20 名等权和按信号配权。程序打印累计收益和最大回撤，不读取账户或写入实验目录。

## 运行 A 股组合研究

先检查数据来源和日期范围。以下两步需要网络并会在本地生成行情文件、模型和报告，耗时取决于行情源和训练环境。

```bash
python scripts/expand_market_data.py --config configs/data/cn_csi300_daily_expansion.yaml
python scripts/train_portfolio_agent.py --config configs/portfolio/cn_csi300_daily_expanded_ppo.yaml
```

[扩展日线配置](configs/portfolio/cn_csi300_daily_expanded_ppo.yaml)使用 2018–2023 年训练、2024 年验证、2025 年至 2026 年 8 月测试。先用 LightGBM 对候选股评分，再让 PPO 在 40 只候选股等权配置的基础上微调仓位，每 20 个交易日调仓一次。缺少 LightGBM 时会使用规则评分。

| 想查看的结果 | 本地产物 |
| --- | --- |
| 股票覆盖范围、下载失败和复用记录 | `artifacts/data_expansion/cn/<实验名>/data_expansion_manifest.json` |
| 评分后端、实际日期和股票数量 | `artifacts/portfolio/cn/<实验名>/workflow_metadata.json` |
| 基准、等权和按信号配权的结果 | `baseline_summary.json`、`baseline_returns.csv` |
| PPO 的验证和测试表现 | `rl_summary.json`、`rl_test_returns.csv`、`validation_checkpoints.json` |

### 解读结果前请检查

- 当前用静态成分名单回填历史，可能产生幸存者偏差。配置指定的基准代码缺失时，程序会改用股票池日均收益。
- 评分目标为下一根行情数据的收盘收益。训练边界的标签、收盘信号与成交时点仍需进一步隔离。日常模拟会取文件中的最新行情，回放时应先裁剪数据。
- 等权基线按权重计算收益，PPO 按持股和现金模拟成交。要判断调权带来的增益，应在同一成交环境中增加零残差对照。
- 日常模拟指令来自模型评分与配置的等权或 softmax 规则。PPO 的测试结果属于独立研究流程。

## 找到对应的实验

| 任务 | 配置或说明 | 入口 |
| --- | --- | --- |
| 数据扩充 | [下载配置](configs/data/) | [expand_market_data.py](scripts/expand_market_data.py) |
| 组合训练 | [组合配置](configs/portfolio/) | [train_portfolio_agent.py](scripts/train_portfolio_agent.py) |
| 调仓周期、候选数量和奖励比较 | [滚动验证配置](configs/portfolio/cn_csi300_daily_expanded_rebalance_walk_forward.yaml) | [sweep_portfolio_rewards.py](scripts/sweep_portfolio_rewards.py) |
| 模拟调仓 | [日线与日内配置](configs/automation/) | [run_daily_pipeline.py](scripts/run_daily_pipeline.py) |
| 均线策略 | [规则配置](configs/rule_based/) | [run_rule_based.py](scripts/run_rule_based.py) |
| 单股 PPO 与 Q-learning | [单股配置](configs/rl/) | [train_rl_agent.py](scripts/train_rl_agent.py) |
| 实验汇总 | [目标配置](configs/objective/) | [run_rl_objective_suite.py](scripts/run_rl_objective_suite.py) |

## 本地数据与隐私

- 真实持仓请另存为 `data/positions/current_positions.json`。提交到仓库的[空仓模板](data/positions/current_positions.example.json)只演示字段格式，请勿直接填入个人数据。
- `data/` 中的行情、Qlib 数据和私人持仓，以及 `artifacts/` 中的训练模型和报告均由本地生成。项目通过 [.gitignore](.gitignore) 排除这些文件。
- 本机配置放在 `configs/local/`，凭据放在本地环境变量中。提交前请检查 `git diff --cached`。

开发代码位于 [src/rl_quant_trading](src/rl_quant_trading/)，[测试](tests/)使用合成数据和模拟数据源。GitHub Actions 会在主分支更新和提交合并请求时运行离线示例与测试。
