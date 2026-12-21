# 量化问题抽象与方法对照表

## 为什么要做问题抽象

同一个交易目标可以被不同学科重新表达。比如“选股”可以是监督学习排序问题，也可以是组合优化问题，还可以是 RL 中的 action selection 问题。抽象方式决定了数据、损失函数、评价指标和工程架构。

下面的表把量化任务拆成更底层的问题类型，帮助判断应该用传统方法、机器学习、优化还是强化学习。

## 核心问题类型

| 抽象问题 | 典型量化任务 | 输入 | 输出 | 常用方法 | 主要评价 |
| --- | --- | --- | --- | --- | --- |
| 时间序列预测 | 指数择时、收益预测、波动率预测 | 历史价格、成交量、宏观变量 | 下一期收益/方向/波动 | ARIMA、GARCH、HMM、LSTM、Transformer | MSE、方向准确率、样本外收益 |
| 横截面排序 | 多因子选股、alpha 打分 | 股票特征面板 | 股票 rank/score | 线性模型、LightGBM、XGBoost、RankNet | IC、rank IC、分层收益 |
| 组合优化 | 资产配置、行业中性组合 | 预期收益、协方差、约束 | 权重向量 | Markowitz、risk parity、凸优化、Black-Litterman | Sharpe、回撤、tracking error |
| 序列决策 | 调仓、择时、执行、做市 | 市场状态、持仓、现金 | 动作或目标仓位 | DP、随机控制、RL | 累计 reward、收益回撤比、成本 |
| 多主体博弈 | 做市、市场冲击、多策略协作 | 多 agent 状态和动作 | 多 agent 策略 | MARL、stochastic games、agent-based simulation | 系统收益、稳定性、库存风险 |
| 异常检测 | 暴雷预警、数据异常、极端风险 | 价格、财务、公告、交易行为 | 异常分数 | Isolation Forest、autoencoder、规则引擎 | precision/recall、风险拦截率 |
| 因果推断 | 事件研究、政策影响、基本面因子有效性 | 事件、处理组、对照组 | 因果效应估计 | DID、event study、matching | 显著性、稳健性 |
| 最优控制 | 执行、对冲、库存控制 | 状态变量和动力学假设 | 控制轨迹 | HJB、MPC、Almgren-Chriss、RL | 实现成本、风险、tracking error |

## 任务到方法的选择

### 1. 如果目标是“预测”

优先考虑监督学习和统计模型。

适合：

- 预测收益率。
- 预测波动率。
- 预测涨跌概率。
- 预测股票横截面排序。

推荐方法：

- 因子回归。
- LightGBM / XGBoost。
- regularized linear models。
- 时间序列模型。
- rank loss。

不建议一开始就用 RL。预测问题的标签清楚，监督学习更简单、更稳定、更容易诊断。

### 2. 如果目标是“把信号变成组合”

优先考虑组合优化和规则 baseline。

适合：

- top-k 选股。
- 行业中性。
- 单票权重上限。
- 风格暴露约束。
- 风险预算。

推荐方法：

- score 加权。
- top-k 等权。
- mean-variance。
- risk parity。
- convex optimization。

RL 可以作为后续对照，但必须先有强 baseline。

### 3. 如果目标是“动态调仓”

可以考虑 RL。

适合：

- 动态权重分配。
- 成本敏感调仓。
- 仓位和现金管理。
- regime-aware 策略切换。

RL 的关键是 environment：

- state 必须包含持仓和现金。
- reward 必须扣成本。
- action 必须符合可交易约束。
- test 必须是严格样本外。

### 4. 如果目标是“降低交易成本”

传统方法和 RL 都值得比较。

强 baseline：

- TWAP。
- VWAP。
- POV。
- Almgren-Chriss。

RL 适合：

- 订单簿状态复杂。
- 成交概率和冲击函数难以显式建模。
- 需要根据实时状态动态调整执行速度。

### 5. 如果目标是“多个策略或资产协同”

可以考虑 MARL，但不要太早上复杂架构。

适合：

- 多策略资金分配。
- 多行业 agent。
- 多资产局部 agent + 全局协调器。
- 做市和交易对手建模。

先做：

- 单 agent baseline。
- ensemble baseline。
- equal weight / score weight baseline。
- agent 之间相关性和贡献分析。

再做：

- centralized training, decentralized execution。
- diversity penalty。
- shared critic。
- hierarchical agent。

## 评价指标对照

| 任务 | 不能只看 | 应该同时看 |
| --- | --- | --- |
| alpha 预测 | accuracy | IC、rank IC、分层收益、换手后收益 |
| 组合构建 | 年化收益 | Sharpe、回撤、行业暴露、换手、容量 |
| RL 调仓 | episode reward | 样本外收益、成本、回撤、换手、策略稳定性 |
| 执行 | 平均成交价 | implementation shortfall、成交率、冲击、风险 |
| 做市 | spread 收入 | 库存风险、逆向选择、尾部亏损 |
| 风控 | VaR 单点 | CVaR、压力测试、回撤持续时间 |
| 回测 | 累计收益曲线 | benchmark、统计显著性、交易成本、容量 |

## 方法选择建议

### 项目早期

优先建立：

- 数据下载和清洗。
- feature set。
- rule-based baseline。
- LightGBM alpha baseline。
- top-k / score-weight portfolio baseline。
- 标准评估报告。

这能给后续 RL 提供地基。

### 项目中期

引入：

- 组合优化。
- 风险约束。
- A 股交易约束。
- walk-forward。
- transaction cost analysis。

此时 RL 才有公平比较对象。

### 项目后期

再研究：

- PPO/SAC/TD3 组合权重控制。
- MARL 多策略协调。
- RL execution。
- 模拟交易和 mock/live execution。

## 当前项目的实现映射

| 研究问题 | 当前实现 | 下一步 |
| --- | --- | --- |
| 规则策略 baseline | `src/rl_quant_trading/rule_based` | 增加 momentum、mean reversion、breakout、pairs trading |
| 单资产 RL | `src/rl_quant_trading/rl` | 增加评估报告和更短 smoke-test 配置 |
| 组合 RL | `src/rl_quant_trading/portfolio` | reward 风险惩罚、换手约束、A 股交易规则 |
| 数据与特征 | `src/rl_quant_trading/common/data.py` | 加 point-in-time、停牌/涨跌停、行业和市值数据 |
| 执行适配 | `src/rl_quant_trading/execution` | 从 mock order 扩展到成交模拟 |
| 研究环境 | `environment.yml` | 固定版本并加入实验复现记录 |

## 实验设计模板

每个策略实验至少记录：

```text
experiment_name:
  market:
  universe:
  data_range:
  train_range:
  valid_range:
  test_range:
  feature_set:
  model:
  action_space:
  reward:
  transaction_cost:
  benchmark:
  baselines:
  metrics:
  known_limitations:
```

## 判断 RL 是否值得用的检查表

如果答案大多是“是”，RL 才值得投入：

- 动作会影响未来状态吗？
- 成本和约束对结果很重要吗？
- 目标不是单期预测，而是多期累计效用吗？
- 传统监督学习难以直接优化最终目标吗？
- 有足够真实的模拟环境吗？
- 有强 baseline 可以比较吗？
- 有严格样本外和 walk-forward 验证吗？

如果答案大多是“否”，先用监督学习、优化或规则方法。

## 参考资料

- Markowitz, H. [Portfolio Selection](https://finance.martinsewell.com/capm/Markowitz1952.pdf), 1952.
- Almgren, R. and Chriss, N. [Optimal Execution of Portfolio Transactions](https://www.smallake.kr/wp-content/uploads/2016/03/optliq.pdf), 2000.
- Avellaneda, M. and Stoikov, S. [High-frequency Trading in a Limit Order Book](https://math.nyu.edu/inmemoriam/avellaneda/HighFrequencyTrading.pdf), 2008.
- Nevmyvaka, Y., Feng, Y. and Kearns, M. [Reinforcement Learning for Optimized Trade Execution](https://www.cis.upenn.edu/~mkearns/papers/rlexec.pdf), 2006.
- Jiang, Z., Xu, D. and Liang, J. [A Deep Reinforcement Learning Framework for the Financial Portfolio Management Problem](https://arxiv.org/abs/1706.10059), 2017.
- Lee, J. et al. [MAPS: Multi-Agent Reinforcement Learning-based Portfolio Management System](https://arxiv.org/abs/2007.05402), 2020.
- Yang, X. et al. [Qlib: An AI-oriented Quantitative Investment Platform](https://arxiv.org/abs/2009.11189), 2020.
