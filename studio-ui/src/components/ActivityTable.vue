<script setup lang="ts">
import { computed, defineAsyncComponent, ref, shallowRef, watch } from 'vue'
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ArrowUpRight,
  ChartNoAxesCombined,
  ChevronLeft,
  ChevronRight,
  Download,
  LoaderCircle,
  Search,
} from '@lucide/vue'
import type { Activity, ActivityKey, Detail } from '../types'
import { api } from '../api'
import { fields, titles, notes, summary, chartKeys, parts, show, rowTitle } from '../activity'
import { active, market, isWatched, openStock, version, message } from '../state'
import { csv, paginate, sortValue } from '../data'
import { num, safeLink, dt } from '../format'
import { axis, colors, themeChart } from '../charts'
import Pager from './Pager.vue'
import WatchButton from './WatchButton.vue'
const Frame = defineAsyncComponent(() => import('./ChartFrame.vue'))
const props = defineProps<{ detail?: Detail; asOf?: string; frozen?: boolean }>()
const pinned = ref(!!props.frozen)
const m = computed(() => props.detail?.market || market.value)
const ticker = computed(() => props.detail?.facts.symbol || '')
const id = computed(() => props.detail?.id || version.value)
const day = ref(props.asOf || ''),
  retry = ref(0),
  error = ref(''),
  loading = ref(false)
const book = shallowRef<Activity>()
const years = computed(() => [...new Set(book.value?.sheets.map((s) => s.day.slice(0, 4)) || [])])
const anchor = computed(() => book.value?.day.slice(0, 4))
const annual = computed(() => book.value?.sheets.filter((s) => s.day.startsWith(anchor.value || '')) || [])
const at = computed(() => book.value?.sheets.findIndex((s) => s.day === book.value?.day) ?? -1)
function year(value: string) {
  const first = book.value?.sheets.find((s) => s.day.startsWith(value))
  if (first) day.value = first.day
}
function shift(n: number) {
  const target = book.value?.sheets[at.value + n]
  if (target) day.value = target.day
}
function toggleVersion() {
  pinned.value = !pinned.value
  day.value = ''
}
const columns = computed(() => fields[m.value])
const sort = ref<ActivityKey>(fields[m.value][0].key),
  descending = ref(true)
const axisKey = ref<ActivityKey>(chartKeys[m.value])
const sector = ref(''),
  query = ref(''),
  scope = ref(''),
  floor = ref(0)
const focus = ref<number>()
const span = ref(60)
const scroll = ref<HTMLElement>()
watch(id, () => (day.value = ''))
watch(
  [m, id, day, ticker, retry, pinned],
  async ([area, ver, date, symbol], _, onCleanup) => {
    const ac = new AbortController()
    onCleanup(() => ac.abort())
    loading.value = true
    error.value = ''
    focus.value = undefined
    try {
      const result = await api.activity(area, date, symbol, ac.signal, !pinned.value)
      if (ac.signal.aborted) return
      if (result.id !== ver || result.market !== area || (date && result.day !== date))
        throw new Error('数据版本已变化，请重新读取')
      book.value = result
    } catch (e) {
      if (!ac.signal.aborted) error.value = message(e)
    } finally {
      if (!ac.signal.aborted) loading.value = false
    }
  },
  { immediate: true },
)
const head = computed(() => book.value?.sheets.find((d) => d.day === book.value?.day))
const pending = computed(() => book.value?.sheets[0])
const candidates = computed(
  () => new Set([...active.value.plans['5'].items, ...active.value.plans['63'].items].map((p) => p.symbol)),
)
const data = computed(() => book.value?.items || [])
const sectors = computed(() =>
  [...new Set(data.value.map((e) => e.sector))].sort((x, y) => x.localeCompare(y, 'zh-CN')),
)
const listed = computed(() => {
  if (ticker.value) return data.value
  const term = query.value.trim().toLowerCase()
  return data.value
    .filter((x) => {
      if (sector.value && sector.value !== x.sector) return false
      if (scope.value === 'star' && !isWatched(m.value, x.symbol)) return false
      if (scope.value === 'plans' && !candidates.value.has(x.symbol)) return false
      if (m.value === 'us' && floor.value && (x.reported ?? 0) < floor.value) return false
      return !term || [x.symbol, x.name, x.sector].some((v) => v.toLowerCase().includes(term))
    })
    .sort(
      (a, b) => sortValue(a[sort.value], b[sort.value], descending.value) || a.symbol.localeCompare(b.symbol),
    )
})
const { page, size, count, subset } = paginate(() => listed.value, 15)
watch([page, day, sort, descending], () => scroll.value?.scrollTo(0, 0))
const aggregates = computed(() => summary(m.value, listed.value))
const trend = computed(() => {
  const values = new Map(data.value.map((o) => [o.day, o]))
  const gaps = new Set(book.value?.breakAfter)
  const days = (book.value?.sheets || []).slice(0, span.value || undefined)
  const points: { day: string; value: number | null }[] = []
  for (const s of days) {
    points.push({ day: s.day, value: values.get(s.day)?.[axisKey.value] ?? null })
    if (gaps.has(s.day) && s !== days.at(-1)) points.push({ day: '', value: null })
  }
  return points.reverse()
})
watch([span, axisKey], () => (focus.value = undefined))
const pointer = computed(() => (focus.value == null ? trend.value.at(-1) : trend.value[focus.value]))
const field = computed(() => columns.value.find((x) => x.key === axisKey.value)!)
const options = computed(() => {
  const c = colors(),
    theme = themeChart(),
    series = trend.value
  const bars = ['net', 'delta', 'change'].includes(axisKey.value)
  return {
    ...theme,
    grid: { top: 10, bottom: 28, left: 94, right: 20 },
    xAxis: {
      ...axis(),
      type: 'category',
      data: series.map((v) => v.day),
      axisLabel: { ...axis().axisLabel, formatter: (s: string) => s.slice(2) },
      splitLine: { show: false },
    },
    yAxis: {
      ...axis(),
      type: 'value',
      scale: true,
      splitNumber: 3,
      axisLabel: { ...axis().axisLabel, formatter: (v: number) => show(m.value, axisKey.value, v) },
    },
    tooltip: { ...theme.tooltip, valueFormatter: (v: number) => show(m.value, axisKey.value, v, true) },
    series: [
      {
        type: bars ? 'bar' : 'line',
        name: field.value.title,
        data: series.map((v) => v.value),
        connectNulls: false,
        barMaxWidth: 20,
        showSymbol: series.length < 24,
        symbolSize: 5,
        lineStyle: { color: c.brand, width: 2 },
        itemStyle: { color: c.brand },
        areaStyle: bars ? undefined : { color: c.brand, opacity: 0.07 },
      },
    ],
  }
})
function choose(key: ActivityKey) {
  if (sort.value === key) descending.value = !descending.value
  else {
    sort.value = key
    descending.value = true
  }
}
function reset() {
  query.value = sector.value = scope.value = ''
  floor.value = 0
  sort.value = columns.value[0].key
  descending.value = true
}
function save() {
  if (!book.value) return
  const links = new Map(book.value.sheets.map((x) => [x.day, x.url]))
  const captured = new Map(book.value.sheets.map((x) => [x.day, x.fetched]))
  csv(
    (ticker.value || m.value) +
      '-' +
      titles[m.value] +
      '-' +
      (ticker.value ? data.value[0]?.day : book.value.day),
    [
      '日期',
      '股票代码',
      '名称',
      '行业',
      ...columns.value.map((c) => c.title + '（' + c.unit + '）'),
      '对比日期',
      '资料版本',
      '采集时间',
      '来源',
      '来源链接',
    ],
    listed.value.map((o) => [
      o.day,
      o.symbol,
      o.name,
      o.sector,
      ...columns.value.map((c) => o[c.key]),
      o.previous,
      book.value!.archive ? '本机归档' : '快照',
      captured.get(o.day),
      book.value!.source,
      safeLink(links.get(o.day)),
    ]),
  )
}
</script>
<template>
  <section class="finance" :class="{ card: !ticker, single: !!ticker }" :aria-label="titles[m]">
    <div class="between wrap toolbar">
      <div class="rows wrap">
        <h2 class="title-icon">
          <ChartNoAxesCombined />
          {{ titles[m] }}
        </h2>
        <div class="date-steps" v-if="!ticker && book?.sheets.length">
          <select
            v-if="years.length > 1"
            aria-label="选择统计年份"
            :value="anchor"
            :disabled="loading"
            @change="year(($event.target as HTMLSelectElement).value)"
          >
            <option v-for="y in years" :key="y" :value="y">{{ y }} 年</option>
          </select>
          <button
            class="icon sm"
            :disabled="loading || at < 0 || at + 1 >= book.sheets.length"
            @click="shift(1)"
            aria-label="上一统计期"
          >
            <ChevronLeft />
          </button>
          <select
            aria-label="选择统计日"
            :disabled="loading"
            :value="book.day"
            @change="day = ($event.target as HTMLSelectElement).value"
          >
            <option v-for="r in annual" :key="r.day" :value="r.day">
              {{ r.day }} {{ !r.complete ? '· 仅' + parts(r.venues) : '' }}
            </option>
          </select>
          <button class="icon sm" :disabled="loading || at <= 0" @click="shift(-1)" aria-label="下一统计期">
            <ChevronRight />
          </button>
        </div>
        <small v-if="book && !ticker">{{ book.sheets.length }} 期可查</small>
      </div>
      <button class="btn sm" @click="save" :disabled="loading || !!error || !listed.length">
        <Download />
        导出明细
      </button>
    </div>
    <div class="empty" v-if="loading">
      <LoaderCircle class="spin" />
      载入公开数据
    </div>
    <div class="empty" v-else-if="error">
      {{ error }}
      <button class="btn sm" @click="retry++">重试</button>
    </div>
    <template v-else-if="book">
      <div class="intro">
        <span class="origin">
          <a :href="safeLink(book.url)" target="_blank" rel="noopener noreferrer">
            {{ book.source }}
            <ArrowUpRight />
          </a>
          <a
            v-if="!ticker && head && head.url !== book.url"
            :href="safeLink(head.url)"
            target="_blank"
            rel="noopener noreferrer"
          >
            当期文件
            <ArrowUpRight />
          </a>
          <span v-if="head && !ticker">采集于 {{ dt(head.fetched, true) }}（北京）</span>
        </span>
        <p>{{ notes[m] }} 仅供查阅，未纳入评分。历史数据按当前名录匹配，可能缺少旧代码。</p>
        <p v-if="book.breaks" class="warn">
          本机有 {{ book.breaks }} 处统计期间不连续。日期选择仅列已收录期次。
        </p>
        <p v-if="book.different || pinned">
          {{ pinned ? '已切换至行情快照所用版本。' : '本机归档包含快照生成后补查或更正的记录。' }}
          <button class="link" @click="toggleVersion">{{ pinned ? '查看最新归档' : '切回快照' }}</button>
        </p>
        <p
          v-if="m === 'hk' && (book.sheets.at(-1)?.day || '') < '2017-03-15' && book.sheets.length"
          class="warn"
        >
          2017 年 3 月 15 日起申报范围扩大，前后统计不宜直接比较。
        </p>
        <p class="warn" v-if="!ticker && pending && !pending.complete">
          最新的 {{ pending.day }} 仅有{{ parts(pending.venues) }}市数据。{{
            head?.complete
              ? '当前选择的日期包含' + parts(head.venues) + '市数据。'
              : '当前选择仅包含' + parts(head?.venues || '') + '市。'
          }}
        </p>
      </div>
      <div v-if="ticker && day" class="between wrap prior">
        <small>当前查看截至 {{ day }} 的记录</small>
        <button class="link" @click="day = ''">显示最新记录</button>
      </div>
      <p v-if="ticker && data.length && data[0].day !== book.day" class="warn">
        {{ book.day }} 未匹配到这只股票，最近一条记录为 {{ data[0].day }}。缺失值不计为零。
      </p>
      <div v-if="!data.length" class="empty">
        {{
          ticker
            ? '未取得这只股票可核对的记录，缺失值不计为零。'
            : '未取得可用数据，可在数据中心查看来源状态。'
        }}
      </div>
      <template v-else>
        <template v-if="ticker">
          <div class="rows wrap series-bar">
            <select v-model="axisKey" aria-label="资金统计指标">
              <option v-for="col in columns" :key="col.key" :value="col.key">
                {{ col.title }}（{{ col.unit }}）
              </option>
            </select>
            <div class="segment compact" v-if="book.sheets.length > 20">
              <button
                v-for="n in book.sheets.length > 750
                  ? [20, 60, 260, 750, 0]
                  : book.sheets.length > 260
                    ? [20, 60, 260, 0]
                    : [20, 60, 0]"
                :key="n"
                @click="span = n"
                :aria-pressed="span === n"
                :class="{ on: span === n }"
              >
                {{ n === 0 ? '全部' : n + ' 期' }}
              </button>
            </div>
          </div>
          <div class="series" v-if="data.length > 1">
            <div class="between wrap">
              <small>{{ pointer?.day || '统计期不可比' }} · {{ field.title }}</small>
              <strong>
                {{ pointer?.value == null ? '无记录' : show(m, axisKey, pointer.value, true) }}
                {{
                  pointer?.value == null || field.unit === '%' || field.unit === '百分点' ? '' : field.unit
                }}
              </strong>
            </div>
            <Frame :options="options" :label="field.title + '的历史变化'" @cursor="focus = $event" />
          </div>
          <p class="small sub">
            按本机收录的统计日期排列，当前证券代码共
            {{ data.length }} 条记录。日期为统计日，发布可能较晚。变动仅在有相邻可比记录时计算。
            <template v-if="book.breakAfter?.length">折线在缺期或口径变化处断开。</template>
          </p>
        </template>
        <template v-else>
          <div class="filters rows wrap">
            <label class="finder">
              <Search />
              <input v-model="query" type="search" aria-label="搜索资金统计" placeholder="代码、公司或行业" />
            </label>
            <select v-model="sector" aria-label="选择统计行业">
              <option value="">所有行业</option>
              <option v-for="s in sectors" :key="s" :value="s">{{ s }}</option>
            </select>
            <select v-model="scope" aria-label="选择统计范围">
              <option value="">全部股票</option>
              <option value="star">我的自选</option>
              <option value="plans">首页候选</option>
            </select>
            <select v-if="m === 'us'" v-model.number="floor" aria-label="场外成交股数下限">
              <option :value="0">场外成交不限</option>
              <option v-for="n in [1, 10, 100]" :key="n" :value="n * 10000">至少 {{ n }} 万股</option>
            </select>
            <button class="link" @click="reset">重置</button>
            <small>当前筛选 {{ num(listed.length, 0) }} / {{ num(data.length, 0) }} 只</small>
          </div>
          <div v-if="listed.length" class="totals">
            <div v-for="t in aggregates" :key="t.name">
              <span>{{ t.name }}</span>
              <b>
                {{ t.value }}
                <small>{{ t.unit }}</small>
              </b>
            </div>
          </div>
        </template>
        <div class="empty" v-if="!listed.length">
          当前条件下没有结果。
          <button class="btn sm" @click="reset">清除筛选</button>
        </div>
        <div class="table-scroll" v-else ref="scroll">
          <table>
            <thead>
              <tr>
                <th>{{ ticker ? '统计日期' : '代码 / 名称' }}</th>
                <th v-if="!ticker">行业</th>
                <th
                  v-for="c in columns"
                  :key="c.key"
                  :aria-sort="
                    !ticker && sort === c.key ? (descending ? 'descending' : 'ascending') : undefined
                  "
                >
                  <span v-if="ticker">
                    {{ c.title }}
                    <em>{{ c.unit }}</em>
                  </span>
                  <button
                    v-else
                    @click="choose(c.key)"
                    :class="{ current: sort === c.key }"
                    :title="c.title + '（' + c.unit + '）'"
                  >
                    {{ c.title }}
                    <component :is="sort !== c.key ? ArrowUpDown : descending ? ArrowDown : ArrowUp" />
                  </button>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="o in subset"
                :key="o.symbol + o.day"
                :class="{ clickable: !ticker }"
                @click="!ticker && openStock(m, o.symbol, 'activity', undefined, book?.day, pinned)"
              >
                <td v-if="ticker">
                  <a
                    :href="safeLink(book.sheets.find((x) => x.day === o.day)?.url)"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {{ o.day }}
                    <ArrowUpRight />
                  </a>
                </td>
                <td v-else>
                  <div class="rows">
                    <div @click.stop><WatchButton :m="m" :symbol="o.symbol" /></div>
                    <button class="stock" :aria-label="'查看历期 ' + o.symbol">
                      <b class="ellipsis">{{ o.name }}</b>
                      <small>{{ o.symbol }}</small>
                    </button>
                  </div>
                </td>
                <td v-if="!ticker">{{ o.sector }}</td>
                <td
                  v-for="c in columns"
                  :key="c.key"
                  :title="rowTitle(m, c.key, o) + ' · ' + c.unit"
                  :class="{ selected: !ticker && c.key === sort }"
                >
                  {{ show(m, c.key, o[c.key]) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="!ticker" class="foot">
          仅统计当前筛选的证券。{{
            m === 'cn'
              ? '金额为人民币，融券余量为股数。'
              : m === 'hk'
                ? '申报金额为港元，变化按股数计算。'
                : '股数含碎股，变化以百分点计。'
          }}按当前名录匹配代码，日期为统计日。点击股票查看历期明细。
        </div>
        <Pager
          v-if="listed.length"
          v-model:page="page"
          v-model:size="size"
          :count="count"
          :total="listed.length"
        />
      </template>
    </template>
  </section>
</template>
<style scoped>
.date-steps {
  display: flex;
  gap: 4px;
  align-items: center;
  flex-wrap: wrap;
}
.date-steps select {
  max-width: 100%;
  font-size: 12px;
  min-width: 0;
  padding: 6px;
}
.date-steps .icon {
  background: var(--flat);
  border: 1px solid var(--edge);
}
.finance {
  min-width: 0;
  overflow: hidden;
}
.toolbar {
  padding: 18px 20px 12px;
}
.single .toolbar {
  padding: 16px 0 12px;
}
.single p.small,
.prior {
  margin: 10px 0;
}
.intro {
  font-size: 12px;
  line-height: 1.65;
  padding: 0 20px 10px;
  color: var(--sub);
}
.intro p {
  margin: 3px 0 0;
}
.single .intro {
  padding-inline: 0;
}
.origin {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
a {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  color: var(--brand);
}
a:hover {
  text-decoration: underline;
}
a .lucide {
  width: 13px;
  height: 13px;
}
.filters {
  padding: 13px 20px;
  border-top: 1px solid var(--line);
}
.finder {
  display: flex;
  position: relative;
  min-width: 0;
  flex: 1 1 205px;
  max-width: 370px;
}
.finder input {
  width: 100%;
  min-width: 0;
  padding-left: 35px;
}
.finder .lucide {
  position: absolute;
  left: 12px;
  top: 50%;
  transform: translateY(-50%);
  color: var(--sub);
  pointer-events: none;
}
.filters select {
  max-width: 156px;
}
.filters small {
  margin-left: auto;
}
.totals {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  border: 1px solid var(--edge);
  background: var(--flat);
  border-radius: 10px;
  margin: 0 20px 14px;
  row-gap: 10px;
  padding: 13px 0;
}
.totals div {
  padding: 0 16px;
  border-left: 1px solid var(--edge);
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.totals div:first-child {
  border: 0;
}
.totals span {
  color: var(--sub);
  font-size: 12px;
}
.totals b {
  font-size: clamp(16px, 1.35vw, 22px);
  color: var(--ink);
  font-weight: 620;
}
.totals small {
  font-weight: 450;
}
.table-scroll {
  max-height: clamp(350px, calc(100vh - 506px), 720px);
  border-block: 1px solid var(--edge);
}
.single .table-scroll {
  max-height: min(50vh, 415px);
  border: 1px solid var(--edge);
  border-radius: 10px;
}
th,
td {
  padding: 8px 12px;
  font-size: 13px;
}
th {
  font-size: 12px;
}
th button {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 5px 0;
}
th button .lucide {
  width: 13px;
  height: 13px;
}
th .current,
th button:hover {
  color: var(--brand);
}
th em {
  font-style: normal;
  font-size: 11px;
  display: block;
  color: var(--muted);
}
td.selected {
  background: var(--brand-faint);
  color: var(--brand-strong);
  font-weight: 580;
}
td:first-child,
th:first-child {
  position: sticky;
  left: 0;
  box-shadow: 1px 0 var(--line);
}
th:first-child {
  z-index: 2;
}
td:first-child {
  background: var(--surface);
  z-index: 0;
}
tr:hover td:first-child {
  background: var(--flat);
}
.stock {
  display: block;
  text-align: left;
}
.stock b {
  color: var(--ink);
  max-width: 130px;
  font-size: 13px;
}
.stock:hover b {
  color: var(--brand);
}
.foot {
  padding: 11px 20px;
  color: var(--sub);
  font-size: 12px;
}
.series-bar {
  margin: 6px 0 12px;
}
.series {
  border-radius: 10px;
  border: 1px solid var(--edge);
  padding: 10px 0 0;
}
.series .between {
  padding: 0 14px;
}
.series strong {
  color: var(--brand);
  font-size: 16px;
}
.series .chart-frame {
  height: 190px;
}
@media (max-width: 910px) {
  .totals {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .totals div:nth-child(3) {
    border: 0;
  }
  .filters,
  .toolbar,
  .intro,
  .foot {
    padding-inline: 12px;
  }
  .totals {
    margin-inline: 12px;
  }
  .totals div {
    padding: 0 10px;
  }
  th,
  td {
    padding-inline: 8px;
  }
}
</style>
