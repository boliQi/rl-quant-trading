# Quant Research Notes

本目录用于沉淀项目的研究背景、任务抽象和实现路线。当前重点是回答两个问题：

1. 强化学习和多智能体强化学习在量化交易中到底解决什么问题。
2. 量化和股票交易里有哪些经典问题，它们可以抽象成什么机器学习、优化或控制问题。

## 文件结构

- [rl_marl_in_quant.md](./rl_marl_in_quant.md): 强化学习与多智能体强化学习在量化交易中的问题定义、历史方法、优势和风险。
- [classic_quant_tasks.md](./classic_quant_tasks.md): 量化交易经典任务地图，包括选股、择时、组合、风控、执行、做市、衍生品等。
- [problem_abstraction_method_map.md](./problem_abstraction_method_map.md): 把具体交易任务抽象成预测、优化、控制、博弈和因果问题，并给出常用方法。

## 与当前项目的关系

当前代码库已经覆盖了三个方向：

- `rule_based`: 传统人工策略和规则回测。
- `portfolio`: A 股多资产组合研究主线，包括 alpha 特征、组合 baseline、LightGBM 打分、PPO 组合环境。
- `rl`: legacy 单资产强化学习 starter。

这些研究笔记的作用不是替代代码，而是帮助决定下一步代码应该往哪里长。短期最值得做的是：

- 把传统策略做成可比较的 baseline，而不是只保留一个 SMA crossover。
- 把组合研究中的 RL reward、交易成本、换手约束、风险约束做成可配置实验。
- 把 A 股特有约束抽象清楚，例如 T+1、涨跌停、最小交易单位、停牌、流动性过滤。
- 把每个实验的评价指标固定下来，避免只看收益率。

## 阅读顺序

建议先读：

1. [classic_quant_tasks.md](./classic_quant_tasks.md)
2. [problem_abstraction_method_map.md](./problem_abstraction_method_map.md)
3. [rl_marl_in_quant.md](./rl_marl_in_quant.md)

这样顺序更自然：先知道量化里有哪些问题，再理解它们怎么抽象，最后判断 RL/MARL 应该用在哪些地方。

## 免责声明

这些文档仅用于研究和工程设计，不构成投资建议。量化策略必须经过严格的数据清洗、样本外验证、交易成本建模、容量分析和风险审查后，才有讨论真实交易的基础。
