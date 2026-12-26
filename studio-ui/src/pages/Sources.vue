<script setup lang="ts">
import { computed, ref } from 'vue'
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
import { market, active, openGroup, refresh, job } from '../state'
import { dt, num, amount, safeLink } from '../format'
import EmptyMarket from '../components/EmptyMarket.vue'
import type { Mode, Source } from '../types'
const pending = ref<Mode>()
const c = computed(() => active.value.coverage)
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
    label: '已载入日线',
    key: '',
    n: c.value.histories,
    tip: '历史范围目标 ' + num(c.value.target, 0) + ' 只',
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
    index: '日',
    issuer: '只',
    exchange: '只',
    macro: '项',
    calendar: '条',
  }
  return num(s.count, 0) + ' ' + (unit[s.kind as keyof typeof unit] || '')
}
function run() {
  if (pending.value) refresh(market.value, pending.value)
  pending.value = undefined
}
</script>
<template>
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
            pending === 'expand'
              ? '仅补充缺少或落后的历史日线，会向多个公开来源发出限速请求。'
              : '重新下载目标股票的历史记录。已有本机版本可用时，建议先用增量更新。'
          }}大样本可能耗时数小时。已下载的日线会保留，可以中途停止。
        </div>
        <button class="btn sm" @click="run">开始</button>
        <button class="icon sm" aria-label="取消" @click="pending = undefined"><X /></button>
      </div>
      <p>
        日常更新优先接续上一交易日，优先补充持仓、自选和跟踪中的股票。较大缺口可用「扩充日线」补齐。资讯和财报按各自缓存时间复用。
      </p>
    </section>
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
          <div
            class="between"
            v-for="[key, n] in Object.entries(c.excluded).sort((a, b) => b[1] - a[1])"
            :key="key"
          >
            <span>{{ key }}</span>
            <b>{{ num(n, 0) }}</b>
          </div>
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
                :disabled="job?.running || active.stale || (c.ratedNewsChecked || 0) >= c.rated"
                @click="refresh(market, 'news')"
                :title="active.stale ? '请先日常更新收盘数据' : '用当前日线扩大逐股新闻查询，按行业轮流选取'"
              >
                <Newspaper />
                {{ (c.ratedNewsChecked || 0) >= c.rated ? '已查完本期' : '扩充个股新闻' }}
              </button>
            </div>
            <progress
              :max="Math.max(1, c.rated)"
              :value="c.ratedNewsChecked || 0"
              aria-label="评分股新闻查询进度"
            ></progress>
            <p>
              每批最多 {{ c.newsBatchSize || 72 }} 只，按双周期排名交替取样、行业轮换。48
              小时内复用有效查询，可重复扩充。查过的股票可能没有匹配标题。批量查询使用东方财富或 Yahoo
              财经，补查新闻不会放宽模拟限制。
            </p>
            <p v-if="c.ratedNewsIncomplete" class="warn">
              其中 {{ num(c.ratedNewsIncomplete, 0) }} 只存在来源缺失或使用旧缓存，可在股票筛选中查看。
            </p>
          </div>
          <p v-if="c.wireCompanies">
            另有 {{ num(c.wireStories || 0, 0) }} 条快讯关联
            {{ num(c.wireCompanies, 0) }}
            只股票。来源按证券代码标记，可能涉及同行或上下游，未计入逐股新闻查询。
          </p>
          <p v-if="c.scheduled">
            已取得 {{ num(c.scheduled, 0) }} 只股票的公司日程，其中
            {{ num(c.exDates || 0, 0) }} 只涉及除权除息。日程可能调整，需要核对原始公告。
          </p>
          <p v-if="c.marketNotices">
            市场公告索引匹配 {{ num(c.marketNotices, 0) }} 只，评分池中
            {{ num(c.onHold, 0) }} 只因重大风险词暂停入选。索引命中不等于已逐一核查。
          </p>
          <p>
            优先核查双周期候选及自选股。近期逐股新闻查询共 {{ num(c.newsQueries, 0) }} 只，含重点名单以外的
            {{ num(c.expandedNews || 0, 0) }} 只评分股。公司公告另行核查。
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
