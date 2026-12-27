# 从日线到跨年代检验

在「历史验证」里，**近期验证**解释近期的量价方法选择，**跨年代检验**给出多种样本和起点，**双周期组合**让两个周期共用初始资金，**换手检验**比较连续入选时的交易成本。它们与「计划复盘」保存的首版计划分开。先确认样本、资料截止日和持有期，再看收益和回撤。

## 一次本机复核

以下为 2026 年 12 月 27 日的研究快照。A 股价格截至 12 月 25 日，港股和美股截至 12 月 24 日。提供方可能修订数据。仓库只包含代码、测试、汇总结果和方法说明，原始材料及个人工作区留在本机。

### 先看能验证到哪一年

|市场|指数收盘背景|按历史成分选股的首个 5 日 / 63 日信号|补充样本|
|---|---|---|---|
|A 股|上证综指 1990-12-19 起|沪深 300 从 2007-01-04 / 2008-01-02 起|以最近收盘有成交的股票回看至 1997 / 1999 年，另做加入 337 只退市股的对照。中证 500 从 2011 / 2012 年起，中证 1000 从 2016 年起。|
|港股|恒生指数 1986-12-31 起|从 2016-01-04 起|近期有成交的股票回看到 2001 / 2002 年。早期年末名单叠加四只旧股可测 2002 / 2003 至 2014 年，和较新的档案分开。|
|美股|标普序列 1927-12-30 起|原档案从 1997-01-02 起，增强档案从 1996-01-02 / 1997-01-02 起|历史成员收盘价从 1970 年起单独检验。按现有成交股回看到 1987 / 1988 年，存在幸存者偏差。|

- 「指数背景」只看收盘变化和独立指数规则。[标普 500](https://www.spglobal.com/spdji/en/indices/equity/sp-500/) 推出前的数值属于回溯历史。早期报表、可交易开盘价和当年的完整证券名录无法由指数收盘点位推断。
- 「历史收盘」按 [sp500-data](https://github.com/Johnbrick123/sp500-data) 的证券标识与成员区间读取，剔除沿用前价的补丁及无成交记录。该次覆盖 7,196,430 个应有成分股日中的 7,193,280 个。以信号后下一次收盘为入场假设，检查 5 日和 63 日后收盘。14,362 和 14,304 个窗口彼此重叠，不连乘也不将它们折算为年化。
- 「标普增强档案」额外核对 [FINSABER](https://huggingface.co/datasets/finsaber-team/FINSABER-reproduce) 和 WIKI 的历史开高低收及成交量。核对同一成员区间内的连续日收益，要求至少 60 对，相关性和偏差均通过检查才接受整段替代。即使拿到收盘价，也不把它填成开盘价。合计 963 个证券标识，较原生开高低收多核对 145,314 个成分股日。该分组无独立财报比较。
- 「早期名单」使用[恒生指数变更记录](https://zh.wikipedia.org/wiki/恒生指數#歷來變動)中的增删事实、[旧股档案](https://www.optiontradingtips.com/resources/historical-data/hang-seng.html)和[独立成分历史](https://github.com/AndyLongest/HistoricalIndexPrices)互相核对。按上一年末还原名单固定次年的候选范围，年中调仓变化未还原。缺失四只旧股时和补齐后分别测算。覆盖数受旧证券、代码重用、拆分与现金结算影响。
- 港股较新的历史成分样本只从 2023-08-01 起有独立名单分母。该部分 838 个交易日的覆盖中位数约 97.6%，更早 1,864 个交易日不计算这一比例。A 股早期补充样本还缺部分退市证券。各市场现有成交股回看均保留今天仍在交易这一选择偏差。

### 量价方法的实测

下表固定展示树模型融合，避免按每个市场事后挑最好的一行。按交易日错开 5 个或 63 个起始点，方法、持有指数和压力结果均列各组年化中位数。最深回撤是各起始组中最差的一组。首组日期为首个信号至其最后一个完整持有期，其他组存在日期差。各组共享大量交易日。

|历史成分|周期|首组区间|融合年化|持有价格指数|压力年化|最深回撤|
|---|---:|---|---:|---:|---:|---:|
|沪深 300|5|2007-01-04 至 2026-12-25|3.77%|3.13%|−5.59%|−76.14%|
|沪深 300|63|2008-01-02 至 2026-12-07|5.56%|−0.66%|4.76%|−79.93%|
|恒生指数|5|2016-01-04 至 2026-12-23|−14.30%|0.65%|−22.32%|−89.43%|
|恒生指数|63|2016-01-04 至 2026-10-07|8.83%|1.62%|7.99%|−55.08%|
|标普 500 增强|5|1996-01-02 至 2026-12-23|0.70%|8.32%|−13.03%|−67.00%|
|标普 500 增强|63|1997-01-02 至 2026-10-21|6.58%|7.90%|3.69%|−61.34%|

**更换历史档案会改变结论。** 标普 63 日原档案的报价覆盖中位数为 73.6%，融合年化 7.98%。使用增强档案后，覆盖中位数为 97.4%，融合年化 6.58%。相同口径持有指数的中位数为 7.90%。增强档案仍有 1,406 个交易日的覆盖低于 80%。

「样本对照」同时给出各自起点分布和两个**首组**的同日比较。A 股选择「现有成交股回看」或「另加退市股」，港股选择早期两组，美股选择历史成分或增强档案。软件核对交易日和基准，取首个共同收盘净值为 1，保留各组原有的持仓与换仓日，可查看回撤与导出逐日净值。以 A 股 63 日融合首组为例，1999-06-10 至 2026-12-21 加入退市股后年化从 6.33% 变为 4.51%，最大回撤从 −63.45% 变为 −74.52%。两组换仓日期也有差异。

「自选区间」在单个样本中包含所选开始日的收益，从前一个有效估值点计算。两种比较都使用原始逐日净值，走势图上的采样点不参与计算。不足一年不年化，区间内的高点与恢复日期单独计算。

### 模型和成交假设

1. 每个信号日按截至当日的历史量价、流动性、可见成员和可用约束筛选。至少 20 只合格股票，过去 20 个指数交易日中至少 19 日有可区分的高低价。历史模型按年向前训练，树模型训练窗口最多回看三年，剔除测试年开始时尚未到期的标签。比较固定规则、20 日动量、65% 规则加 35% 树模型、滚动回归，并另看趋势和波动仓位控制。
2. 初始现金为 1。每期前十名等权预留，允许分数股。T 日收盘形成信号，T+1 开盘模拟进入，T+h 收盘模拟退出。额外检查只接受落入开盘观察带的标的。未能进入的名额保留现金。被阻止卖出时保留最近估值，直至可以成交。被占用的资金无法用于新买入。
3. 往返成本假设为 A 股 30、港股 45、美股 15 个基点，压力情景每轮再加 20 个基点，并将期末无法卖出的余额按零回收处理。正常估值和零回收之间可能相差很大。市价成交、滑点、冲击、税费、换股结算、分红及现金利息未完全建模。个股复权与价格指数的股息口径也可能不同。
4. A 股档案优先使用实际涨跌停和风险警示记录，缺少记录时用板块近似规则。港股交易单位和各地个人预算只在当前计划中约束。财报对照要求当时有效资料覆盖至少 70%，并只在相同合格日期比较。F10 中后来修订的数值、近期新闻、事后补录公告和本机模型判断均不反填历史信号。
5. 这些方法已经在多个市场和年份上试验过。即使按时间分割训练和测试，反复检查历史仍有选择偏差。判断真实可执行性请继续记录首次发布的计划与后续开盘条件。

### 两个周期共用资金

默认演示初始短期 35%、长期 65%，可按 5 个百分点切换。长期在同日优先，避免两侧重复开同一证券，不把短期和长期的回报直接相加。两侧独立滚动，未按固定比例在两侧之间搬移资金。混合组合有 5 × 63 个起始组合，纯短期和纯长期分别有 5 和 63 个。以下固定为「融合＋波动控制」，取近 60 个交易日的等权候选波动率，以 12% 年化波动为上限目标，不加杠杆。参数用于研究，未改动个人设置。

|历史样本|期间起点|组合年化中位数|压力年化中位数|回撤中位数|持有价格指数|高于指数的组数|
|---|---|---:|---:|---:|---:|---:|
|沪深 300|2008-01-02|5.08%|3.98%|−26.98%|−1.68%|315 / 315|
|恒生指数|2016-01-04|1.72%|0.91%|−35.35%|0.57%|256 / 315|
|标普 500 原档案|1997-01-02|4.37%|2.33%|−28.65%|8.01%|0 / 315|
|标普 500 增强|1997-01-02|2.85%|0.37%|−26.61%|8.01%|0 / 315|

组合在相同日历上比较到各市场最新收盘，故指数结果与只取完整持有期的表不同。315 个起始组合仅反映时间敏感性。对比不同方法时也要先看它们的起点，财报配对样本通常较短。

「换手检验」另用开盘到开盘的假设。T 收盘确定目标数量，T+1 开盘按可用现金成交，T+h+1 开盘再次调仓。对照全部重建和仅交易差额。无法卖出的旧仓在以后可交易的开盘重试。每年成交额按每日买卖总额除以上日净值后累加并折算，显示期末未售比例。美股增强样本的 5 日控波动组即使只调差额，期末未售比例中位数仍约 62.6%。大量旧证券缺最终结算，不能将保留估值当成可提取的现金。

### 退市后的资金去了哪里

在「换手检验 → 标普增强档案」中可展开收购清单和剩余未售证券，逐宗检查来源，并导出各起点结果。对照保留原始成交假设，只改变已核实收购的记账处理。以下固定使用融合、波动控制和差额调整，各列取全部错开起点的中位数。

|周期|收购处理|年化|压力年化|期末未售占净值|持有价格指数|
|---|---|---:|---:|---:|---:|
|5 日|保留末次估值|1.58%|−6.78%|62.62%|8.34%|
|5 日|完成后 5 日入账|1.88%|−5.23%|37.17%|8.34%|
|5 日|完成后 20 日入账|1.83%|−5.23%|37.30%|8.34%|
|63 日|保留末次估值|5.13%|2.62%|47.24%|8.01%|
|63 日|完成后 5 日入账|6.22%|4.91%|21.70%|8.01%|
|63 日|完成后 20 日入账|6.23%|4.90%|21.74%|8.01%|

5 日从 1996-01-02 起，63 日从 1997-01-02 起，均至 2026-12-24。依据 [SEC 披露示例](https://www.sec.gov/Archives/edgar/data/789019/000119312523255762/d537928d8k.htm)及[逐宗来源](../src/rl_quant_trading/studio/cash_exits.py)，为 35 宗固定现金收购核对历史证券标识、末笔报价日、近期成分资格及完成日。末次原始收盘价与每股对价偏差超过 3%、末次至入账间又出现报价等冲突一律跳过。参照末日复权与原价比还原份额，假设在完成日之后第 5 或第 20 个指数交易日收盘收到现金，随后才可动用。收购款不计卖出换手，未模拟税费、利息和券商实际到账差异。

清单按历史缺口事后整理，存在选择偏差。剩余未售证券包括资料不全或涉及其他对价的情形。压力列对期末未售按零回收处理。两种到账假设下仍有大量资金无法确认变现，不能仅凭年化变化认定策略能实盘复现。清单只参与持仓结算，不参与训练、选股或当日计划。

「双周期组合 → 候选订单去了哪里」使用同一份清单，但按组合自己的次日开盘买入、到期收盘卖出规则重跑。收购款回到原周期，包含尚未达到计划持有天数的被收购证券。纯短期和纯长期分别取各自的独立账户。混合账户两侧不调拨现金，改变初始配比只会改变组合收益及资金占比，不会改变各侧成交笔数。

|标普增强 · 短 35% 长 65%|组合年化|压力年化|最大回撤|期末未售|短期成交率|跑赢指数组数|
|---|---:|---:|---:|---:|---:|---:|
|保留末次估值|2.85%|0.37%|−26.61%|40.74%|66.61%|0 / 315|
|完成后 5 日入账|3.79%|2.30%|−27.16%|21.28%|80.06%|0 / 315|
|完成后 20 日入账|3.79%|2.31%|−27.17%|21.29%|79.98%|0 / 315|

区间为 1997-01-02 至 2026-12-24，融合加波动控制，持有价格指数年化 8.01%。年化、最大回撤和期末未售取各起点中位数。成交率按所有起点的总成交笔数除以总候选笔数。只统计有信号、目标仓位为正的候选，按开盘拦截、已持有、无空位、资金或风险额度不足、成交的顺序互斥计数。以 5 日入账为例，短期有 13.85% 无空位，5.81% 因长期已持有同股而跳过。各起点存在重复交易日期，这些笔数不能当成独立样本。

## 从新工作区构建

在仓库根目录操作，沿用[安装步骤](studio.md)。命令默认使用 `data/studio`。先核对提供方的访问和使用许可。按需要选市场和步骤，长历史、归档和逐股新闻均可能运行数小时。下载有本地进度。遇到限流应等待提供方恢复。尽量避免多个进程同时更新相同资料。准备全量历史前预留足够磁盘空间，固定财报包本身约 4.4 GB，另需历史、数据库和临时文件空间。

### 近期行情和长期价格

```powershell
python -m pip install -e ".[studio,archive]"
python -m rl_quant_trading.studio --refresh all
python -m rl_quant_trading.studio --refresh all --mode expand
python -m rl_quant_trading.studio.indices --market all --full
python -m rl_quant_trading.studio.history --market all --fetch --supplement --deepen --promote
python -m rl_quant_trading.studio --refresh all --mode cached
```

可把 `all` 改为 `cn`、`hk` 或 `us`。在 `history` 上加 `--limit 50` 可先检查少量个股。长历史进入 `data/studio/history/workspace.db`，通过当日收盘等核验后才补入近期库。首次下载后的名录、流动性和候选覆盖以实际日期为准。

### 财务与已披露材料

```powershell
python -m rl_quant_trading.studio.report_archive --market cn --since 1991-01-01 --skip-sparse
python -m rl_quant_trading.studio.report_archive --market us --since 2003-01-01 --skip-sparse
python -m rl_quant_trading.studio.financial_history --market all --fetch --since 1999
python -m rl_quant_trading.studio.financial_history --market hk --link-all-hk --since 2023
python -m rl_quant_trading.studio.archive_import --sources cn hk us form4 --fetch
python -m rl_quant_trading.studio.notice_history --market all --days 365 --retry-partial --fetch
python -m rl_quant_trading.studio.activity --periods 750
python -m rl_quant_trading.studio.disclosures --market cn --since 2004-06-25
python -m rl_quant_trading.studio.disclosures --market hk --since 2024-12-27
python -m rl_quant_trading.studio.disclosures --market us
```

- `report_archive` 的起点为季度第一天。`--skip-sparse` 可跳过超过一年、公司不足一百家的稀疏季度。F10 来自多期财务读数，可能包括今日可见的重述。历史验证另以当时可见性过滤。[Qlib 数据包](https://huggingface.co/datasets/joshuaxql/qlib_data)、[AlphaDojo](https://huggingface.co/datasets/AlphaDojo/dojo_fin_indicators) 和 [SEC 财报](https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets)分别保留来源。SEC 批量导入使用[固定版本镜像](https://huggingface.co/datasets/syncster-data/economic-data)。已有档案时可去掉 `archive_import` 的 `--fetch`，仅校验和导入。
- [东方财富公告](https://data.eastmoney.com/notices/)按日归档，支持指定 `--through YYYY-MM-DD`，一次最多 366 天。`--retry-partial` 配合 `--fetch` 重试截断日。去掉 `--fetch` 只更新本地检索索引。保留公告日、页面显示时间、实际取得时间。2026-07-01 至 2026-12-27 三地回补共返回 546,064 条，530,722 条通过代码和链接映射，共 13,865 个代码。各市场分别有 236,148、77,908、216,666 条证券与公告编号关联，同一公告可能涉及多家公司。日期齐备不保证提供方收录所有披露。
- F4 分别读取 [A 股两融](https://data.eastmoney.com/rzrq/detail/all.html)、[港股汇总淡仓](https://www.sfc.hk/en/Regulatory-functions/Market/Short-position-reporting/Aggregated-reportable-short-positions-of-specified-shares)、[FINRA 卖空成交](https://www.finra.org/finra-data/browse-catalog/short-sale-volume-data/daily-short-sale-volume-files)。期数可能受披露进度影响，缺少单一交易所时明确标注。卖空成交量不能还原未平仓数量。
- F7 另查[龙虎榜](https://data.eastmoney.com/stock/tradedetail.html)、[港股通持股](https://data.eastmoney.com/hsgtcg/StockStatistics.html?tab=3)、[SEC 内部人交易](https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets)。本次分别覆盖 5,226、472、5,189 个有记录的日期。港股通处理两渠道重复行，美股依申报日与 CIK 匹配，只取可识别的非衍生 P/S 交易。披露后检验从事件日后第二个交易日收盘起计，要求两端有成交。它描述历史分组差异，未扣模拟交易成本，不进入当日评分。

### 可选的退市股与独立历史样本

```powershell
python -m rl_quant_trading.studio.hk_early --archive data/studio/archives/hang-seng-ascii.zip --fetch
python -m rl_quant_trading.studio.close_archive --folder data/studio/archives/sp500 --fetch
```

第二条命令输出「本地档案」和本次版本的具体目录。将该**子目录**作为 `us_tape` 的 `--folder`。保留其中的三份原文件及校验清单。本机有 WIKI 第 1 版时，可在 `us_tape` 之前用 `python -m rl_quant_trading.studio.history --market us --wiki <本地ZIP>` 导入。增强档案至少需要 900 条有效证券序列。已有 FINSABER 文件时可用 `--saber <本地CSV>` 替代 `--fetch-saber`。

```powershell
python -m rl_quant_trading.studio.us_tape --folder <上一步输出的本地档案子目录> --fetch-saber
python -m rl_quant_trading.studio.gapfill --market cn --write
python -m rl_quant_trading.studio.gapfill --market hk --fetch --write
```

- A 股核对需要先导入 Qlib。港股默认核对四段已知集中缺口，可用 `--segments` 指定其他区间，详见命令的 `--help`。补缺仅接受有实际成交的记录，逐段检查缺口前后各三个交易日的价格、成交量与复权关系。去掉 `--write` 可仅核对。
- 如有[沪深退市股本地导出](https://baostock.com/mainContent?file=pythonAPI.md)，可运行 `python -m rl_quant_trading.studio.retired --folder <本地目录>`。目录包含 `retired.csv` 和对应的 `sh.600000.csv.gz` 格式文件。名录需含 `code,status,type,ipoDate,outDate`。日线列为 `date,code,open,high,low,close,volume,amount,adjustflag,tradestatus,isST`。使用后复权价与单独的原始成交额。加 `--listed` 则读取在市证券的 `early1` 与 `early3` 配对导出，两套文件另需 `pctChg`。
- 成分区间和历史价参考 [沪深 300 变更档案](https://github.com/dongzhaohe321418-lab/csi300-spmo-index)、[标普成分档案](https://github.com/fja05680/sp500)、[历史成分报价](https://github.com/AndyLongest/HistoricalIndexPrices) 和 [月度成分快照](https://github.com/yfiua/index-constituents)。不同来源可能存在证券标识、发布时间或调整差异。

### 重新发布研究

行情和各历史基准需在同一收盘日。补齐后先重算缓存，再跑月度复核、跨年代检验、共用本金组合和交易披露检验。以下命令按次序运行。可选档案缺失时，相应样本不会出现。

```powershell
python -m rl_quant_trading.studio --refresh all --mode cached
python -m rl_quant_trading.studio.replication --market all --offline
python -m rl_quant_trading.studio.history --market all --evaluate
python -m rl_quant_trading.studio.joint --market all
python -m rl_quant_trading.studio.event_study --market all
python -m rl_quant_trading.studio.notice_study --market all
```

命令完成后重新进入对应页面查看。可在「数据中心」选择前台每日更新，或按需使用 `--refresh all --mode scan` 补查全名录新闻。资料有时效，后续更新的新闻不会替代当期已冻结的个人计划或系统首版。
