# RL Quant Trading

[![Tests](https://github.com/boliQi/rl-quant-trading/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/boliQi/rl-quant-trading/actions/workflows/tests.yml)
[English guide](README.en.md) · [知衡投研使用手册](docs/studio.md) · [研究路线](docs/roadmap.md) · [实验笔记](docs/research/README.md) · [模拟调仓](docs/automation_trading_system.md)

这个项目提供两条可以独立运行的工作流。**知衡投研**是面向 A 股、港股和美股的本机研究工作台，分别生成 5 日与 63 个交易日的条件计划。**组合实验**用同一组候选股票比较等权、按信号配权和 PPO 调权，观察收益、回撤、换手和交易约束的影响。

**当前阶段为研究与模拟。** 交易适配器仅输出本地模拟指令，没有连接券商。历史模拟结果不能代表未来收益。

从首页「开盘核对」查看发布首版和盘前更新版，分开核对模拟名额和零股观察。首次开盘当天可手动查快照，开盘满十五分钟后可再点「用日线复核」。对照两边的开盘价，冲突时暂停判断。在「排序对照」比较量价排名、延后入场、财报增量、换股间隔与提前退出。「发布后跟踪」只用当时留存的名单。[试验设计与结果](docs/studio_experiments.md) 说明如何用历史成分、当前股票池、分红调整后的指数基金和前瞻记录分开核对。

「全池分组」把盘前已评分股票分成十组，比较综合排名和量价排名。可以扣除同行业平均涨跌，查看从开盘前到首日结束、持有至到期各段的表现。未到期时只显示已核定的时段。

在「研究概览」点候选股的价格区间，可试算不同开盘价、交易费用和跳空损失。到「数据中心 → 核对开高低收」可筛选并导出同日行情有差异或缺值的股票。

在「投资计划 → 风险 → 排名稳定」用同一批资料复算五次，检查各股入围次数和综合名次跨度。筛选「计划名单」可直接核对本期候选。点击数据中心的「当期日线待补」可查看报价不全、价格冲突等明细。

在「历史验证 → 研究报告」按市场、周期和主题查找已登记的本机研究。先看结论与限制，再核验页面和数据包。Windows 用户可在这里打开报告或文件夹。[登记与使用方法](docs/studio.md#研究报告)

收盘更新后，到「数据中心 → 历史库管理 → 个股长历史」选「仅用本机」。用已下载的同源行情接续旧档案，查看接续股票数、基准日期和未补数量。首次建库及更新历史成分选「联网补查」。详见[长历史更新](docs/studio.md#更新方式与耗时)。

## 启动知衡投研

建议使用 Python 3.11 和 Node.js 24。在仓库根目录、已激活的 Python 环境中完成首次构建。

```powershell
python -m pip install -e ".[studio]"
npm --prefix studio-ui ci
npm --prefix studio-ui run build
python -m rl_quant_trading.studio
```

在 Windows 上，已配置环境的用户可以双击 `studio.cmd`，也可以运行 `.\scripts\install_studio_shortcut.ps1` 安装快捷方式。装有 x64 .NET 10 SDK 时，安装脚本会一并构建独立的 WebView2 窗口。其他环境可以在浏览器中运行。首次启动后在数据中心更新市场。名录、日线、笔记和个人仓位各自保存在本机，仓库不分发预装行情。

在「三地计划」核对当地开盘日、价格带、失效条件、行业上限和模拟资金占用。在「信息追踪」与「行业观察」查阅公告和外部证据，在「计划复盘」跟踪保存后的真实行情。综合分只表示同市场排序。历史证据薄弱时，软件会缩小模拟额度或只展示观察项。

「行情中心」可联动自选、分时、日周月 K 线、F10 财报、多股同屏和历史公告。「复核日历」把三地首版计划的开盘、复核和到期时间排在一起，还能定位待核价的批次。数据中心可选收盘后的前台每日更新及全名录新闻补查。三地计划里的「随身简报」支持临时扫码阅读，手机上可对照双周期名次、查财报和公告日期、查看排名复算。另可保存离线 PDF。可选本机模型帮助挑选需要核实的证据，仓位仍受固定风险规则约束。

「历史验证」将近期信号、跨年代样本、双周期组合和换手检验分开展示。早期指数历史与可交易个股历史各有起点，研究结果对退市证券缺价、成本和起始日期敏感。

「计划复盘 → 逐日复盘」从盘前首版逐日跟踪候选等额、区间内等额和模拟资金，分开显示跳空与开盘后的表现。可以切换往返成本、核对除权线索，并导出各收盘日的估值。

[安装、隐私与数据覆盖](docs/studio.md) · [验证方法与局限](docs/studio_validation.md) · [历史档案、复现命令与实测](docs/studio_history.md)

### 界面预览

![知衡投研行情中心，使用合成行情与公告进行离线测试](docs/images/studio-market.png)

行情中心用左侧列表切换股票，右侧同步展示分时或 K 线、技术指标和公告。图中的三个市场使用同一组合成价格序列。

![知衡投研个股对比，使用离线测试数据](docs/images/studio-comparison.png)

图中价格、企业与指数均由离线测试生成。桌面端可在同一市场对比四只股票，切换 5、20、63、126 或 252 个交易日，核对公告、财报、风险和计划变化。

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

如果已有独立的 Python 环境，可以用 `python -m pip install -e ".[dev,studio]"` 安装离线示例和测试所需的依赖。要运行下面的 A 股研究流程，再安装 `python -m pip install akshare`。

若 Windows 提示无权访问 pytest 默认临时目录，可在 PowerShell 中为本次测试指定一个全新的临时目录。pytest 会清空指定目录，请勿指向已有数据。

```powershell
python -m pytest -q --basetemp "$env:TEMP/quant-$(New-Guid)"
```

[离线示例](examples/offline_portfolio.py)用固定随机种子生成 30 只虚拟股票的价格和成交量。前 60 个工作日用于计算滚动指标，随后 60 个日期用于比较股票池平均收益、前 20 名等权和按信号配权。程序打印累计收益和最大回撤，不读取账户或写入实验目录。

## 运行 A 股组合研究

[默认日线实验](configs/portfolio/cn_csi300_daily_expanded_ppo.yaml)按历史生效日选取沪深 300 成分股。训练期为 2018–2023 年，验证期为 2024 年，测试期从 2025 年首个交易日到 2026 年 8 月 19 日。LightGBM 负责排序，PPO 每 20 个交易日对前 40 只候选股的等权配置做小幅调整。

```bash
python scripts/prepare_csi300_history.py
python scripts/train_portfolio_agent.py
python scripts/audit_portfolio_run.py
```

第一步需要联网，下载多年的日线、历史名单和两条指数，耗时较长。中断后可以重跑，已缓存的文件会复用。后两步只读取本地文件。若只比较基线，可以在准备数据后运行 `python scripts/train_portfolio_agent.py --baselines-only`。历史截断示例见[回测与复核说明](docs/backtest_integrity.md)。

| 想查看的结果 | 本地产物 |
| --- | --- |
| 每日成分报价覆盖与未识别的公司行动 | `data/csi300_history/coverage.csv`、`manifest.json` |
| 评分窗口、训练标签、实际日期和成分数量 | `artifacts/portfolio/cn/<实验名>/workflow_metadata.json` |
| 两条指数、等权、按信号配权和关闭 PPO 调权的对照 | `baseline_summary.json`、`baseline_returns.csv` |
| PPO 的验证和测试表现 | `rl_summary.json`、`rl_test_returns.csv`、`validation_checkpoints.json` |
| 逐日重放和 PPO 相对零残差的累计收益差 | `replay_audit.json` |

### 解读结果

- 当日收盘后排名，下一交易日开盘模拟成交。用 `momentum_20_equal` 和 `equal_weight` 比较 20 日涨幅与模型评分两种选股方法。比较 PPO 的贡献时看同一成交环境下的 `zero_residual`，它保留候选池、调仓周期与现金偏好。
- 主基准为沪深 300 全收益指数 H00300，另列价格指数 000300。指定基准缺失时停止。仅显式配置 `universe_mean` 的示例使用股票池平均收益。
- [历史名单](https://github.com/dongzhaohe321418-lab/csi300-spmo-index/tree/c85b24f1f6ed69e8b615ebbe42f7e66b29b4c830)来自社区重建。缺失报价、分红和成交假设仍会影响结果，详见[数据来源与局限](docs/backtest_integrity.md)。缺少 LightGBM 时使用规则评分，运行后请核对评分后端。
- 旧版下载示例与日常调仓配置仍使用静态样本。日常指令由模型评分和等权或 softmax 规则生成。旧实验的成交时点和股票池不同，比较时请重新运行。

## 找到对应的实验

| 任务 | 配置或说明 | 入口 |
| --- | --- | --- |
| 静态样本扩充 | [下载配置](configs/data/) | [expand_market_data.py](scripts/expand_market_data.py) |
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
