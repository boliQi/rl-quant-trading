# 知衡投研使用手册

知衡投研是本机运行的收盘后研究工具。每个市场有独立的证券名录、基准、时区、货币和模拟预算。软件提供附带条件和来源的观察计划，帮助使用者逐项核对。所有数量均为研究测算，软件没有下单接口。

## 安装和启动

推荐 Python 3.11 和 Node.js 24。以下命令在仓库根目录、已激活的 Python 环境中运行。首次构建需要联网安装依赖。

```powershell
python -m pip install -e ".[studio]"
npm --prefix studio-ui ci
npm --prefix studio-ui run build
python -m rl_quant_trading.studio
```

- Windows 用户可以双击根目录的 `studio.cmd`。它会查找项目的 `.venv`、常见的 `quant` Conda 环境或系统的 `pythonw`。也可运行 `.\scripts\install_studio_shortcut.ps1` 安装「知衡投研」快捷方式。自定义环境可加 `-Pythonw (Join-Path $env:CONDA_PREFIX 'pythonw.exe')`。项目搬家后需要重建快捷方式。
- 在本机装有 x64 .NET 10 SDK 和桌面运行时的情况下，快捷方式安装脚本按锁文件还原 [WebView2 SDK](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4443.33)，将 Windows 独立窗口构建到 `build/windows`。需要可用的 WebView2 运行时。可用 `-SkipNativeBuild` 跳过编译，已有的可执行文件仍然有效。更新窗口代码时，先关闭独立窗口，再重新运行安装脚本。
- 独立窗口使用工作区下的 [WebView2 用户数据目录](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/user-data-folder) `webview2`，不加载浏览器扩展。它只在内嵌页面中打开本机研究界面。点击外部来源链接会在系统浏览器中打开。再次启动同一工作区可唤回原窗口。CSV 和简报下载会询问保存位置，打印时可以选择保存为 PDF。
- 没有安装独立窗口时，桌面模式会尝试专用 Edge 窗口或默认浏览器。页面配色、对比列表等显示偏好按窗口环境和端口分别存储，自选、持仓、研究快照与复盘使用工作区数据库。服务只监听本机 `127.0.0.1`，优先尝试端口 18761。关闭独立窗口后，如果没有更新任务和页面访问，约四分钟后服务会退出。再次启动可恢复数据。
- 想手动选用浏览器时运行 `python -m rl_quant_trading.studio --serve`，打开终端打印的地址。用 Ctrl+C 退出服务。可用 `--data 路径` 单独指定工作区。
- 公共仓库不分发市场数据库。首次使用时在「数据中心」对所需市场执行「日常更新」，先生成较小样本，再选「扩充日线」。构建完成后，日常打开软件无需启动 Node.js。更新前端代码后重新运行构建命令。

## 一个交易日怎么用

1. 打开「研究概览」，核对市场状态、最近完整收盘日和风险提示。首次打开默认 **63 日长期**，可随时切换到 **5 日短期**。浏览器记住上次选择。先读操作前提、失效条件与反证，再看分数。按 Ctrl+K 搜索代码或公司名称。
2. 打开「三地计划」，在每个市场核对两组计划的预算占用、现金、行业集中度、压力情景与价格相关性。可在「偏好设置」修改本币模拟预算和上限。已登记的持仓先占用市值、行业和风险额度。同一发行人在同一市场内避免重复入选，跨市场关联依据供应商的公司编号提示，可能遗漏。不同市场金额不做汇率换算或相加。
3. 在「股票筛选」切换已评分、核心范围、扩展观察、有效成交或全部名录。更多筛选可叠加市值、财务、波动、近 14 日公告类型、逐股新闻查询状态、关联快讯、未来 7／30／90 个自然日内的财报或董事会安排、除权除息。公告按标题归类，日程按研究生成时的市场日期计算，可能变更。导出的 CSV 只含当前筛选结果。
4. 「个股对比」可以直接预览同一市场的短期或长期计划前四名，也可在筛选页、个股详情或对比页添加最多四只证券。各市场独立保存在浏览器中。支持 5、20、63、126 或 252 个交易日内按同一起点计算涨跌，与本地指数比较。窗口端点缺价时不绘制曲线，中途缺价处断开。
5. 打开个股，核对走势图、财报期末和披露日期。检查公告原文、公司日程和新闻来源。遇到低分、缺价、每手股数不确定、重大公告风险、观察日可能除权除息或历史验证不足时，可能只显示零股观察项。个股独立测算不扣除同时列出的其他新计划，合计占用以「三地计划」为准。
6. 「行业观察」列出同行、价格表现和可能相关的投入品或宏观指标。「信息追踪」可按候选、自选、公告、新闻、政策和主题过滤。标题可能误匹配，特别是中英文简称和常用单词。空白表示当前来源没有返回符合条件的记录。
7. 将重点股票加入「我的自选」，保存计划后去「计划复盘」。短期检查首日、第 3 日和第 5 日，长期检查首日、第 21、42 和 63 日。关注新公告、报告期变化和触线提示。系统首版跟踪与个人复盘独立，原始条件不会随偏好修改而改变。
8. 在「计划复盘 → 候选检验」比较全部首版候选与开盘符合区间的候选。零股观察也会跟踪，单独显示净回报、同期指数和额外 20 个基点的成本压力。汇总只采用已到期的不重叠批次。通过「到期待补」查看数据缺口。导出与屏幕上的筛选条件一致，筛选不会改变总体统计。
9. 「历史验证」展示量价方法、成本压力、不同起始日、历史名单和财报可用性对照。请同时阅读[验证方法](studio_validation.md)。短窗受成本影响较大，长窗完成的独立周期较少。分数高、历史盈利或同一方法多次入选均不能证明未来可获得超额收益。

### 开盘前检查

「三地计划」的「盘前检查」用北京时间并排列出三个市场的观察窗口，美股按纽约当地时区换算。点开一个市场，先看短期和长期的模拟数量及限制，再检查持仓、计划和自选股最近 7 天需要复核的公告，以及按来源所在地计算、含今天在内的 7 个自然日的公司和宏观日程。只标注日期的日程在当天不会提前消失。若行情已过期或已过首次开盘，不再使用旧价格带。

同一收盘日有多次更新时，对照开盘前首次发布的组合。已有更早的记录时，另与上次有记录的交易日首版比较。未再入选、评分变化和模拟股数变化都可能与预算、持仓或信息覆盖有关。候选退出不表示要卖出已有仓位。自动过期造成的归零不算减仓。清单保留当地开盘时间、北京时间和验证提示。短期在第 3 日复核、第 5 日到期。长期在第 21、42 日复核，第 63 日到期。打印版按市场分页，风险明细在展开后参与打印。

### 让大模型帮助检查论据

个股的「研究简报」可生成双周期分析、反向论证或财务核查材料。用户可以预览、复制或下载，按需交给自己选择的模型。生成简报不调用外部模型，不自动上传。简报仅使用公开研究字段，未加入个人笔记、模拟金额、登记成本或持有数量。复制之前仍应检查内容和所用模型的隐私设置。外部网页、公司简称及标题均可能包含不准确的信息，请自行核对证据编号和原文。

## 更新方式与耗时

|模式|用途|
|---|---|
|日常更新 `daily`|读取名录、收盘、财务及市场资料。优先接续上一交易日，优先核对手动指定、持仓、自选及跟踪中的代码。只补有限数量的缺失序列。|
|仅刷新资讯与公告 `research`|价格已经是最近完整收盘时，复用量价研究，检查外部材料。多数来源有 15 分钟缓存，产业统计等低频来源另有周期。|
|扩充个股新闻 `news`|复用最新收盘、宏观与公告缓存，从尚未逐股查询的评分股中选取下一批，单市场每次最多 72 只。可重复运行。|
|扩充日线 `expand`|补全目标范围内的历史。大样本可能需要数小时。可中途停止，再选择同一项会继续补缺。|
|仅用缓存重算 `cached`|不联网。要求本机已保存最近交易日的基准、报价及足够历史。|
|重新下载历史 `rebuild`|重取目标历史，适合复权口径异常时人工执行。耗时较长。|
|个股补查|在个股页单独补查该证券日线和证据。个股补查不生成当天的首版组合。|

相同价格数据会复用量价模型结果。行情更正、交易成本假设变化或算法修订会触发重新计算。计算根据证券逐列读取滚动窗口，在有效股票中处理并列排名，并分批完成预测。这一过程不减少纳入研究的股票。新安装或升级后请按安装步骤更新 Python 依赖，包含 Bottleneck 和 orjson。桌面在日常浏览时延迟加载行情下载与模型计算依赖。大份研究快照优先使用 orjson 读取，缺少加速组件的旧环境会继续使用标准 JSON 读取。

命令行与桌面共用数据库。建议只启动一个更新任务，避免同时使用多个进程写同一工作区。

```powershell
python -m rl_quant_trading.studio --refresh all
python -m rl_quant_trading.studio --refresh hk --mode expand
python -m rl_quant_trading.studio --refresh us --mode news
python -m rl_quant_trading.studio --refresh cn --mode cached
python -m rl_quant_trading.studio.replication --market us --offline
```

更新时可以继续阅读已发布结果。行情、基准或样本覆盖不足时保留原研究日期。连续漏更多个交易日时，日常更新可能无法恢复足够的有效序列，改用「扩充日线」。单一资讯源失败时可回退至有时限的缓存，数据中心显示状态。切勿将缺失公告当作风险已经排除。最新行情尚未齐备或首次开盘已过时，不要沿用旧的入场价格。

## 从名录到计划

|市场|参考指数|本币示例预算|模拟市值下限|扩展观察下限|20 日成交额中位数下限|往返成本假设|
|---|---|---:|---:|---:|---:|---:|
|A 股|沪深 300|100,000 CNY|50 亿|20 亿|6,000 万|30 基点|
|港股|恒生指数|100,000 HKD|30 亿|10 亿|1,500 万|45 基点|
|美股|标普 500|20,000 USD|20 亿|5 亿|2,500 万|15 基点|

门槛按对应市场货币计算。有效成交以当日有成交额且涨跌幅可用的收盘快照统计。停牌、未核对当日价格、较低流动性、新上市、交易记录不足、价格异常及缺少可靠交易单位的证券可能只有资料或行情。至少需要近 126 日中 112 日、近 20 日中 18 日有效交易。扩展观察股可以评分，默认不参与模拟建仓。名录和可查历史范围均会随时间变化。

|评分组成|量价|盈利质量|成长|估值|行业|抗波动|
|---|---:|---:|---:|---:|---:|---:|
|5 日|62%|8%|5%|4%|10%|11%|
|63 日|31%|20%|18%|14%|7%|10%|

分数是各市场内部的相对指标，不能当成上涨概率。除权除息日线索、财报临近、市场广度、波动、宏观数据和重大风险公告可改变观察条件或额度。正面新闻不直接加分。商品、产业和供应链数据只作核对线索。分组、发行人识别及行业标签来自多家供应商，不能保证完全一致。

默认短期分配可用余额的 35%，长期 65%。每个市场先分配长期，两个周期各最多五只，同一组尽量分散行业。单股市值上限为本币预算的 15%，行业上限为 20%，单笔基础风险额度为 0.5%，总风险额度为 2%。手动登记持仓可自行设置风险预留比例，缺少同日估值会暂停该市场新增模拟数量。价格按观察区间上沿和成本假设预留额度。止损失效线只用于提醒，跳空、停牌和成交延迟可能导致更大损失。未计真实税费、汇率损益、资金费率和所有交易所特殊规则。以上都是可核验的研究假设，个人使用前请调整。

## 来源与可见性

在「信息追踪 → 政策与数据」可按发布机构、主题和事件类型筛选。机构下拉框的数字是当前快照按来源统计的发布条数。明确的时刻按北京时间显示，仅有日期的保留发布地日期。订阅源可能包含改稿或占位时刻，不能据此推断盘中最早可用时间。只保留有来源链接的标题，按行业检索到的条目供阅读核对，不因标题数量或措辞直接调整股票评分或模拟数量。

- A 股与港股增加[国家发展改革委](https://www.ndrc.gov.cn/xwdt/xwfb/)的产业政策和[财政部国库司](https://gks.mof.gov.cn/tongjishuju/)的财政收支数据。取列表展示的发布日期。
- 港股另有[香港政府统计处](https://data.gov.hk/tc-data/dataset/hk-censtatd-highlights-highlights)的经济数据以及[香港证监会](https://www.sfc.hk/TC/RSS-Feeds)的新闻稿、通函。内地与境外来源在合适的市场共用缓存。
- 美股增加[美国经济分析局](https://www.bea.gov/news/current-releases)的 GDP、个人收入等发布，[美国劳工统计局](https://www.bls.gov/feed/)的就业、职位空缺和价格统计，以及[美国联邦贸易委员会](https://www.ftc.gov/news-events/stay-connected/ftc-rss-feeds)的竞争监管发布。就业形势与消费价格发布也在港股展示。
- 三地均可核对[美国能源信息署](https://www.eia.gov/tools/rssfeeds/)的国际能源供需文章。各新增栏目分开限量和缓存，超过 72 小时未成功采集的缓存不再使用。刷新时不对不同市场重复请求相同订阅。超过 160 天的旧文章不再新收录。

### 扩充逐股新闻

在「数据中心 → 量价以外的覆盖」查看评分股中已查与匹配的数量。需要扩大范围时选择「扩充个股新闻」。它按短期与长期的排序交替选取，每轮在各行业取一只，批次内尽量避免同一发行人。A 股查询东方财富，港股使用 Yahoo 财经及东方财富，美股查询 Yahoo 财经。Google 资讯保留给重点查证。批量查询不对新增股票同时补做逐股公告核查，也不会把它们直接放入模拟组合。

逐只新闻会按公司名或代码复核标题，结果按证券归属，保留每只最多 8 条。相同标题可能属于多只股票。最近 48 小时成功的查询可在下一次更新中复用，含无匹配结果的查询。中途取消会保留已下载的缓存，不覆盖上次完整快照。筛选页能区分有新闻、已查无匹配、来源不全和未查询。新闻查询次数和命中股票数均不等于独立媒体数量。来源可能暂时限流或遗漏，新闻少不能证明风险低。

「信息追踪」把逐股新闻和关联快讯分开。[东方财富上市公司快讯](https://kuaixun.eastmoney.com/ssgs.html)与[新浪财经公司快讯](https://finance.sina.com.cn/7x24/)在三地共用抓取结果。按媒体提供的证券代码匹配当前名录，保留近 5 天内每只股票最多 8 条不同线索。受请求页数、来源和标签质量限制，覆盖可能不完整，标记也可能指同行或上下游。关联快讯不充当公司公告、逐股新闻核查或评分依据。点击标题回到原网站核对。

- A 股名录和公告可查[巨潮资讯](https://www.cninfo.com.cn/)、[中证指数](https://www.csindex.com.cn/)、[东方财富公告](https://data.eastmoney.com/notices/)及[分红送配](https://data.eastmoney.com/yjfp/)。[国家统计局日程](https://www.stats.gov.cn/sj/fbrc/bnxxfb/)和[证监会](https://www.csrc.gov.cn/csrc/index.shtml)提供宏观、政策线索。
- 港股证券与交易单位参考[港交所证券名单](https://www.hkex.com.hk/eng/services/trading/securities/securitieslists/ListOfSecurities.xlsx)，另看[披露易](https://www.hkexnews.hk/index_c.htm)、[主板董事会会议](https://www3.hkexnews.hk/reports/bmn/ebmn.htm)、[主板权益表](https://www3.hkexnews.hk/reports/doe/eent.htm)、[创业板权益表](https://www3.hkexnews.hk/reports/doe/eentgem.htm)及[香港金管局](https://apidocs.hkma.gov.hk/documentation/market-data-and-statistics/daily-monetary-statistics/daily-figures-interbank-liquidity/)。
- 美股使用 [Nasdaq Trader 证券名录](https://www.nasdaqtrader.com/trader.aspx?id=symboldirdefs)、公开申报索引和 [SEC EDGAR](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) 链接。需要直接请求 EDGAR 时可在本机按 [SEC 的访问指引](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)设置 `SEC_USER_AGENT`，只对具有 CIK 的部分公司生效。不开启也可以使用其他来源。第三方[预估财报](https://www.investing.com/earnings-calendar/)、[近期财报日](https://screenercharts.com/us/calendar)及[除息日](https://screenercharts.com/us/dividends)均需核实。
- 收盘报价主要取自[腾讯证券](https://stock.qq.com/)，历史序列来自 [Yahoo Finance](https://finance.yahoo.com/)、[东方财富](https://quote.eastmoney.com/)或腾讯。全量加载检查证券代码、末日及收盘价一致性，同一供应商的两个端点并非独立证据。已知除权除息日尝试重新取历史，仍可能遗漏公司行动或遇到数据更正。财报口径、币种和可比性请以发行人披露为准。
- 外部环境涵盖[国家统计局](https://www.stats.gov.cn/sj/zxfbhjd/)、[世界银行大宗商品](https://www.worldbank.org/en/research/commodity-markets)、[纽约联储全球供应链压力指数](https://www.newyorkfed.org/research/policy/gscpi)、[美国财政部](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed)、[美联储议息日历](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm)、[美国劳工统计局](https://www.bls.gov/schedule/news_release/cpi.htm)和[美国经济分析局](https://www.bea.gov/news/schedule/next-year)等。重点核查每个周期最多 24 家公司，另查最多 60 只指定、持仓、自选或跟踪证券。市场级公告匹配和逐公司核对是两种不同覆盖。每次更新的实际范围以数据中心为准。
- 交易日历核对范围为 2026 至 2027 年。参考[上交所 2026](https://www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml)、[上交所 2027](https://www.sse.com.cn/disclosure/announcement/general/c/c_20261223_10841920.shtml)、[港交所 2026](https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2025/ce_SEHK_CT_075_2025.pdf)、[港交所 2027](https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2026/cc_SEHK_CT_077_2026.pdf)及[纽交所](https://www.nyse.com/trade/hours-calendars)。软件处理美东夏令时间和预定半日市。临时休市、特殊交易安排及个股停复牌应以最新公告为准。

## 隐私、维护和测试

- `data/studio/workspace.db` 保存市场缓存、研究快照、偏好、个人仓位、计划及笔记。浏览器资料、图标和轮转日志也在 `data/studio` 下，本地文件没有额外加密。关闭工作台并等服务退出后，复制整个目录可备份。不要把该目录、个人导出或含账户信息的截图上传到公共仓库。
- 读取在线来源时，证券代码、公司名称、请求时间和网络地址可能被来源看到。仓位数量、成本、预算及笔记仅写入本机。CSV 和打印内容可能包含个人记录，分享前请检查。访问第三方数据应遵守其条款、限速和许可范围。
- 核心逻辑位于 `src/rl_quant_trading/studio`，界面位于 `studio-ui/src`。服务提供同源本地 API，无需云端账户。示例、测试、构建时无须下载市场历史。浏览器测试使用临时库和模拟数据。

```powershell
python -m pip install -e ".[dev,studio]"
python -m pytest -q
python -m ruff check src/rl_quant_trading/studio tests/studio scripts/studio.pyw
Set-Location studio-ui
npm ci
npm run build
npm test
```

Windows 浏览器测试默认使用已安装的 Edge。其他平台需先运行 `npx playwright install --with-deps chromium`。如 Python 解释器不在 PATH，可将环境变量 `STUDIO_PYTHON` 设为其可执行路径。
