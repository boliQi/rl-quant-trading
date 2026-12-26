<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  Search,
  SlidersHorizontal,
  Download,
  ArrowUpDown,
  ArrowDown,
  ArrowUp,
  RefreshCcw,
  LoaderCircle,
  ScanSearch,
  ShieldCheck,
  ChevronRight,
} from '@lucide/vue'
import { choices, compareStock } from '../compare'
import { Columns3 } from '@lucide/vue'
import { api } from '../api'
import { csv, paginate, resource, sortValue } from '../data'
import { active, market, openStock, sectorLink, catalogLink, isWatched, horizon, go } from '../state'
import { num, amount, price, pct, tone, shortDate } from '../format'
import type { Stock } from '../types'
import WatchButton from '../components/WatchButton.vue'
import Pager from '../components/Pager.vue'

type Field =
  | 'price'
  | 'change'
  | 'cap'
  | 'amount'
  | 'pe'
  | 'roe'
  | 'profitYoY'
  | 'salesYoY'
  | 'short'
  | 'long'
  | 'r5'
  | 'r20'
  | 'r63'
  | 'vol'
  | 'dd'
const fieldNames: Record<Field, string> = {
  price: '收盘价',
  change: '当日涨跌',
  cap: '市值',
  amount: '成交额',
  pe: '市盈率',
  roe: 'ROE',
  profitYoY: '净利同比',
  salesYoY: '营收同比',
  short: '短期分',
  long: '长期分',
  r5: '5 日涨跌',
  r20: '20 日涨跌',
  r63: '63 日涨跌',
  vol: '年化波动',
  dd: '距 63 日高',
}
const { value: book, error, loading, retry } = resource(api.stocks)
const group = ref(''),
  industry = ref(''),
  query = ref(''),
  scope = ref('rated'),
  view = ref('总览')
const matter = ref(''),
  upcoming = ref(''),
  wireOnly = ref(false),
  newsScope = ref(''),
  schedule = ref<'' | 'exDate' | 'reportDate'>('')
function newsState(row: Stock) {
  if (row.newsIncomplete) return row.newsChecked ? '来源不全' : '来源不可用'
  if (row.newsCount) return '已匹配'
  return row.newsChecked ? '已查无匹配' : '尚未查询'
}
function dateHint(row: Stock) {
  if (schedule.value) return row[schedule.value]
  if (row.appointment && row.daysAhead != null) return { day: row.appointment, days: row.daysAhead }
}
const subjects = computed(() =>
  [...new Set((book.value?.items || []).flatMap((x) => x.filingTopics ?? []))].sort(),
)
const extra = ref(false),
  check = ref(false),
  watched = ref(false),
  profit = ref(false),
  clear = ref(false)
const minScore = ref<number | ''>(''),
  minCap = ref<number | ''>(''),
  maxPE = ref<number | ''>(''),
  maxVol = ref<number | ''>('')
const direction = ref(true),
  sort = ref<Field>(horizon.value === '5' ? 'short' : 'long'),
  table = ref<HTMLElement>()
const fields = computed<Field[]>(() => {
  const main: Field[] = ['price', 'change', 'short', 'long']
  if (view.value === '基本面') return [...main, 'pe', 'roe', 'profitYoY', 'salesYoY', 'cap']
  if (view.value === '趋势风险') return [...main, 'r5', 'r20', 'r63', 'vol', 'dd']
  return [...main, 'r5', 'r63', 'amount', 'cap']
})
const scopes = computed(() => [
  { id: 'rated', t: '已评分', n: active.value.coverage.rated },
  { id: 'core', t: '核心范围', n: active.value.coverage.rated - (active.value.coverage.extended || 0) },
  { id: 'extended', t: '扩展观察', n: active.value.coverage.extended || 0 },
  { id: 'traded', t: '有效成交', n: active.value.coverage.traded },
  { id: 'all', t: '全部名录', n: active.value.coverage.listings },
])
const groups = computed(() => [...new Set((book.value?.items || []).map((x) => x.group))].sort())
const criteria = computed(
  () =>
    [
      matter.value,
      wireOnly.value,
      newsScope.value,
      upcoming.value,
      schedule.value,
      check.value,
      watched.value,
      profit.value,
      clear.value,
      minScore.value !== '',
      minCap.value !== '',
      maxPE.value !== '',
      maxVol.value !== '',
    ].filter(Boolean).length,
)
const clean = (s: string) => s.toLowerCase().replace(/[\s.\-_]/g, '')
const filtered = computed(() => {
  const key = clean(query.value)
  const day = active.value.asOf
  const list = (book.value?.items || []).filter((row) => {
    if (scope.value === 'rated' && row.short == null) return false
    if (scope.value === 'core' && (row.short == null || row.extended)) return false
    if (scope.value === 'extended' && !row.extended) return false
    if (scope.value === 'traded' && (row.date !== day || !row.amount || row.change === null)) return false
    if (group.value && row.group !== group.value) return false
    if (industry.value && row.sector !== industry.value) return false
    if (key && !clean(row.name + row.symbol + row.search).includes(key)) return false
    if (wireOnly.value && !row.wireCount) return false
    if (newsScope.value === 'matched' && !row.newsCount) return false
    if (newsScope.value === 'empty' && (!row.newsChecked || row.newsIncomplete || row.newsCount)) return false
    if (newsScope.value === 'unchecked' && (row.newsChecked || row.newsIncomplete)) return false
    if (newsScope.value === 'partial' && !row.newsIncomplete) return false
    if (matter.value === 'any' && !row.lastNotice) return false
    if (matter.value && matter.value !== 'any' && !row.filingTopics?.includes(matter.value)) return false
    if (upcoming.value || schedule.value) {
      const date = dateHint(row)
      if (!date || (upcoming.value && date.days > Number(upcoming.value))) return false
    }
    if (check.value && !row.checked) return false
    if (watched.value && !isWatched(row.market, row.symbol)) return false
    if (profit.value && !(row.profitYoY != null && row.profitYoY > 0)) return false
    if (clear.value && (row.alert || row.reason || row.shortBlock || row.longBlock)) return false
    if (minScore.value !== '' && Math.max(row.short ?? -1, row.long ?? -1) < minScore.value) return false
    if (minCap.value !== '' && !(row.cap != null && row.cap >= minCap.value * 1e8)) return false
    if (maxPE.value !== '' && !(row.pe != null && row.pe > 0 && row.pe <= maxPE.value)) return false
    return !(maxVol.value !== '' && !(row.vol != null && row.vol <= maxVol.value / 100))
  })
  return list.sort(
    (a, b) =>
      sortValue(a[sort.value], b[sort.value], direction.value) ||
      sortValue(a.cap, b.cap) ||
      a.symbol.localeCompare(b.symbol),
  )
})
const { page, count, size, subset } = paginate(() => filtered.value)
watch([page, filtered], () => table.value?.scrollTo(0, 0))
watch(market, () => reset())
watch(
  [sectorLink, catalogLink],
  () => {
    if (sectorLink.value) {
      industry.value = sectorLink.value
      scope.value = 'traded'
      sectorLink.value = ''
    }
    if (catalogLink.value) {
      scope.value = catalogLink.value
      catalogLink.value = ''
    }
  },
  { immediate: true },
)
function reset() {
  direction.value = true
  scope.value = 'rated'
  sort.value = horizon.value === '5' ? 'short' : 'long'
  newsScope.value = ''
  wireOnly.value = false
  group.value = industry.value = query.value = matter.value = upcoming.value = schedule.value = ''
  minScore.value = minCap.value = maxPE.value = maxVol.value = ''
  check.value = profit.value = watched.value = clear.value = false
}
function order(field: Field) {
  direction.value = sort.value === field ? !direction.value : true
  sort.value = field
}
function format(s: Stock, k: Field) {
  const x = s[k]
  if (k === 'price') return price(x, market.value)
  if (['cap', 'amount'].includes(k)) return x ? amount(x) : '—'
  if (['short', 'long', 'pe'].includes(k)) return num(x, k === 'pe' ? 2 : 1)
  return pct(
    x,
    ['vol', 'roe', 'profitYoY', 'salesYoY'].includes(k) ? 1 : 2,
    ['change', 'roe', 'profitYoY', 'salesYoY'].includes(k),
    !['vol', 'roe'].includes(k),
  )
}
function note(row: Stock) {
  if (row.reason) return row.reason
  if (row.alert === 'hold') return '风险暂停'
  if (row.extended) return '扩展观察'
  if (row.alert) return '标题待复核'
  if (row.shortBlock || row.longBlock) return (row.shortBlock ? '短期' : '长期') + '待核对'
  return row.checked ? '已查公告' : '待查公告'
}
function download() {
  const all = Object.keys(fieldNames) as Field[]
  csv(
    '知衡-' + market.value + '-' + active.value.asOf,
    [
      '市场',
      '代码',
      '名称',
      '行业',
      '分组',
      '收盘日期',
      '币种',
      ...all.map((k) => fieldNames[k]),
      '状态',
      '近14日公告类型',
      '最近公告日',
      '个股新闻查询',
      '个股新闻条数',
      '最近个股新闻日期',
      '关联快讯条数',
      '下次日程',
      '除权除息日',
      '财报或会议日',
    ],
    filtered.value.map((r) => [
      r.market,
      r.symbol,
      r.name,
      r.sector,
      r.group,
      r.date,
      active.value.currency,
      ...all.map((k) =>
        ['r5', 'r20', 'r63', 'vol', 'dd', 'roe', 'change', 'salesYoY', 'profitYoY'].includes(k)
          ? format(r, k)
          : r[k],
      ),
      note(r),
      r.filingTopics?.join('、') || '',
      r.lastNotice || '',
      newsState(r),
      r.newsCount || 0,
      r.latestNews || '',
      r.wireCount || 0,
      r.appointment || '',
      r.exDate?.day || '',
      r.reportDate?.day || '',
    ]),
  )
}
</script>
<template>
  <section class="card filter-card">
    <div class="between wrap filter-top">
      <div class="segment scope" aria-label="股票范围">
        <button v-for="p in scopes" :key="p.id" @click="scope = p.id" :class="{ on: scope === p.id }">
          {{ p.t }}
          <em>{{ num(p.n, 0) }}</em>
        </button>
      </div>
      <button class="link" @click="go('sources')">
        查看纳入条件
        <ChevronRight />
      </button>
    </div>
    <div class="hint scope-hint" v-if="scope === 'extended' || scope === 'core'">
      <ShieldCheck />
      <span v-if="scope === 'core'">
        市值达到模拟门槛的已评分股票，入选计划还需满足公告、财报、波动和预算等条件。
      </span>
      <span v-else>
        达到相同成交额与历史长度要求，但市值低于模拟门槛。可查询、收藏和跟踪，不分配模拟额度。
      </span>
    </div>
    <div class="rows filters wrap">
      <label class="input-search">
        <Search />
        <input type="search" v-model="query" aria-label="筛选名称或代码" placeholder="名称、代码、拼音" />
      </label>
      <select v-model="group" aria-label="证券分组">
        <option value="">全部分组</option>
        <option v-for="t in groups" :key="t">{{ t }}</option>
      </select>
      <select v-model="industry" aria-label="行业筛选">
        <option value="">全部行业</option>
        <option v-for="s in active.sectors" :key="s">{{ s }}</option>
      </select>
      <button class="btn" :class="{ tint: extra || criteria }" @click="extra = !extra">
        <SlidersHorizontal />
        更多筛选 {{ criteria || '' }}
      </button>
      <button class="btn" @click="reset">
        <RefreshCcw />
        重置
      </button>
    </div>
    <div v-if="extra" class="extras">
      <div class="rows wrap">
        <label>
          任一周期评分 ≥
          <input type="number" min="0" max="100" v-model.number="minScore" placeholder="0–100" />
        </label>
        <label>
          市值 ≥
          <input type="number" min="0" v-model.number="minCap" placeholder="亿元" />
        </label>
        <label>
          正市盈率 ≤
          <input type="number" min="0" v-model.number="maxPE" placeholder="倍" />
        </label>
        <label>
          年化波动 ≤
          <input type="number" min="0" v-model.number="maxVol" placeholder="%" />
        </label>
      </div>
      <div class="rows wrap matters">
        <label>
          近 14 日公告
          <select v-model="matter" aria-label="近期公告类型">
            <option value="">不限类型</option>
            <option value="any">有公告</option>
            <option v-for="s in subjects" :key="s">{{ s }}</option>
          </select>
        </label>
        <label>
          公司日程
          <select v-model="schedule" aria-label="公司日程类别">
            <option value="">全部类别</option>
            <option value="reportDate">财报或会议</option>
            <option value="exDate">除权除息</option>
          </select>
        </label>
        <label>
          <select v-model="upcoming" aria-label="近期公司日程">
            <option value="">不限日期</option>
            <option v-for="days in [7, 30, 90]" :key="days" :value="String(days)">
              未来 {{ days }} 天内
            </option>
          </select>
        </label>
        <label>
          个股新闻
          <select v-model="newsScope" aria-label="个股新闻查询">
            <option value="">不限</option>
            <option value="matched">有个股新闻</option>
            <option value="empty">已查无匹配</option>
            <option value="partial">来源不全</option>
            <option value="unchecked">尚未查询</option>
          </select>
        </label>
        <label>
          <input v-model="wireOnly" type="checkbox" />
          有关联快讯
        </label>
        <small v-if="matter || upcoming || schedule || wireOnly || newsScope">
          以研究生成日为准。公告按标题归类，预约日期可能变化，覆盖有限。
        </small>
      </div>
      <div class="rows wrap checks">
        <label>
          <input type="checkbox" v-model="watched" />
          仅自选
        </label>
        <label>
          <input type="checkbox" v-model="profit" />
          净利润同比增长
        </label>
        <label>
          <input type="checkbox" v-model="check" />
          已查询公告
        </label>
        <label>
          <input type="checkbox" v-model="clear" />
          隐藏风险提示和周期限制
        </label>
      </div>
    </div>
  </section>
  <section class="card catalog">
    <div class="between wrap card-heading">
      <div class="tabs">
        <button
          v-for="t in ['总览', '基本面', '趋势风险']"
          :key="t"
          :class="{ on: view === t }"
          @click="view = t"
        >
          {{ t }}
        </button>
      </div>
      <div class="rows">
        <small>{{ num(filtered.length, 0) }} 只</small>
        <button
          class="btn sm compare-button"
          :class="{ tint: choices[market].length }"
          @click="go('compare')"
        >
          <Columns3 />
          对比 {{ choices[market].length }}/4
        </button>
        <button class="btn sm" @click="download" :disabled="!filtered.length">
          <Download />
          导出 CSV
        </button>
      </div>
    </div>
    <div class="empty" v-if="loading">
      <LoaderCircle class="spin" />
      正在读取本机名录
    </div>
    <div class="empty" v-else-if="error">
      {{ error }}
      <button class="btn" @click="retry">重试</button>
    </div>
    <div class="empty" v-else-if="!filtered.length">
      <ScanSearch />
      <h3>没有符合条件的股票</h3>
      <p>可放宽条件或切换到全部名录。</p>
      <button class="btn" @click="reset">清除筛选</button>
    </div>
    <div v-else class="table-scroll" ref="table">
      <table>
        <thead>
          <tr>
            <th class="fixed-col">股票 / 行业</th>
            <th
              v-for="f in fields"
              :key="f"
              :aria-sort="sort !== f ? 'none' : direction ? 'descending' : 'ascending'"
            >
              <button @click="order(f)" :class="{ brand: sort === f }">
                {{ fieldNames[f] }}
                <ArrowUpDown v-if="sort !== f" />
                <ArrowDown v-else-if="direction" />
                <ArrowUp v-else />
              </button>
            </th>
            <th>研究状态</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in subset" :key="r.symbol" class="clickable" @click="openStock(market, r.symbol)">
            <td class="fixed-col">
              <div class="rows">
                <input
                  class="compare-pick"
                  type="checkbox"
                  :aria-label="'对比 ' + r.symbol"
                  :title="'对比 ' + r.name"
                  :checked="choices[market].includes(r.symbol)"
                  :disabled="choices[market].length >= 4 && !choices[market].includes(r.symbol)"
                  @click.stop
                  @change="compareStock(market, r.symbol, false)"
                />
                <WatchButton :m="market" :symbol="r.symbol" />
                <button class="symbol left" @click.stop="openStock(market, r.symbol)" :title="r.name">
                  <b class="ellipsis">{{ r.name }}</b>
                  <small class="ellipsis">{{ r.symbol }} · {{ r.sector }}</small>
                </button>
              </div>
            </td>
            <td v-for="k in fields" :key="k">
              <span v-if="k === 'short' || k === 'long'" :class="['score', { high: (r[k] || 0) >= 75 }]">
                {{ format(r, k) }}
              </span>
              <span
                v-else
                :class="['change', 'r5', 'r20', 'r63', 'salesYoY', 'profitYoY'].includes(k) ? tone(r[k]) : ''"
              >
                {{ format(r, k) }}
              </span>
              <small v-if="k === 'price' && r.date !== active.asOf" class="warn">
                {{ shortDate(r.date) }}
              </small>
            </td>
            <td>
              <span
                class="status ellipsis"
                :class="r.alert || r.shortBlock || r.longBlock ? 'warn' : r.checked ? 'brand' : 'muted'"
                :title="r.reason || r.shortBlock || r.longBlock || note(r)"
              >
                {{ note(r) }}
              </span>
              <small v-if="newsScope" :class="{ warn: r.newsIncomplete }">
                {{ newsState(r) }}
                <template v-if="r.newsCount">· {{ r.newsCount }} 条 · {{ shortDate(r.latestNews) }}</template>
              </small>
              <small v-if="wireOnly && r.wireCount">关联快讯 · {{ r.wireCount }} 条</small>
              <small v-if="matter && r.lastNotice" :title="r.filingTopics?.join('、')">
                最近公告 · {{ shortDate(r.lastNotice) }}
              </small>
              <small v-if="(schedule || upcoming) && dateHint(r)">
                {{ schedule === 'exDate' ? '除权除息' : '日程' }} · {{ shortDate(dateHint(r)?.day) }}
              </small>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <Pager v-model:page="page" v-model:size="size" :count="count" :total="filtered.length" />
  </section>
  <div class="rows catalog-note">
    <ShieldCheck />
    综合分只在同一市场内比较。有效成交按当地收盘日统计，全部名录可能包含停牌或旧报价。财务数据采用可取得的最近报告。
  </div>
</template>
<style scoped>
.filter-card {
  padding: 18px 21px;
}
.filter-top {
  margin-bottom: 17px;
}
.scope {
  flex-wrap: wrap;
  max-width: 100%;
}
.scope-hint {
  margin: 0 0 15px;
}
.scope em {
  margin-left: 6px;
  font-weight: 520;
  font-size: 12px;
  opacity: 0.8;
}
.filters {
  gap: 11px;
}
.input-search {
  position: relative;
  flex: 1;
  min-width: 174px;
  max-width: 395px;
}
.input-search .lucide {
  position: absolute;
  left: 12px;
  top: 10px;
  width: 16px;
  color: var(--muted);
}
.input-search input {
  padding-left: 36px;
  width: 100%;
  height: 39px;
}
.filters select {
  height: 39px;
  width: 16%;
  min-width: 127px;
}
.extras {
  margin-top: 17px;
  padding-top: 16px;
  border-top: 1px solid var(--edge);
  display: grid;
  gap: 17px;
}
.extras label,
.checks label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--sub);
}
.extras .rows {
  gap: 15px 22px;
}
.matters select {
  font-size: 12px;
  min-width: 130px;
  padding-block: 6px;
}
.extras input[type='number'] {
  width: 90px;
  padding: 6px 8px;
}
.checks label {
  cursor: pointer;
}
.checks input {
  margin: 0;
  accent-color: var(--brand);
}
.catalog {
  overflow: hidden;
}
.catalog .card-heading {
  padding-block: 5px 0;
  min-height: 56px;
}
.tabs {
  border: 0;
}
.table-scroll {
  max-height: clamp(340px, calc(100vh - 420px), 880px);
}
th {
  padding: 0 12px;
  height: 43px;
}
th button {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  gap: 5px;
}
th button:hover {
  color: var(--brand);
}
th .lucide {
  width: 12px;
  height: 12px;
  color: var(--muted);
}
th .brand .lucide {
  color: inherit;
}
td {
  padding: 10px 12px;
}
.fixed-col {
  position: sticky;
  left: 0;
  background: var(--surface);
  z-index: 1;
  padding-left: 14px;
}
th.fixed-col {
  z-index: 2;
  background: var(--flat);
  padding-left: 22px;
}
tr:hover .fixed-col {
  background: var(--flat);
}
.fixed-col .rows {
  gap: 8px;
}
.symbol {
  width: clamp(113px, 10.5vw, 189px);
}
.symbol b {
  font-size: 13.5px;
}
.symbol:hover b {
  color: var(--brand);
}
.symbol small {
  font-size: 11.5px;
  margin-top: 3px;
}
.score {
  font-weight: 615;
  display: inline-flex;
  justify-content: flex-end;
  padding: 3px 6px;
  min-width: 40px;
}
.compare-pick {
  margin-left: 6px;
  flex-shrink: 0;
  accent-color: var(--brand);
}
@media (max-width: 720px) {
  .compare-button .lucide {
    display: none;
  }
  .catalog .card-heading {
    flex-wrap: wrap;
  }
}
.score.high {
  color: var(--brand);
  border-radius: 5px;
  background: var(--brand-bg);
}
.status {
  max-width: 114px;
  font-size: 12px;
  display: inline-block;
}
.catalog-note {
  font-size: 12px;
  color: var(--sub);
  line-height: 1.8;
}
.catalog-note .lucide {
  width: 16px;
  height: 16px;
}
@media (max-width: 720px) {
  .filter-card {
    padding: 13px;
  }
  .scope {
    width: 100%;
    justify-content: space-between;
  }
  .scope button {
    padding: 5px 9px;
    flex: 1;
    font-size: 12px;
  }
  .scope em {
    display: block;
    margin-left: 0;
    font-size: 11px;
  }
  .filter-top .link {
    display: none;
  }
  .filters select {
    width: calc(50% - 6px);
    flex: 1;
  }
  .input-search {
    min-width: 100%;
  }
  .catalog .card-heading {
    padding-block: 7px;
  }
  .table-scroll {
    max-height: 68vh;
  }
  .tabs {
    gap: 13px;
  }
  .tabs > button {
    font-size: 13px;
    padding: 10px 0;
  }
  .catalog .card-heading small {
    display: none;
  }
  .symbol {
    width: 91px;
  }
  .fixed-col {
    padding-left: 6px;
  }
  .fixed-col .rows {
    gap: 4px;
  }
}
</style>
