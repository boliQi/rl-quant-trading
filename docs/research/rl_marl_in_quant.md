# 强化学习与多智能体强化学习在量化交易中的作用

## 一句话结论

强化学习在量化交易中主要解决的是“连续决策”问题，而不是单纯预测价格涨跌。它把交易看成一个带成本、约束、风险和延迟反馈的序列决策过程：今天的买卖会改变明天的仓位、风险暴露、现金、换手和未来收益。

多智能体强化学习进一步把问题扩展为“多个决策者同时学习和交互”的系统，例如多资产组合中每个资产一个 agent、多策略组合中每个策略一个 agent，或者研究市场里多个交易主体之间的竞争与协作。

## RL 在交易中想解决什么

传统机器学习常见做法是先预测，再交易：

1. 预测未来收益、方向、波动率或排序分数。
2. 把预测结果交给规则、优化器或人工组合构建逻辑。
3. 再单独处理成本、风险和交易执行。

强化学习试图把这些步骤合并成一个决策问题：

```text
state -> action -> reward -> next state
```

在交易里通常对应：

```text
市场状态/持仓/现金/风险暴露 -> 买卖/调仓/报价/执行量 -> 扣除成本后的收益或效用 -> 下一期市场与组合状态
```

它常用于以下任务：

| 任务 | RL 要解决的核心问题 | 常见 action |
| --- | --- | --- |
| 单资产交易 | 什么时候买、卖、持有 | `buy / sell / hold`、目标仓位 |
| 多资产组合 | 每期如何分配权重 | 权重向量、top-k 资产选择 |
| 最优执行 | 大单如何拆分以降低冲击成本 | 每个时间片交易量、限价/市价选择 |
| 做市 | 如何同时报 bid/ask 并控制库存 | 报价价差、挂单量、撤单 |
| 风险控制 | 什么时候降杠杆、止损、切换策略 | 风险预算、仓位上限、现金权重 |
| 组合策略调度 | 多个 alpha 或模型如何动态分配资金 | 策略权重、模型权重 |

## 以前主要用什么方法

### 1. 规则和技术指标

典型方法包括均线交叉、动量、反转、突破、RSI、布林带、止损止盈等。

优点是可解释、实现简单、方便回测。缺点是很容易过拟合参数，也很难统一处理复杂的仓位、成本、风险和多资产联动。

### 2. 统计套利和因子模型

常见方法包括多因子选股、横截面回归、Fama-French 风格风险因子、配对交易、协整、均值回归。

这类方法把问题拆成“预期收益估计”和“风险暴露控制”。它们比纯技术指标更系统，但通常仍然需要单独设计组合优化和交易执行。

### 3. 监督学习

常见目标是预测：

- 下一期收益率。
- 下一期涨跌方向。
- 股票横截面排序。
- 波动率或风险。
- alpha 分数。

模型包括线性模型、树模型、LightGBM/XGBoost、随机森林、神经网络、Transformer 等。监督学习擅长信号提取，但训练目标往往和最终交易目标不完全一致。预测准确率高不等于扣除成本后赚钱。

### 4. 随机控制和动态规划

最优执行、做市、资产配置和衍生品对冲常用随机控制、HJB、动态规划、模型预测控制等。经典例子包括 Almgren-Chriss 最优执行和 Avellaneda-Stoikov 做市模型。

这些方法数学结构清晰，但通常需要较强的市场假设，例如价格过程、成交强度、冲击函数、风险厌恶参数等。

## RL 的优势是什么

### 1. 目标更贴近交易本身

RL 可以直接优化交易后的目标，例如：

- 累计收益。
- Sharpe ratio 或风险调整收益。
- 最大回撤惩罚后的收益。
- 扣除交易成本和冲击成本后的 PnL。
- 带约束的效用函数。

这比“预测涨跌再手工转成交易规则”更接近真实目标。Moody 和 Saffell 的 Direct Reinforcement 思路就强调直接优化交易系统的效用，而不是单独预测价格。

### 2. 能处理路径依赖

交易不是独立样本分类问题。是否买入取决于当前是否已有仓位、现金是否足够、风险是否超标、最近是否刚刚换手、市场是否进入极端状态。

RL 的 state 可以包含：

- 历史价格和特征。
- 当前持仓和现金。
- 未实现收益。
- 成本和换手。
- 风险暴露。
- 市场状态或 regime。

因此它适合处理“动作会改变后续可行动空间”的问题。

### 3. 能把成本和约束放进环境

真实交易中的约束很麻烦：

- 手续费、滑点、冲击成本。
- A 股 T+1、涨跌停、停牌、lot size。
- 杠杆、保证金、卖空限制。
- 换手限制、行业暴露、单票上限。

RL 可以把这些写进 environment，让 agent 在同一套规则里学习，而不是训练后再外挂一堆修补逻辑。

### 4. 适合高维状态和非线性策略

深度 RL 可以利用神经网络从高维特征中学习策略，例如行情面板、订单簿、新闻情绪、基本面、技术指标、多周期特征等。

这也是 Jiang 等人在组合管理中引入 CNN/RNN/LSTM 策略网络、FinRL 提供多市场多算法环境、Qlib 支持 AI-driven quant workflow 的背景。

### 5. 适合执行和做市这类微观结构任务

最优执行和做市的反馈不是“明天股票涨不涨”，而是“我这一串订单造成了多少成本、成交了多少、库存风险如何变化”。Nevmyvaka、Feng 和 Kearns 早期就把 RL 用在 NASDAQ 毫秒级订单簿数据上的交易执行问题。

这类问题天然是 sequential control，RL 的形式比监督学习更贴合。

## MARL 解决什么额外问题

单智能体 RL 把整个交易系统看成一个 agent。MARL 则把系统拆成多个 agent，并显式建模它们之间的协作或竞争。

### 1. 多资产组合中的分工

一种做法是每个 agent 负责一个资产、一个行业或一个子组合。所有 agent 共同产生最终组合。MAPS 这类工作把每个 agent 看成独立投资者，通过鼓励多样性来提升组合分散度。

适合的问题：

- 大股票池中每只股票都有局部信息。
- 行业之间有不同 regime。
- 希望多个策略保持低相关性。

### 2. 多策略组合和资金分配

每个 agent 可以代表一个 alpha、一个策略或一个风格，例如动量、反转、低波、质量、价值。上层 meta-agent 或 centralized critic 负责协调资金分配。

抽象上类似：

```text
agent_i: 生成局部策略或建议
coordinator: 分配风险预算和最终权重
```

### 3. 市场参与者建模

真实市场本来就是多主体系统。做市商、机构投资者、散户、套利者、新闻交易者会互相影响。MARL 可以用于研究：

- 流动性如何产生。
- 策略拥挤如何发生。
- 多个交易 agent 是否会学出不稳定行为。
- 交易执行中的竞争和冲击。

### 4. 风险与收益的多目标协调

有些 agent 可以负责收益，有些 agent 负责风险、成本、流动性或风格暴露。这比把所有目标强行塞进一个 reward 标量更灵活。

## RL/MARL 的主要风险

### 1. 非平稳性

金融市场的数据分布会变：政策、利率、监管、市场结构、参与者、交易制度都会变化。RL 在历史环境中学到的策略可能在新 regime 下失效。

### 2. 数据泄漏和回测过拟合

RL 更容易过拟合，因为它反复和历史模拟环境互动。必须严格区分 train/valid/test，避免未来信息进入特征、归一化、股票池构建或调仓逻辑。

### 3. 模拟环境不真实

RL 学到的是环境中的最优策略。如果环境没有真实滑点、冲击成本、成交概率、涨跌停、停牌、订单排队，它可能学出无法交易的策略。

### 4. Reward 设计困难

只奖励收益会鼓励高换手、高杠杆、高尾部风险。只奖励 Sharpe 又可能导致训练不稳定。常见做法是把收益、风险、成本、回撤、换手、约束违规组合成 reward，但权重非常敏感。

### 5. 可解释性和稳定性较弱

传统因子模型至少能解释暴露和贡献；深度 RL 策略如果没有诊断工具，很难知道它为什么买、何时失效、是否只是学到了数据偏差。

## 对本项目的启发

当前项目可以把 RL 用在三个层次：

| 层次 | 当前代码位置 | 建议方向 |
| --- | --- | --- |
| 传统 baseline | `rule_based` | 增加动量、反转、突破、配对交易，作为 RL 对照组 |
| 组合 RL | `portfolio` | 把 reward、风险惩罚、换手惩罚、A 股约束做成配置项 |
| 执行模拟 | `execution` | 先扩展 mock adapter，再考虑 vn.py 或更真实的成交模拟 |

短期最实用的 RL 研究不是追求复杂算法，而是把 environment 做真实：

- 数据按时间切分。
- 成本、换手、lot size、涨跌停、停牌可配置。
- benchmark 和 baseline 固定。
- 输出每次实验的收益、回撤、Sharpe、换手、胜率、暴露。

## 关键参考

- Moody, J. and Saffell, M. [Learning to Trade via Direct Reinforcement](https://people.idsia.ch/~juergen/rnnaissance2003talks/MoodySaffellTNN01.pdf), IEEE Transactions on Neural Networks, 2001.
- Moody, J. et al. [Reinforcement Learning for Trading](https://papers.neurips.cc/paper/1551-reinforcement-learning-for-trading.pdf), NeurIPS.
- Nevmyvaka, Y., Feng, Y. and Kearns, M. [Reinforcement Learning for Optimized Trade Execution](https://www.cis.upenn.edu/~mkearns/papers/rlexec.pdf), ICML 2006.
- Jiang, Z., Xu, D. and Liang, J. [A Deep Reinforcement Learning Framework for the Financial Portfolio Management Problem](https://arxiv.org/abs/1706.10059), arXiv 2017.
- Liu, X.-Y. et al. [FinRL: A Deep Reinforcement Learning Library for Automated Stock Trading in Quantitative Finance](https://arxiv.org/abs/2011.09607), arXiv 2020.
- Liu, X.-Y. et al. [FinRL: Deep Reinforcement Learning Framework to Automate Trading in Quantitative Finance](https://arxiv.org/abs/2111.09395), ICAIF 2021.
- Lee, J. et al. [MAPS: Multi-Agent Reinforcement Learning-based Portfolio Management System](https://arxiv.org/abs/2007.05402), IJCAI 2020.
- Meng, T. and Khushi, M. [Reinforcement Learning in Financial Markets - a Survey](https://www.econstor.eu/bitstream/10419/183139/1/1032172355.pdf), 2018.
- Yang, X. et al. [Qlib: An AI-oriented Quantitative Investment Platform](https://arxiv.org/abs/2009.11189), arXiv 2020.
