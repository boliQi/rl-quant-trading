# A 股组合回测与复核

默认实验的问题是，在相同选股信号、资金和交易约束下，PPO 调权给组合带来了多大变化。判断这一点时，先看 `ppo_minus_zero_residual`。例如差值 0.001 表示整个测试期相差 0.1 个百分点。再比较回撤、换手和持仓缺报价的天数。

## 运行方式

在仓库根目录使用 [README](../README.md) 中的研究环境。

```bash
python scripts/prepare_csi300_history.py
python scripts/train_portfolio_agent.py
python scripts/audit_portfolio_run.py
```

- 准备脚本支持断点续传，原始缓存保存在 `data/csi300_history/raw/`。主行情源不可用时可加 `--use-cached-blocks`，只复用已有的主源行情块，缺失股票仍可能联网访问备用源。缺整段必要历史时会报错。
- 快速检查可运行 `python scripts/train_portfolio_agent.py --baselines-only --as-of 2025-06-30`。日期按交易所当地日末处理，带时分秒的参数按具体时刻处理。例行研究默认截至测试期末。显式截断会写到独立目录，截断后各必需区间至少要有两根行情。
- 文件都保存在本地。只加载自己训练或确认可信的模型。重新下载上游修订过的数据、调整依赖或改变计算设备都可能使结果变化。请保留复现实验所需的缓存和配置。

## 数据是如何进入回测的

[默认配置](../configs/portfolio/cn_csi300_daily_expanded_ppo.yaml)使用 2018-01-02 至 2026-08-19 的日线。该区间是当前数据快照的范围。延长研究前需要更新成分记录、行情、两条指数和覆盖截止日。

| 文件 | 含义和约束 |
| --- | --- |
| `members.csv` | 来自[固定版本的社区历史成分重建](https://github.com/dongzhaohe321418-lab/csi300-spmo-index/tree/c85b24f1f6ed69e8b615ebbe42f7e66b29b4c830)。生效日计入，退出日不计入。检查区间重叠、再次纳入和每日 300 只成员。 |
| `daily.csv` | 腾讯不复权日线，缺失时按股票使用 AkShare 备用源。601989 的备用行情取自[历史数据镜像](https://github.com/AndyLongest/HistoricalIndexPrices/tree/bdb5c01084b314a94edfad155547d9373d0d8191)。指标用逐日串联的含分红价格，成交和估值用原始价格。保留部分入选前和退出后行情用于指标和持仓处理。 |
| `benchmark.csv` | 中证指数发布的[沪深 300 全收益指数](https://www.csindex.com.cn/csindex-home/perf/index-perf?indexCode=H00300&startDate=20180101&endDate=20260819)与[价格指数](https://www.csindex.com.cn/csindex-home/perf/index-perf?indexCode=000300&startDate=20180101&endDate=20260819)。[编制方案](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/000300_Index_Methodology_cn.pdf#page=7)说明了现金分红的处理。两条指数都按实际交易日取收盘值。缺值、重复或日历不一致会中止计算。 |
| `coverage.csv`、`manifest.json` | 逐日有有效报价的成分数量、备用源名单和未归类的公司行动。600485 在样本内剩余成分期[持续停牌](https://static.cninfo.com.cn/finalpage/2020-03-26/1207404084.PDF)，保留成员身份，不补造价格。 |

## 一个交易日如何推进

1. 当日收盘后，按当日成分和已知的成交额筛选候选股。评分和特征看不到次日成交价、次日是否有报价或未来收益。分数相同时按流动性、证券代码确定顺序。
2. LightGBM 标签为下一交易日开盘至收盘收益。次日停牌、报价跳过交易日或标签跨出拟合区间的记录不参与拟合。首个训练年度使用规则评分，其后各年度只用此前已实现的标签拟合。验证和测试共用训练期末冻结的评分模型。
3. 训练期为 2018–2023 年，2024 年用于挑选 PPO 检查点。2025 年起的测试从现金开始，首日产生信号，次日起记录收益。滚动实验若验证和测试使用完全相同的日期，则只记验证结果，其他重叠区间拒绝运行。
4. 每 20 个交易日按上一收盘的信号，在下一开盘按当时价格换算股数并模拟成交。先处理已有持仓的分红送转，再卖后买。新买入不能获得此前的隔夜收益。离开股票池的证券允许卖出。缺失报价时延用上次估值，禁止成交。期末按收盘价估值。
5. 等权、按评分配权、零残差与 PPO 共用成交逻辑。零残差把 PPO 动作设为零，保留原有的现金偏好。累计收益按扣费后的逐期净值变化复合计算，回撤包含初始现金，夏普比率使用零无风险收益和算术均值。训练奖励另含惩罚项，不能作为账户收益。

若数据包含 `return_20d`，还会生成 `momentum_20_equal`。它用过去 20 根行情的涨幅替换模型评分，按同样的候选数量等权买入。将它和 `equal_weight` 对比可以观察换选股方法的影响。将 `zero_residual` 和 PPO 对比可以观察调权的影响。

## 软件可读取的结果

输出目录为 `artifacts/portfolio/cn/cn_csi300_historical_next_open_20d/`。

- `workflow_metadata.json` 给出截止时间、数据范围、评分后端、每次拟合的最后标签时间、首次预测时间和验证选择信息。
- `baseline_returns.csv` 和 `rl_test_returns.csv` 通过 `signal_date` 和 `Date` 对齐信号与成交估值日。收益均为小数。后者含现金和持股合计的 `portfolio_value`、换手以及 `unpriced_holdings`。
- `replay_audit.json` 只在检查通过后生成。[复核入口](../src/rl_quant_trading/portfolio/audit.py)读取保存的评分、历史成员、指数和模型，重放各策略并核对逐日收益、换手、净值和指标。该检查验证运行结果的一致性，不能证明上游数据完全正确或策略有持续收益。

## 仍需留意的偏差

- 历史成分来自第三方重建，没有逐条对照原始调样公告。成分数量正确也可能有个别日期或代码错误。缺失报价可能由停牌或数据缺口导致。整体表格的行数覆盖率会受成分更替影响，实际成分报价覆盖请看 `coverage.csv`。
- 现金分红按除息日直接入账，送转按比例调整，未准确模拟到账延迟、分红税、配股认购、退市清算。未归类事件列在 `unclassified_actions`。成交额用收盘价乘成交量近似。日成交量仅用来识别无交易日，无法证明集合竞价一定可成交。
- 费率和整手按配置近似。涨跌幅按常规 10%、[创业板改革后](https://www.szse.cn/aboutus/trends/news/t20200821_580924.html)及[科创板](https://www.sse.com.cn/lawandrules/sselawsrules2025/stocks/exchange/c/c_20260424_10816482.shtml) 20% 近似，未逐日还原特别处理、新股、特殊复牌等例外。暂未模拟排队、市场冲击和额外滑点。
- 旧实验已查看过同一测试区间，当前结果属于历史复算。后续评估新增公告、新闻或模型的贡献时，应固定配置并另留未参与选择的时间段。
