# 量化与股票交易中的经典问题

## 总览

量化交易不是一个单一问题，而是一组问题链：

```text
数据 -> 特征 -> 预测/打分 -> 组合构建 -> 风险控制 -> 交易执行 -> 绩效评估 -> 迭代
```

每一环都可以单独成为研究课题。强化学习只适合其中一部分，尤其是带路径依赖和交易成本的连续决策任务；传统统计、优化和监督学习仍然是大多数环节的基础。

## 1. 数据工程与可交易股票池

### 要解决什么任务

- 收集价格、成交量、财务、基本面、宏观、行业、新闻、公告、订单簿等数据。
- 修复复权、停牌、退市、缺失值、异常值。
- 构建真实可交易 universe。
- 防止 survivorship bias 和 look-ahead bias。

### 抽象成什么问题

- 数据清洗。
- 时间序列对齐。
- 样本选择偏差控制。
- 可观测信息集建模。

### 主要方法

- 前复权/后复权价格处理。
- point-in-time 数据库。
- 股票池过滤：流动性、市值、上市天数、停牌、涨跌停。
- 数据版本管理和实验日志。

### 为什么重要

多数策略失败不是因为模型不高级，而是数据定义不严谨。对 A 股尤其要处理停牌、涨跌停、ST、退市、T+1、申万行业变更、指数成分历史变化。

## 2. Alpha 预测与横截面排序

### 要解决什么任务

预测哪些股票未来更可能跑赢其他股票。输出可以是：

- 未来收益率。
- 涨跌方向。
- 横截面 rank。
- alpha score。

### 抽象成什么问题

- 回归。
- 分类。
- 排序学习。
- 时间序列预测。
- 表格数据监督学习。

### 主要方法

- 线性回归、Ridge、Lasso、Elastic Net。
- Fama-French 风格因子和 Barra 风险模型。
- LightGBM、XGBoost、随机森林。
- 神经网络、Temporal CNN、RNN、Transformer。
- 信息系数 IC、rank IC、分层回测。

### 常见风险

- 预测目标和交易目标不一致。
- 训练集里混入未来信息。
- 特征归一化跨越未来。
- 只看 IC，不看换手和容量。

## 3. 择时与仓位管理

### 要解决什么任务

决定什么时候增加或减少市场暴露，例如：

- 满仓、半仓、空仓。
- 指数择时。
- 风险开关。
- 波动率目标。

### 抽象成什么问题

- 二分类或多分类。
- 状态识别。
- 隐变量 regime detection。
- 序列控制。

### 主要方法

- 技术指标和趋势跟踪。
- 宏观变量和估值指标。
- HMM、Markov switching。
- 波动率目标策略。
- 风险平价动态调整。
- RL 仓位控制。

### 难点

择时信号通常样本少、噪声大、容易过拟合。很多择时模型在回测中看起来有效，但在样本外无法稳定提升收益回撤比。

## 4. 组合构建

### 要解决什么任务

把 alpha 信号转成真实持仓：

- 买哪些股票。
- 每只股票买多少。
- 如何控制行业、市值、风格、单票风险。
- 如何平衡收益、风险和换手。

### 抽象成什么问题

- 约束优化。
- 均值-方差优化。
- 多目标优化。
- 在线凸优化。
- 序列决策。

### 主要方法

- Markowitz 均值-方差优化。
- 最小方差组合。
- 最大 Sharpe 组合。
- 风险平价。
- Black-Litterman。
- 因子中性优化。
- top-k 等权或 score 加权。
- 强化学习权重分配。

### 核心指标

- 年化收益。
- 年化波动。
- Sharpe。
- 最大回撤。
- 换手率。
- 信息比率。
- 相对 benchmark 的 tracking error。

## 5. 风险建模与风险控制

### 要解决什么任务

控制“看不见但会杀死策略”的东西：

- 市场 beta。
- 行业暴露。
- 风格暴露。
- 单票集中度。
- 波动率。
- 回撤。
- 尾部风险。
- 流动性风险。

### 抽象成什么问题

- 协方差估计。
- 风险分解。
- 约束优化。
- 极值风险建模。
- 鲁棒优化。

### 主要方法

- 历史协方差、EWMA、Ledoit-Wolf shrinkage。
- ARCH/GARCH 波动率模型。
- VaR、CVaR、Expected Shortfall。
- 因子风险模型。
- 压力测试。
- 回撤控制和波动率目标。

### 重要提醒

风险模型不是为了让收益最大，而是为了让策略活得够久。尤其是 RL 策略，如果 reward 中没有风险约束，很容易学出高杠杆、高换手、高尾部风险的策略。

## 6. 统计套利与相对价值

### 要解决什么任务

寻找价格关系暂时偏离的资产，并赌其回归：

- 配对交易。
- 协整组合。
- 行业中性多空。
- ETF 和成分股套利。

### 抽象成什么问题

- 相似性匹配。
- 均值回复建模。
- 协整检验。
- spread 状态控制。

### 主要方法

- 距离法 pairs trading。
- Engle-Granger 协整。
- Kalman filter 动态 hedge ratio。
- z-score 入场出场。
- Ornstein-Uhlenbeck 过程。

### 风险

历史相关不代表未来会回归。交易成本、借券成本、拥挤交易、基本面断裂都会破坏策略。

## 7. 交易执行

### 要解决什么任务

给定一个目标交易量，如何拆单以降低成本：

- 什么时候交易。
- 每次交易多少。
- 用市价单还是限价单。
- 如何处理成交概率、冲击成本和价格风险。

### 抽象成什么问题

- 最优控制。
- 动态规划。
- 随机控制。
- 强化学习。

### 主要方法

- TWAP。
- VWAP。
- POV。
- Almgren-Chriss 最优执行。
- 订单簿模型。
- RL execution agent。

### 为什么 RL 适合

执行是典型的序列决策。早交易会暴露冲击成本，晚交易会暴露价格风险；限价单有未成交风险，市价单有冲击成本。RL 可以在模拟环境中学习这些 trade-off。

## 8. 做市与高频交易

### 要解决什么任务

同时挂买卖盘，赚取 spread，同时控制库存和逆向选择风险。

### 抽象成什么问题

- 随机控制。
- market microstructure。
- 部分可观测决策。
- 多主体博弈。

### 主要方法

- Avellaneda-Stoikov 做市模型。
- 库存惩罚模型。
- 订单到达强度建模。
- LOB 特征学习。
- RL / MARL 做市 agent。

### 难点

高频做市高度依赖真实订单簿、排队位置、撮合规则和延迟。没有真实模拟器，RL 很容易学出不可执行策略。

## 9. 衍生品定价与对冲

### 要解决什么任务

- 期权定价。
- Greeks 对冲。
- 波动率曲面建模。
- 动态 delta hedging。

### 抽象成什么问题

- 随机微分方程。
- 偏微分方程。
- 蒙特卡洛模拟。
- 函数逼近。
- 序列对冲控制。

### 主要方法

- Black-Scholes-Merton。
- 二叉树/三叉树。
- Monte Carlo。
- Heston 等随机波动率模型。
- local volatility。
- deep hedging / RL hedging。

### 与股票量化的关系

股票策略主要关注 alpha、组合和执行；衍生品更关注风险中性定价、波动率和动态对冲。但两者共享风险建模、执行和组合管理问题。

## 10. 绩效评估与回测

### 要解决什么任务

判断策略到底有没有价值：

- 是否真的有 alpha。
- 是否只是数据挖掘。
- 是否能覆盖成本。
- 是否能承受极端行情。
- 是否有足够容量。

### 抽象成什么问题

- 统计检验。
- 样本外验证。
- 置信区间估计。
- 因果和反事实分析。

### 主要方法

- train/valid/test 时间切分。
- walk-forward analysis。
- bootstrap。
- permutation test。
- transaction cost analysis。
- drawdown analysis。
- 因子归因。
- benchmark 对比。

### 必看指标

不要只看累计收益。至少要同时看：

- 年化收益。
- 年化波动。
- Sharpe / Sortino。
- 最大回撤。
- Calmar。
- 换手率。
- 胜率和盈亏比。
- benchmark excess return。
- 信息比率。
- 容量和成交占比。

## 参考文献

- Markowitz, H. [Portfolio Selection](https://finance.martinsewell.com/capm/Markowitz1952.pdf), Journal of Finance, 1952.
- Fama, E. and French, K. [Common Risk Factors in the Returns on Stocks and Bonds](https://www.bauer.uh.edu/rsusmel/phd/Fama-French_JFE93.pdf), Journal of Financial Economics, 1993.
- Engle, R. [Autoregressive Conditional Heteroscedasticity with Estimates of the Variance of United Kingdom Inflation](https://www.econ.uiuc.edu/~econ536/Papers/engle82.pdf), Econometrica, 1982.
- Bollerslev, T. [Generalized Autoregressive Conditional Heteroskedasticity](https://public.econ.duke.edu/~boller/Published_Papers/joe_86.pdf), Journal of Econometrics, 1986.
- Black, F. and Scholes, M. [The Pricing of Options and Corporate Liabilities](https://www.sfu.ca/~kkasa/BlackScholes_73.pdf), Journal of Political Economy, 1973.
- Almgren, R. and Chriss, N. [Optimal Execution of Portfolio Transactions](https://www.smallake.kr/wp-content/uploads/2016/03/optliq.pdf), 2000.
- Avellaneda, M. and Stoikov, S. [High-frequency Trading in a Limit Order Book](https://math.nyu.edu/inmemoriam/avellaneda/HighFrequencyTrading.pdf), Quantitative Finance, 2008.
- Gatev, E., Goetzmann, W. and Rouwenhorst, K. [Pairs Trading: Performance of a Relative-Value Arbitrage Rule](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=141615), Review of Financial Studies, 2006.
- Yang, X. et al. [Qlib: An AI-oriented Quantitative Investment Platform](https://arxiv.org/abs/2009.11189), arXiv 2020.
