<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  ArrowUpRight,
  Database,
  Newspaper,
  Download,
  RefreshCw,
  History,
  TriangleAlert,
  ChevronRight,
  ShieldCheck,
  Layers,
  CalendarDays,
  Info,
  X,
} from '@lucide/vue'
import { market, active, openGroup, refresh, job, home, change, spaceHint } from '../state'
import { dt, num, amount, safeLink } from '../format'
import EmptyMarket from '../components/EmptyMarket.vue'
import LibraryPanel from '../components/LibraryPanel.vue'
import DailyAudit from '../components/DailyAudit.vue'
import HistoryGaps from '../components/HistoryGaps.vue'
import type { Mode, Source } from '../types'
const auditing = ref(false)
watch([market, () => active.value?.id], () => {
  auditing.value = false
})
const pending = ref<Mode>()
watch(market, () => {
  pending.value = undefined
})
const cadence = computed(() => home.value?.updates)
const cycle = computed(() => cadence.value?.markets[market.value])
const syncNames = {
  pending: '待更新',
  updated: '本期已更新',
  failed: '本期失败，可手动重试',
  settling: '等待收盘资料',
  cancelled: '本期已取消',
  attempted: '更新已开始，若中断请重试',
  empty: '等待首次同步',
}
const toggling = ref(false)
async function switchScope(event: Event) {
  if (toggling.value || !cadence.value) return
  const input = event.target as HTMLSelectElement
  toggling.value = true
  try {
    await change(
      'opening_updates',
      { enabled: cadence.value.enabled, scope: input.value },
      '已保存三地日更的新闻范围',
    )
  } finally {
    toggling.value = false
    input.value = cadence.value?.scope || 'focus'
  }
}
async function checkChange() {
  if (toggling.value) return
  toggling.value = true
  const enabled = !cadence.value?.enabled
  try {
    await change('opening_updates', { enabled }, enabled ? '已开启三地每日更新' : '已关闭每日更新')
  } finally {
    toggling.value = false
  }
}
const c = computed(() => active.value.coverage)
const listKind = ref<'traded' | 'rated'>('rated')
const breakdown = computed(() => c.value.newsGroups?.[listKind.value])
const feeds = [
  ['clear', '已匹配且无报错'],
  ['empty', '已查无匹配'],
  ['partial', '来源不全'],
  ['unchecked', '尚未查询'],
] as const
const closeLabel = computed(() =>
  active.value.stale ? '待更新' : c.value.provisional ? '收盘待核对' : '收盘已更新',
)
const batchLimit = computed(() => (c.value.newsBatchSize || 72) + (c.value.newsExtraSize ?? 24))
const checkedAll = computed(
  () =>
    (c.value.ratedNewsChecked || 0) >= c.value.rated &&
    (c.value.activeNewsChecked ?? c.value.traded) >= c.value.traded,
)
const sourceNames: Record<string, string> = {
  industry: '产业',
  wire: '快讯',
  directory: '名录',
  quotes: '行情',
  index: '基准',
  reports: '财报',
  bars: '历史',
  issuer: '个股',
  policy: '机构发布',
  exchange: '披露',
  macro: '宏观',
  calendar: '日程',
  activity: '两融与卖空',
  disclosure: '交易披露',
}
const states: Record<string, string> = {
  ok: '可用',
  cached: '缓存',
  fallback: '回退缓存',
  failed: '不可用',
  expired: '已过期',
  partial: '部分可用',
}
const filtered = ref('')
const slots = computed(() => [
  { label: '交易名录', key: 'all', n: c.value.listings, tip: '公开证券目录，可能含旧代码' },
  { label: '有效成交', key: 'traded', n: c.value.traded, tip: '同日且成交额大于零' },
  {
    label: '至少两日日线',
    key: '',
    n: c.value.historyDepth?.['2'] ?? c.value.histories,
    tip:
      c.value.historyDepth?.['2'] != null
        ? '另有 ' + num(c.value.histories - c.value.historyDepth['2'], 0) + ' 只仅单日'
        : '历史范围目标 ' + num(c.value.target, 0) + ' 只',
  },
  { label: '进入评分', key: 'rated', n: c.value.rated, tip: '时效、流动性与风险筛选后' },
])
const category = computed(() => [...new Set(active.value.sources.map((s) => s.kind))])
function sourceInfo(s: Source) {
  const unit = {
    industry: '项',
    policy: '条',
    quotes: '只',
    directory: '只',
    reports: '只',
    bars: '只',
    index: s.name.includes('指数行情') ? '条' : '日',
    issuer: '只',
    exchange: '只',
    macro: '项',
    calendar: '条',
    activity: '只',
    disclosure: '只',
  }
  return num(s.count, 0) + ' ' + (unit[s.kind as keyof typeof unit] || '')
}
function run() {
  if (pending.value) refresh(market.value, pending.value)
  pending.value = undefined
}
</script>
<template>
  <div v-if="spaceHint" class="hint caution wrap rows" role="status">
    <TriangleAlert />
    <b>研究库所在磁盘剩余 {{ spaceHint }}</b>
    低于 3 GiB 时提示。扩充历史数据前请预留空间，软件不会自动清理文件。
  </div>
  <EmptyMarket v-if="!active.id" />
  <template v-else>
    <section class="card card-pad">
      <div class="between wrap">
        <h2 class="title-icon">
          <Database />
          研究覆盖
        </h2>
        <small>最近生成 {{ dt(active.created, true) }} · {{ num(active.elapsed, 1) }} 秒</small>
      </div>
      <div class="close-review">
        <b :class="{ warn: active.stale || c.provisional }">
          <TriangleAlert v-if="active.stale || c.provisional" />
          <ShieldCheck v-else />
          {{ active.asOf }} · {{ closeLabel }}
        </b>
        <span>当期日线 {{ num(c.histories, 0) }} / {{ num(c.target, 0) }} 只</span>
        <span v-if="c.historyDepth?.['126'] != null">至少 126 日 {{ num(c.historyDepth['126'], 0) }} 只</span>
        <span v-if="c.pendingCloses" class="warn">待重新核价 {{ num(c.pendingCloses, 0) }} 只</span>
        <span v-if="c.missingHistories && !c.historyGroups" class="warn">
          缺日线 {{ num(c.missingHistories, 0) }} 只
        </span>
        <span v-if="c.shortSession">半日市</span>
        <span v-if="c.dailyReview?.rated" class="warn">
          已评分中有 {{ num(c.dailyReview.rated, 0) }} 只日线字段存在差异
        </span>
        <span v-else-if="c.dailyReview && !c.dailyReview.changed && !c.dailyReview.incomplete">
          五项字段相符
        </span>
        <button class="link" :aria-expanded="auditing" @click="auditing = !auditing">
          {{ auditing ? '收起日线核对' : '核对开高低收' }}
          <ChevronRight :style="{ transform: auditing ? 'rotate(90deg)' : '' }" />
        </button>
      </div>
      <DailyAudit v-if="auditing" />
      <HistoryGaps :coverage="c" />
      <div class="stages">
        <button v-for="s in slots" :key="s.label" :disabled="!s.key" @click="openGroup(s.key)">
          <span class="between">
            {{ s.label }}
            <ChevronRight v-if="s.key" />
          </span>
          <strong>{{ num(s.n, 0) }}</strong>
          <small>{{ s.tip }}</small>
        </button>
      </div>
      <div class="rows wrap actions">
        <button class="btn primary" @click="refresh(market)" :disabled="job?.running">
          <RefreshCw />
          日常更新
        </button>
        <button
          class="btn"
          @click="refresh(market, 'research')"
          :disabled="job?.running || active.stale"
          title="沿用最近收盘行情，检查宏观、公告与重点股票新闻。十五分钟内复用缓存。"
        >
          <CalendarDays />
          仅刷新资讯与公告
        </button>
        <button class="btn" @click="pending = 'expand'" :disabled="job?.running">
          <Download />
          扩充日线
        </button>
        <button class="btn" @click="pending = 'scan'" :disabled="job?.running || active.stale">
          <Newspaper />
          补查全名录新闻
        </button>
        <button class="btn" @click="refresh(market, 'cached')" :disabled="job?.running">
          <History />
          仅用缓存重算
        </button>
        <button class="link push" @click="pending = 'rebuild'" :disabled="job?.running">重新下载历史</button>
      </div>
      <div class="confirm hint caution" v-if="pending">
        <TriangleAlert />
        <div class="grow">
          {{
            pending === 'scan'
              ? '先查评分股，再查其余名录，含停牌及当日无有效成交的记录。复用 48 小时内的查询，不补做每家公司的公告核查。'
              : pending === 'expand'
                ? '为同日有成交的股票补充缺少或落后的日线，包含风控排除项。按来源限制访问频率。'
                : '重新下载目标股票的历史记录。已有本机版本可用时，建议先用增量更新。'
          }}大样本可能耗时数小时。可以中途停止并续传，完整结果生成后才替换当前版本。
        </div>
        <button class="btn sm" @click="run">开始</button>
        <button class="icon sm" aria-label="取消" @click="pending = undefined"><X /></button>
      </div>
      <p>
        日常更新优先核对持仓、自选、跟踪和除权除息股票，再查收盘复核项。其余股票优先查字段齐全的报价，同日重试时轮换。较大缺口可用「扩充日线」逐股核对。
      </p>
      <div class="cadence between wrap" v-if="cadence && cycle">
        <div class="grow">
          <h4>
            每日更新 · 三地市场
            <small v-if="cadence.enabled">{{ syncNames[cycle.state] }}</small>
          </h4>
          <p>
            软件在前台使用时，各市场收盘约 45
            分钟后检查一次。休市日更新资讯和重点公告。关闭软件时不运行，重新打开补最近一期。
          </p>
          <small>
            当前市场上次在线更新 {{ cycle.lastSuccess ? dt(cycle.lastSuccess, true) : '暂无记录' }} · 下期检查
            {{ dt(cycle.next, true) }} 北京时间
          </small>
        </div>
        <button
          type="button"
          class="btn sm"
          role="switch"
          :aria-checked="cadence.enabled"
          aria-label="三地每日更新"
          :disabled="toggling"
          @click="checkChange"
        >
          <i></i>
          {{ cadence.enabled ? '已开启' : '开启每日更新' }}
        </button>
        <div class="news-scope" v-if="cadence.enabled">
          <label>
            逐股新闻
            <select
              :value="cadence.scope || 'focus'"
              :disabled="toggling || job?.running"
              @change="switchScope"
            >
              <option value="focus">重点股票</option>
              <option value="batch">重点 + 分行业补查</option>
              <option value="active">全部成交股</option>
              <option value="directory">全部名录（含无成交）</option>
            </select>
          </label>
          <small v-if="cadence.scope === 'active' || cadence.scope === 'directory'" class="warn">
            先完成到期市场的行情和重点核查，再逐股补查新闻，复用近 20
            小时的查询。三地可能需要数小时，可随时停止。
          </small>
          <small v-else-if="cadence.scope === 'batch'">
            更新重点股票后，每个市场再补查最多 {{ batchLimit }} 只，优先查还没查过或最久未查的股票。近 48
            小时有效查询会复用。
          </small>
          <small v-else>优先检查计划候选、持仓、自选和跟踪中的股票。可在上方手动补查。</small>
        </div>
      </div>
      <div class="depth" v-if="c.historyDepth">
        <strong>当期研究窗口</strong>
        <span v-for="n in [126, 252, 756, 1260]" :key="n">
          ≥ {{ num(n, 0) }} 日
          <b>{{ num(c.historyDepth[String(n)], 0) }} 只</b>
        </span>
        <span>
          日线待补
          <b>{{ num(c.missingHistories || 0, 0) }} 只</b>
        </span>
      </div>
      <div class="depth archive" v-if="c.chartDepth">
        <button class="link" @click="openGroup('all', { depth: '' })">
          全名录图表 · {{ num(c.chartCount, 0) }} 只
          <ChevronRight />
        </button>
        <button
          v-for="n in [126, 252, 756, 1260, 2520]"
          :key="n"
          @click="openGroup('all', { depth: String(n) })"
        >
          ≥ {{ num(n, 0) }} 日
          <b>{{ num(c.chartDepth[String(n)], 0) }} 只</b>
        </button>
        <button @click="openGroup('all', { depth: 'empty' })">
          暂无日线
          <b>{{ num(c.listings - (c.chartCount || 0), 0) }} 只</b>
        </button>
        <small>按个股图表统计，含本期无成交的历史记录。点数字筛选并查看末个交易日。</small>
        <small v-if="c.gapCheck">
          截至 {{ c.gapCheck.through }}，用 {{ c.gapCheck.source }} 实际成交核对了
          {{ num(c.gapCheck.symbols, 0) }} 只股票的
          {{ num(c.gapCheck.bars, 0) }}
          条缺失日线。仅补前后价格、成交量和复权口径均吻合的缺口，不填造停牌行情。
        </small>
      </div>
    </section>
    <LibraryPanel />
    <div class="source-grid">
      <article class="card card-pad">
        <h3 class="title-icon">
          <Layers />
          筛选口径
        </h3>
        <p>
          模拟计划市值至少 {{ amount(active.constraints.minCap, 0) }} {{ active.currency }}。近 20
          日成交额中位数至少 {{ amount(active.constraints.minTurnover, 2) }} {{ active.currency }}，最近 126
          日有效交易至少 112 日。价格、连续交易和异常波动另行检查。
        </p>
        <p v-if="active.constraints.researchCap">
          市值达到 {{ amount(active.constraints.researchCap, 0) }}
          {{ active.currency }}、低于模拟门槛的股票可进入扩展观察。当前有
          <button class="link" @click="openGroup('extended')">{{ num(c.extended, 0) }} 只</button>
          ，计入已评分范围。
        </p>
        <div class="reasons">
          <button
            class="between"
            v-for="[key, n] in Object.entries(c.excluded).sort((a, b) => b[1] - a[1])"
            :key="key"
            @click="openGroup('unrated', { exclusion: key })"
          >
            <span>{{ key }}</span>
            <b class="rows">
              {{ num(n, 0) }}
              <ChevronRight />
            </b>
          </button>
        </div>
      </article>
      <div class="stack">
        <article class="card card-pad">
          <h3 class="title-icon">
            <ShieldCheck />
            量价以外的覆盖
          </h3>
          <div class="evidence-counts">
            <div>
              <small>近期财报 / 评分股</small>
              <b>{{ num(c.recentReports, 0) }} / {{ num(c.rated, 0) }}</b>
            </div>
            <div>
              <small>本期重点核查</small>
              <b>{{ c.shortlist }} 只</b>
            </div>
            <div>
              <small>取得公司公告</small>
              <b>{{ num(c.withFilings, 0) }} 只 · {{ num(c.filings, 0) }} 条</b>
            </div>
            <div>
              <small>取得个股新闻</small>
              <b>{{ num(c.withNews, 0) }} 只 · {{ num(c.news, 0) }} 条</b>
            </div>
            <div>
              <small>宏观 / 产业读数</small>
              <b>{{ c.macro }} / {{ c.drivers || 0 }}</b>
            </div>
            <div>
              <small>机构发布</small>
              <b>{{ c.policies }} 条</b>
            </div>
          </div>
          <div class="news-coverage">
            <template v-if="c.activeNewsChecked != null">
              <div class="between wrap">
                <h4>全名录 · 含无成交记录</h4>
                <small>
                  {{ num(c.newsQueries, 0) }} / {{ num(c.listings, 0) }} 只已查 · 匹配
                  {{ num(c.withNews, 0) }} 只
                </small>
              </div>
              <progress
                :max="Math.max(1, c.listings)"
                :value="c.newsQueries"
                aria-label="全名录新闻查询进度"
              ></progress>
            </template>
            <template v-if="c.activeNewsChecked != null">
              <div class="between wrap">
                <h4>全部成交股逐只查新闻</h4>
                <small>
                  {{ num(c.activeNewsChecked, 0) }} / {{ num(c.traded, 0) }} 只已查 · 匹配
                  {{ num(c.activeWithNews || 0, 0) }} 只
                </small>
              </div>
              <progress
                :max="Math.max(1, c.traded)"
                :value="c.activeNewsChecked"
                aria-label="全部成交股新闻查询进度"
              ></progress>
            </template>
            <div class="between wrap">
              <div>
                <h4>评分股逐只查新闻</h4>
                <small>
                  {{ num(c.ratedNewsChecked || 0, 0) }} / {{ num(c.rated, 0) }} 只已查 · 匹配
                  {{ num(c.ratedWithNews || 0, 0) }} 只
                </small>
              </div>
              <button
                class="btn sm"
                :disabled="job?.running || active.stale || checkedAll"
                @click="refresh(market, 'news')"
                :title="active.stale ? '请先日常更新收盘数据' : '用当前日线扩大逐股新闻查询，按行业轮流选取'"
              >
                <Newspaper />
                {{ checkedAll ? '已查完本期' : '扩充个股新闻' }}
              </button>
            </div>
            <progress
              :max="Math.max(1, c.rated)"
              :value="c.ratedNewsChecked || 0"
              aria-label="评分股新闻查询进度"
            ></progress>
            <p>
              每批从评分股中补查最多 {{ c.newsBatchSize || 72 }} 只，再用其余名额补查其他成交股，总数不超过
              {{ batchLimit }} 只。 优先查缺失或最久未查的股票，同日的评分股按行业和长短期排名轮换。48
              小时内复用有效查询。查过的股票可能没有匹配标题。批量查询使用东方财富或 Yahoo
              财经，补查新闻不会放宽模拟限制。
            </p>
            <p v-if="c.ratedNewsIncomplete" class="warn">
              其中 {{ num(c.ratedNewsIncomplete, 0) }} 只存在来源缺失或使用旧缓存，可在股票筛选中查看。
            </p>
            <div v-if="breakdown" class="evidence-groups">
              <div class="between wrap">
                <h4>按查询结果看名单</h4>
                <div class="rows" role="group" aria-label="新闻名单范围">
                  <button :aria-pressed="listKind === 'rated'" @click="listKind = 'rated'">评分股</button>
                  <button :aria-pressed="listKind === 'traded'" @click="listKind = 'traded'">成交股</button>
                </div>
              </div>
              <div class="evidence-breakdown">
                <button
                  v-for="[id, label] in feeds"
                  :key="id"
                  :disabled="!breakdown[id]"
                  @click="openGroup(listKind, { news: id })"
                >
                  <span>{{ label }}</span>
                  <strong>
                    {{ num(breakdown[id], 0) }}
                    <ChevronRight v-if="breakdown[id]" />
                  </strong>
                </button>
              </div>
              <small>
                每只股票只计一次。部分来源失败或使用旧缓存的股票归入「来源不全」，其中可能已有新闻。点数字查看对应股票。
              </small>
            </div>
          </div>
          <p v-if="c.wireCompanies">
            另有 {{ num(c.wireStories || 0, 0) }} 条快讯关联
            {{ num(c.wireCompanies, 0) }}
            只股票。来源按证券代码标记，可能涉及同行或上下游，未计入逐股新闻查询。
          </p>
          <p v-if="c.scheduled">
            已取得 {{ num(c.scheduled, 0) }} 只股票的公司日程，其中
            {{ num(c.exDates || 0, 0) }} 只涉及除权除息
            <template v-if="c.unlocks">，{{ num(c.unlocks, 0) }} 只有解禁预告</template>
            。日程可能调整，需要核对原始公告。
          </p>
          <p v-if="c.marketNotices">
            市场公告索引匹配 {{ num(c.marketNotices, 0) }} 只，评分池中
            {{ num(c.onHold, 0) }} 只因重大风险词暂停入选。索引命中不等于已逐一核查。
          </p>
          <p>
            优先核查双周期候选及自选股。近期逐股新闻查询共 {{ num(c.newsQueries, 0) }} 只，含重点名单以外的
            {{ num(c.expandedNews || 0, 0) }} 只股票。公司公告另行核查。
          </p>
        </article>
        <article class="card card-pad">
          <h3 class="title-icon">
            <CalendarDays />
            交易日历
          </h3>
          <p>
            {{ active.timezone }} · 最近收盘 {{ active.clock.expected }}，下一个交易日
            {{ active.clock.next }}。已录入 2026 与 2027 年的交易所节假日和半日市，临时停市仍需核实。
          </p>
          <div v-if="!active.clock.verified" class="hint caution">
            <TriangleAlert />
            超出已核对年份，仅按工作日推算。
          </div>
          <p v-if="active.sources.some((s) => s.forward)" class="warn">
            港交所名录标注下个交易日。本期同时核对最近收盘报价和每手股数。
          </p>
          <p v-if="market === 'hk'">
            港股默认以公司资料和港元报价核对名录及每手股数。业绩公告按代码、报告期和标题匹配。请在
            <a
              class="link"
              href="https://www1.hkexnews.hk/search/titlesearch.xhtml?lang=zh"
              target="_blank"
              rel="noopener noreferrer"
            >
              披露易
            </a>
            核对最新公告、董事会和除权除息安排。
          </p>
          <p v-if="market === 'us'">
            美股公告可通过公开索引查询。配置本机 SEC_USER_AGENT 后，还可核对部分具备 CIK 的 SEC 申报。
          </p>
        </article>
      </div>
    </div>
    <section class="card">
      <header class="card-heading wrap">
        <h2>数据来源</h2>
        <select v-model="filtered" aria-label="数据源类型">
          <option value="">全部来源</option>
          <option v-for="kind in category" :key="kind" :value="kind">{{ sourceNames[kind] }}</option>
        </select>
      </header>
      <div class="table-scroll">
        <table>
          <thead>
            <tr>
              <th>来源</th>
              <th>类型</th>
              <th>覆盖数</th>
              <th>最近采集 · 北京时间</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="s in active.sources.filter((v) => !filtered || v.kind === filtered)"
              :key="s.kind + s.name"
            >
              <td>
                <a :href="safeLink(s.url)" class="rows" target="_blank" rel="noopener noreferrer">
                  {{ s.name }}
                  <ArrowUpRight />
                </a>
                <small v-if="s.date">名录日期 {{ s.date }}</small>
                <small v-if="s.daysExpected">
                  可用 {{ s.days }} / {{ s.daysExpected }} 天{{
                    s.pagesIncomplete ? ' · 部分日期有缺页或回退缓存' : ''
                  }}
                </small>
              </td>
              <td>{{ sourceNames[s.kind] }}</td>
              <td>
                <template v-if="s.requested">
                  {{ num(s.count, 0) }} / {{ num(s.requested, 0) }} 只
                  <small v-if="s.failed || s.fallback">
                    回退 {{ s.fallback || 0 }} · 缺失 {{ s.failed || 0 }}
                  </small>
                </template>
                <template v-else>{{ sourceInfo(s) }}</template>
              </td>
              <td>{{ dt(s.fetched, true) }}</td>
              <td>
                <span
                  class="pill"
                  :class="s.state === 'ok' ? 'positive' : s.state === 'cached' ? '' : 'caution'"
                >
                  {{ states[s.state] || s.state }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <footer class="card-foot">
        <Info />
        个股覆盖显示可用数与实际查询数，时间取最早可用记录。单条事件以来源发布时间为准。缓存过期或源站不可用时，部分资讯可能缺失。
      </footer>
    </section>
  </template>
</template>
<style scoped>
.close-review {
  display: flex;
  gap: 8px 20px;
  align-items: center;
  flex-wrap: wrap;
  margin: 12px 0 0;
  color: var(--sub);
  font-size: 13px;
}
.close-review b {
  display: flex;
  align-items: center;
  gap: 5px;
  color: var(--brand);
  font-weight: 600;
}
.close-review .warn {
  color: var(--gold);
}
.close-review svg {
  width: 16px;
  height: 16px;
}
.evidence-groups {
  border-top: 1px solid var(--line);
  padding-top: 15px;
}
.evidence-groups .between {
  gap: 7px;
}
.evidence-groups .rows {
  border-radius: 8px;
  gap: 1px;
  background: var(--flat);
  padding: 3px;
}
.evidence-groups .rows button {
  padding: 5px 8px;
  border-radius: 6px;
  font-size: 12px;
  color: var(--sub);
}
.evidence-groups .rows button[aria-pressed='true'] {
  color: var(--brand);
  background: var(--surface);
  box-shadow: var(--shadow);
}
.evidence-breakdown {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(105px, 100%), 1fr));
  gap: 6px;
  margin: 10px 0;
}
.evidence-breakdown button {
  text-align: left;
  padding: 10px;
  font-size: 12px;
  color: var(--sub);
  background: var(--flat);
  border-radius: 8px;
  border: 1px solid var(--line);
}
.evidence-breakdown button:enabled:hover {
  background: var(--brand-faint);
  border-color: var(--brand-edge);
}
.evidence-breakdown strong {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 3px;
  font-size: 17px;
  color: var(--ink);
}
.evidence-breakdown svg {
  width: 14px;
  height: 14px;
  color: var(--brand);
}
.evidence-groups small {
  display: block;
  line-height: 1.7;
}
.stages {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 14px;
  margin: 19px 0;
}
.stages button {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  text-align: left;
  gap: 4px;
  padding: 16px 18px;
  border-radius: 11px;
  background: var(--flat);
  border: 1px solid var(--line);
  font-size: 13px;
  color: var(--sub);
  opacity: 1;
}
.stages button:last-child {
  background: var(--brand-faint);
  border-color: var(--brand-edge);
}
.stages button span {
  width: 100%;
}
.stages button:last-child strong,
.stages button:last-child span {
  color: var(--brand);
}
.stages button:hover:not(:disabled) {
  border-color: var(--accent);
}
.stages .lucide {
  width: 15px;
  height: 15px;
}
.stages strong {
  font-size: 26px;
  letter-spacing: -0.7px;
}
.cadence {
  margin-top: 14px;
  border-top: 1px solid var(--edge);
  padding-top: 14px;
  gap: 12px;
}
.cadence .grow {
  flex-basis: 420px;
  max-width: 100%;
}
.cadence h4 small {
  font-weight: 500;
  color: var(--brand);
  margin-left: 8px;
}
.cadence p {
  margin: 4px 0;
}
.news-scope {
  display: flex;
  flex-basis: 100%;
  align-items: center;
  gap: 8px 16px;
  flex-wrap: wrap;
}
.news-scope label {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 13px;
  font-weight: 560;
}
.news-scope select {
  font-size: 12px;
  height: 32px;
}
.news-scope small {
  flex: 1 1 300px;
  font-size: 12px;
}
.cadence button i {
  width: 28px;
  height: 16px;
  border-radius: 16px;
  background: var(--muted);
  display: flex;
  align-items: center;
  padding: 2px;
}
.cadence button i:before {
  content: '';
  height: 12px;
  width: 12px;
  border-radius: 50%;
  background: white;
}
.cadence button[aria-checked='true'] i {
  background: var(--brand);
  justify-content: flex-end;
}
.depth {
  margin-top: 14px;
  display: flex;
  flex-wrap: wrap;
  gap: 7px 22px;
  padding: 10px 14px;
  background: var(--soft);
  border-radius: 7px;
  font-size: 12px;
  color: var(--sub);
}
.depth b {
  color: var(--ink);
  margin-left: 3px;
}
.depth.archive {
  margin-top: 6px;
  align-items: center;
}
.depth.archive .link {
  font-size: inherit;
}
.depth.archive small {
  width: 100%;
  font-size: 12px;
}
.archive button:hover,
.archive button:hover b,
.reasons button:hover {
  color: var(--brand);
}
.reasons .lucide {
  width: 14px;
  height: 14px;
}
.news-coverage {
  margin-top: 16px;
  background: var(--flat);
  border: 1px solid var(--line);
  border-radius: 11px;
  padding: 15px;
}
.news-coverage h4 {
  font-size: 13px;
  color: var(--ink);
  margin: 0 0 5px;
}
.news-coverage small {
  font-size: 12px;
}
.news-coverage p {
  margin-top: 9px;
}
.news-coverage progress {
  display: block;
  margin-top: 12px;
  height: 6px;
  width: 100%;
  background: var(--edge);
  border: 0;
  border-radius: 5px;
  overflow: hidden;
  accent-color: var(--brand);
}
.news-coverage progress::-webkit-progress-bar {
  background: var(--edge);
}
.news-coverage progress::-webkit-progress-value {
  background: var(--brand);
  border-radius: 5px;
}
.source-grid {
  display: grid;
  grid-template-columns: 1.1fr 1fr;
  gap: var(--space);
}
p {
  font-size: 12.5px;
  color: var(--sub);
  line-height: 1.85;
  margin-top: 12px;
}
.reasons {
  margin-top: 12px;
}
.reasons .between {
  width: 100%;
  font-size: 13px;
  padding: 8px 0;
  border-bottom: 1px solid var(--line);
}
.evidence-counts {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 13px 24px;
  margin: 17px 0 6px;
}
.evidence-counts small,
.evidence-counts b {
  display: block;
}
.evidence-counts b {
  margin-top: 3px;
  font-size: 15px;
}
.confirm {
  margin-top: 13px;
}
.actions {
  gap: 12px;
}
table a .lucide {
  width: 14px;
  height: 14px;
}
table a:hover {
  text-decoration: underline;
}
@media (max-width: 960px) {
  .stages {
    grid-template-columns: 1fr 1fr;
  }
  .stages button {
    padding: 12px;
  }
  .source-grid {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 580px) {
  .actions .push {
    margin-left: 0;
  }
  .confirm {
    flex-wrap: wrap;
  }
  .stages {
    gap: 9px;
  }
  .stages button small {
    font-size: 11px;
  }
}
</style>
