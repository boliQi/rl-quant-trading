<script setup lang="ts">
import { computed, ref, watch, defineAsyncComponent } from 'vue'
import {
  ArrowUpRight,
  CalendarDays,
  Network,
  ChartNoAxesCombined,
  Files,
  CircleHelp,
  Landmark,
  LoaderCircle,
  Search,
  SlidersHorizontal,
  TriangleAlert,
} from '@lucide/vue'
import { api } from '../api'
import { resource, paginate } from '../data'
import { safeLink, shortDate, num } from '../format'
import { active, isWatched, market, openStock, filingRequest, rateRequest } from '../state'
import NewsList from '../components/NewsList.vue'
import Pager from '../components/Pager.vue'
import MarketCalendar from '../components/MarketCalendar.vue'
import Sparkline from '../components/Sparkline.vue'
import type { Macro } from '../types'
const { value: feed, loading, error, retry } = resource(api.feed)
const calendarOpen = ref(false)
const ratesOpen = ref(rateRequest.value)
rateRequest.value = false
const RateStudy = defineAsyncComponent(() => import('../components/RateStudy.vue'))
function showRates(value: boolean) {
  ratesOpen.value = value
  document.getElementById('workspace')?.scrollTo(0, 0)
}
const issuersOpen = ref(false)
const IssuerBook = defineAsyncComponent(() => import('../components/IssuerBook.vue'))
function showIssuers(value: boolean) {
  issuersOpen.value = value
  document.getElementById('workspace')?.scrollTo(0, 0)
}
const filingsOpen = ref(!!filingRequest.value)
const studyFirst = ref(filingRequest.value === 'study')
filingRequest.value = false
const FilingSearch = defineAsyncComponent(() => import('../components/FilingSearch.vue'))
function showFilings(value: boolean) {
  filingsOpen.value = value
  studyFirst.value = false
  document.getElementById('workspace')?.scrollTo(0, 0)
}
function displayCalendar(value: boolean) {
  calendarOpen.value = value
  document.getElementById('workspace')?.scrollTo(0, 0)
}
const tab = ref('all'),
  filter = ref(''),
  topic = ref(''),
  scope = ref(''),
  onlyFlag = ref(false)
const panel = ref<HTMLElement>()
const subject = ref('')
const agency = ref('')
const agencies = computed(() => {
  const records = new Map<string, number>()
  for (const row of feed.value?.items || []) {
    if (row.kind === 'policy') records.set(row.source, (records.get(row.source) || 0) + 1)
  }
  return [...records].sort(([a], [b]) => a.localeCompare(b, 'zh-CN'))
})
const catalog = computed(() =>
  (feed.value?.items || []).filter((x) => tab.value === 'all' || tab.value === x.kind),
)
const subjects = computed(() =>
  [...new Set(catalog.value.map((x) => x.subject).filter((x): x is string => !!x))].sort(),
)
const topics = computed(() => [...new Set(catalog.value.flatMap((s) => s.topics))].sort())
const tabs = [
  ['all', '全部线索'],
  ['policy', '政策与数据'],
  ['filing', '公司公告'],
  ['news', '新闻'],
  ['wire', '关联快讯'],
]
const candidates = computed(
  () => new Set([...active.value.plans['5'].items, ...active.value.plans['63'].items].map((p) => p.symbol)),
)
const related = computed(
  () =>
    feed.value?.items.filter((x) => {
      if (scope.value === 'watch' && !isWatched(market.value, x.symbol)) return false
      if (scope.value === 'plans' && !candidates.value.has(x.symbol)) return false
      if (topic.value && !x.topics.includes(topic.value)) return false
      if (subject.value && x.subject !== subject.value) return false
      if (onlyFlag.value && x.level === 'info') return false
      const q = filter.value.trim().toLowerCase()
      return (
        !q ||
        [x.title, x.symbol, x.source, x.name, x.sector, x.category].some(
          (v) => v && v.toLowerCase().includes(q),
        )
      )
    }) || [],
)
const items = computed(() =>
  related.value.filter(
    (v) => (tab.value === 'all' || tab.value === v.kind) && (!agency.value || v.source === agency.value),
  ),
)
watch(tab, (v) => {
  agency.value = ''
  if (v === 'policy') scope.value = ''
  if (v === 'wire' || v === 'policy') onlyFlag.value = false
  if (!subjects.value.includes(subject.value)) subject.value = ''
  if (!topics.value.includes(topic.value)) topic.value = ''
})
watch(agencies, (choices) => {
  if (!choices.some(([name]) => name === agency.value)) agency.value = ''
})
const { page, size, count, subset } = paginate(() => items.value, 15)
const refs = computed(() => {
  const recent = feed.value?.items.filter((s) => s.level !== 'info' && candidates.value.has(s.symbol)) || []
  return recent.filter((s, i) => recent.findIndex((v) => s.symbol === v.symbol) === i).slice(0, 5)
})
watch(page, () => panel.value?.scrollIntoView({ block: 'start' }))
watch(market, reset)
function reset() {
  tab.value = 'all'
  agency.value = filter.value = topic.value = scope.value = subject.value = ''
  onlyFlag.value = false
}
const fmt = (n: number) => num(n, Math.abs(n) < 10 ? 3 : 2)
const keyReadings = {
  cn: ['1W', 'LPR1Y', 'MAKE_INDEX', 'NATIONAL_SAME', 'CURRENCY_SUPPLY_BASIC_CURRENCY_SAME', 'USDCNY'],
  hk: ['hibor_fixing_1m', 'disc_win_base_rate', 'USDHKD', 'hk_balance', 'm2_total_yoy', 'MAKE_INDEX'],
  us: ['BC_10YEAR', 'spread', 'CLOSE', 'CES0000000001', 'CUUR0000SA0', 'LNS14000000'],
}
const frequency = ref('key')
const readings = computed(() => {
  const rows = active.value.context.macro
  if (frequency.value === 'key') {
    const keyed = keyReadings[market.value].flatMap((k) => rows.filter((v) => v.key === k))
    return [...keyed, ...rows.filter((v) => !keyed.includes(v))].slice(0, 6)
  }
  return rows.filter((r) => frequency.value === 'all' || r.monthly === (frequency.value === 'month'))
})
const hover = ref<{ key: string; index: number }>()
function track(event: PointerEvent, r: Macro) {
  const { left, width } = (event.currentTarget as HTMLElement).getBoundingClientRect()
  const end = (r.history?.length || 1) - 1
  hover.value = {
    key: r.key,
    index: Math.min(end, Math.max(0, Math.round(((event.clientX - left) / width) * end))),
  }
}
function reading(r: Macro): [string, number] {
  const cursor = hover.value
  if (cursor?.key === r.key && r.history?.[cursor.index]) return r.history[cursor.index]
  return [r.day, r.value]
}
watch([market, frequency], () => (hover.value = undefined))
</script>
<template>
  <MarketCalendar v-if="calendarOpen" @back="displayCalendar(false)" />
  <RateStudy v-else-if="ratesOpen" :key="market" @back="showRates(false)" />
  <IssuerBook v-else-if="issuersOpen" @back="showIssuers(false)" />
  <FilingSearch
    v-else-if="filingsOpen"
    :key="market"
    :market="market"
    :study-first="studyFirst"
    @back="showFilings(false)"
  />
  <template v-else>
    <section class="card card-pad">
      <div class="between wrap">
        <div class="rows wrap">
          <h2 class="title-icon">
            <Landmark />
            市场环境
          </h2>
          <div
            class="segment compact"
            role="group"
            aria-label="经济指标频率"
            v-if="active.context.macro.length"
          >
            <button
              v-for="[key, label] in [
                ['key', '重点'],
                ['day', '日频'],
                ['month', '月度'],
                ['all', '全部 ' + active.context.macro.length],
              ]"
              :key="key"
              @click="frequency = key"
              :class="{ on: frequency === key }"
              :aria-pressed="frequency === key"
            >
              {{ label }}
            </button>
          </div>
        </div>
        <div class="rows wrap">
          <span class="pill" :class="active.risk.factor === 1 ? 'positive' : 'caution'">
            {{ active.risk.state }} · 风险系数 {{ active.risk.factor }}×
          </span>
          <button class="btn" @click="showRates(true)">
            <ChartNoAxesCombined />
            宏观对照
          </button>
          <button class="btn" @click="showIssuers(true)">
            <Network />
            多地上市
          </button>
          <button class="btn" @click="showFilings(true)">
            <Files />
            公告检索
          </button>
          <button class="btn tint" @click="displayCalendar(true)">
            <CalendarDays />
            事件日历
          </button>
        </div>
      </div>
      <div class="readings" v-if="readings.length">
        <a
          v-for="r in readings"
          :key="r.key"
          :href="safeLink(r.url)"
          :title="r.name + ' · ' + r.source + ' · 打开来源'"
          target="_blank"
          rel="noopener noreferrer"
        >
          <span class="between">
            <span>{{ r.name }}</span>
            <ArrowUpRight />
          </span>
          <strong>
            {{ fmt(reading(r)[1]) }}
            <em>{{ r.unit }}</em>
          </strong>
          <span
            v-if="r.history && r.history.length > 1"
            class="trail"
            @pointermove="track($event, r)"
            @pointerleave="hover = undefined"
          >
            <Sparkline
              :values="r.history.map((point) => point[1])"
              :label="r.name + '近 ' + r.history.length + ' 期走势'"
            />
            <i
              v-if="hover?.key === r.key"
              :style="{ left: (100 * hover.index) / (r.history.length - 1) + '%' }"
            ></i>
          </span>
          <span class="rows">
            <small>{{ r.monthly ? reading(r)[0].slice(0, 7) : reading(r)[0] }}</small>
            <small v-if="hover?.key === r.key" class="prior">回看</small>
            <small class="warn" v-else-if="r.stale">已过期</small>
            <small v-else-if="r.change != null" :title="'与上次读数的差额'">
              {{ r.change > 0 ? '+' : '' }}{{ fmt(r.change) }}
            </small>
          </span>
          <small>{{ r.source }}</small>
        </a>
      </div>
      <p v-else>暂时没有该频率的可用读数，可在数据中心检查更新状态。</p>
      <div v-if="active.risk.reasons.length" class="hint caution">
        <TriangleAlert />
        {{ active.risk.reasons.join('，') }}。模拟配置已相应收缩。
      </div>
      <p v-if="readings.length">
        移到曲线上回看，点击查看来源。日期为观测日或统计月，变化为与上期的差额。利率变化以百分点计，利差以基点计。
      </p>
    </section>
    <div class="events-grid">
      <article class="card feed" ref="panel">
        <nav class="tabs">
          <button v-for="[key, title] in tabs" :key="key" :class="{ on: tab === key }" @click="tab = key">
            {{ title }}
            <em>{{ num(related.filter((r) => key === 'all' || r.kind === key).length, 0) }}</em>
          </button>
        </nav>
        <div class="rows wrap filters">
          <label class="query">
            <Search />
            <input type="search" v-model="filter" placeholder="关键词、公司或来源" aria-label="搜索资讯" />
          </label>
          <select v-if="tab === 'policy'" class="agency-select" v-model="agency" aria-label="按发布机构筛选">
            <option value="">全部机构</option>
            <option v-for="[name, n] in agencies" :value="name" :key="name">{{ name }} · {{ n }}</option>
          </select>
          <select v-else v-model="scope" aria-label="股票范围">
            <option value="">全部范围</option>
            <option value="plans">首页候选</option>
            <option value="watch">仅自选股</option>
          </select>
          <select v-model="topic" aria-label="主题">
            <option value="">所有主题</option>
            <option v-for="t in topics" :key="t">{{ t }}</option>
          </select>
          <select v-model="subject" aria-label="事件类型">
            <option value="">事件类型</option>
            <option v-for="t in subjects" :key="t">{{ t }}</option>
          </select>
          <button
            v-if="tab !== 'policy' && tab !== 'wire'"
            :class="['btn sm', { tint: onlyFlag }]"
            @click="onlyFlag = !onlyFlag"
          >
            <SlidersHorizontal />
            仅待复核
          </button>
          <button class="link" @click="reset">重置</button>
        </div>
        <p v-if="tab === 'policy'" class="wire-note">
          共
          {{ agencies.length }}
          个发布来源。具体时刻按北京时间显示，只有日期时保留当地日期。主题匹配仅供查阅，点击标题可核对原文。
        </p>
        <p v-if="tab === 'wire'" class="wire-note">
          按媒体标注的证券代码关联，可能只涉及同行或上下游。请核对报道中的主体，快讯不参与评分或仓位计算。
        </p>
        <div v-if="loading" class="empty">
          <LoaderCircle class="spin" />
          正在读取事件
        </div>
        <div v-else-if="error" class="empty">
          {{ error }}
          <button class="btn" @click="retry">重试</button>
        </div>
        <NewsList v-else :items="subset" :m="market" tickers />
        <Pager
          v-if="items.length"
          v-model:page="page"
          v-model:size="size"
          :total="items.length"
          :count="count"
        />
      </article>
      <aside class="stack">
        <section class="card card-pad upcoming">
          <h3 class="title-icon">
            <CalendarDays />
            接下来关注
          </h3>
          <p>宏观预告及持仓、自选、计划中的公司日程。以来源所在地日期为准。</p>
          <a
            v-for="e in active.context.agenda?.slice(0, 8)"
            :key="e.symbol + e.day + e.title"
            :href="safeLink(e.url)"
            target="_blank"
            rel="noopener noreferrer"
          >
            <span>{{ shortDate(e.day) }}</span>
            <div>
              <b>{{ e.name ? e.name + ' · ' : '' }}{{ e.title }}</b>
              <small>{{ e.source }}{{ e.timezone === 'America/New_York' ? ' · 美东时间' : '' }}</small>
            </div>
          </a>
          <p v-if="!active.context.agenda?.length">暂无已获取的预告。</p>
          <small v-if="market === 'us'">财报及除息日期为部分美股的第三方预估，需核对发行人公告。</small>
          <small v-else-if="market === 'hk'">董事会及权益表仅涵盖已汇总的通知，未列出不代表没有安排。</small>
          <small v-else>预约、除权除息和解禁日可能调整，请以公司正式公告为准。</small>
          <button class="link" @click="displayCalendar(true)">
            打开全市场日历
            <ArrowUpRight />
          </button>
        </section>
        <section class="card card-pad">
          <h3 class="title-icon">
            <TriangleAlert class="warn" />
            重点复核
          </h3>
          <p>当前首页候选中出现风险词的公告或新闻</p>
          <button
            v-for="r in refs"
            :key="r.symbol"
            class="risk-item"
            @click="openStock(market, r.symbol, 'news')"
          >
            <span class="between">
              <b class="ellipsis">{{ r.name }}</b>
              <small>{{ shortDate(r.day) }}</small>
            </span>
            <span class="abstract">{{ r.title }}</span>
          </button>
          <div v-if="!refs.length && !loading" class="small sub no-flag">目前未发现命中的标题。</div>
        </section>
        <section class="card card-pad">
          <h3 class="title-icon">
            <CircleHelp />
            如何使用这些线索
          </h3>
          <p>
            优先打开原始公告核对影响范围、金额与生效日期。标题匹配可能漏报或误报，尤其要留意澄清与解除风险的后续公告。
          </p>
          <p>重大风险词仅在公司公告中触发暂停。财经新闻无论措辞正负都不会给候选加分。</p>
          <p>仅有日期的公告沿用来源日期。带时分的资讯统一显示北京时间。事件按各自发布时间排列。</p>
        </section>
      </aside>
    </div>
  </template>
</template>
<style scoped>
.wire-note {
  font-size: 12px;
  color: var(--sub);
  line-height: 1.7;
  padding: 10px 18px;
  background: var(--brand-faint);
  margin: 0;
}
.upcoming a {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin: 14px 0;
  line-height: 1.6;
}
.upcoming a span {
  font-size: 12px;
  font-weight: 635;
  padding-top: 1px;
}
.upcoming a b,
.upcoming a small {
  display: block;
}
.upcoming a b {
  font-size: 12.5px;
  font-weight: 535;
}
.upcoming a:hover b {
  color: var(--brand);
}
.upcoming a small {
  margin-top: 2px;
  font-size: 11.5px;
}
.readings {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 10px;
  margin: 17px 0 13px;
}
.trail {
  position: relative;
  display: block;
  color: var(--brand);
  cursor: crosshair;
}
.trail svg {
  width: 100%;
  height: 34px;
  display: block;
}
.trail i {
  position: absolute;
  inset-block: 0;
  border-left: 1px dashed currentColor;
  pointer-events: none;
}
.prior {
  color: var(--brand);
}
@media (max-width: 1279px) {
  .readings {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
@media (max-width: 720px) {
  .readings {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
.readings a {
  border-radius: 10px;
  padding: 11px 12px;
  background: var(--flat);
  display: grid;
  gap: 5px;
  border: 1px solid var(--line);
  color: var(--sub);
  font-size: 12px;
}
.readings a:hover {
  background: var(--brand-faint);
  border-color: var(--brand-edge);
}
.readings .between {
  gap: 2px;
  align-items: start;
}
.readings .lucide {
  width: 14px;
  height: 14px;
  color: var(--muted);
}
.readings strong {
  font-size: 21px;
  letter-spacing: -0.5px;
  align-self: end;
}
.readings strong em {
  font-size: 13px;
  margin-left: 3px;
}
.readings small {
  font-size: 11px;
}
.readings small + small {
  margin-left: auto;
}
p {
  font-size: 12.5px;
  line-height: 1.8;
  margin-top: 9px;
  color: var(--sub);
}
.events-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(260px, 26%);
  gap: var(--space);
  align-items: start;
}
.feed {
  scroll-margin-top: 16px;
}
.feed .events,
.tabs {
  padding-inline: 22px;
}
.tabs {
  gap: 22px;
}
.tabs button {
  padding: 17px 0 14px;
}
.tabs em {
  font-weight: 450;
  font-size: 12px;
  margin-left: 3px;
}
.filters {
  padding: 15px 22px;
  border-bottom: 1px solid var(--line);
  gap: 9px;
}
.filters input,
.filters select {
  font-size: 12px;
  height: 34px;
  padding: 5px 8px;
}
.filters .agency-select {
  max-width: min(210px, 100%);
}
.query {
  flex: 1;
  min-width: 140px;
  position: relative;
}
.query .lucide {
  position: absolute;
  left: 10px;
  top: 8px;
  width: 15px;
  color: var(--sub);
}
.query input {
  width: 100%;
  padding-left: 30px;
}
.risk-item {
  display: block;
  width: 100%;
  text-align: left;
  margin-top: 13px;
  padding-top: 13px;
  border-top: 1px solid var(--line);
  font-size: 13px;
}
.risk-item:hover b {
  color: var(--brand);
}
.abstract {
  font-size: 12.5px;
  line-height: 1.7;
  margin-top: 5px;
  color: var(--sub);
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.no-flag {
  margin-top: 16px;
}
@media (max-width: 1100px) {
  .events-grid {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 620px) {
  .tabs,
  .filters,
  .feed .events {
    padding-inline: 14px;
  }
  .tabs {
    gap: 17px;
  }
  .tabs em {
    display: none;
  }
  .tabs button {
    font-size: 13px;
  }
  .readings {
    grid-template-columns: 1fr 1fr;
  }
  .query {
    min-width: 100%;
  }
}
</style>
