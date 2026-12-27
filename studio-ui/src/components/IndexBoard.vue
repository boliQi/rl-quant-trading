<script setup lang="ts">
import { computed, ref, shallowRef, watch, onMounted, onUnmounted } from 'vue'
import {
  ArrowDown,
  ArrowUp,
  ChartCandlestick,
  ChartNoAxesCombined,
  Download,
  LoaderCircle,
  TrendingUp,
} from '@lucide/vue'
import { market, active, version, message } from '../state'
import { labels, num, pct, tone } from '../format'
import { api } from '../api'
import { resource, csv, sortValue } from '../data'
import { spans, rebase, type IndexField, type Span } from '../indices'
import { colors, themeChart, axis } from '../charts'
import type { Bar } from '../types'
import ChartFrame from './ChartFrame.vue'
import QuoteChart from './QuoteChart.vue'
import Sparkline from './Sparkline.vue'

const { value: result, error, loading, retry } = resource(api.indices)
const data = computed(() =>
  result.value?.id === version.value && result.value?.market === market.value ? result.value : null,
)
const selected = ref('')
const items = computed(() => data.value?.items || [])
const activeIndex = computed(() => items.value.find((r) => r.code === selected.value) || items.value[0])
const benchmark = computed(() => items.value.find((r) => r.primary))
const fields: Record<IndexField, string> = {
  r1: '涨幅',
  r5: '5 日',
  r20: '20 日',
  r63: '63 日',
  r126: '126 日',
  r252: '252 日',
  ytd: '年内',
}
const field = ref<IndexField>('r1')
const direction = ref(true),
  ordered = ref(false)
const sorted = computed(() => {
  const all = items.value.slice()
  return ordered.value ? all.sort((a, b) => sortValue(a[field.value], b[field.value], direction.value)) : all
})
const compare = ref(false)
const period = ref<Span>(63)
const bars = shallowRef<Bar[]>()
const issue = ref(''),
  pending = ref(false)
const chosen = ref<string[]>([])
const candle = computed(() => (compare.value ? undefined : activeIndex.value))
watch(
  items,
  (v) => {
    if (!v.length) return
    if (!v.some((r) => r.code === selected.value)) selected.value = v[0].code
    chosen.value = v
      .filter((r) => r.date === active.value.asOf && r.code !== '^VIX')
      .slice(0, 4)
      .map((r) => r.code)
  },
  { immediate: true },
)
function toggle(code: string) {
  const i = chosen.value.indexOf(code)
  if (i >= 0) chosen.value.splice(i, 1)
  else if (chosen.value.length < 6) chosen.value.push(code)
}
function startCompare() {
  if (!compare.value && activeIndex.value && !chosen.value.includes(activeIndex.value.code)) {
    chosen.value = chosen.value.slice(0, 5).concat(activeIndex.value.code)
  }
  compare.value = true
}
function choose(code: string) {
  selected.value = code
  if (compare.value) toggle(code)
}
function sortByField() {
  direction.value = true
  ordered.value = true
}
function sort() {
  if (ordered.value) direction.value = !direction.value
  else ordered.value = true
}
function keys(e: KeyboardEvent) {
  if (
    compare.value ||
    !['ArrowDown', 'ArrowUp'].includes(e.key) ||
    e.altKey ||
    e.ctrlKey ||
    e.metaKey ||
    e.shiftKey ||
    document.querySelector('[role=dialog],dialog[open]') ||
    (e.target as HTMLElement)?.closest('input,select,textarea,[contenteditable]')
  )
    return
  if (!sorted.value.length) return
  e.preventDefault()
  const i = sorted.value.findIndex((x) => x.code === selected.value)
  selected.value =
    sorted.value[Math.max(0, Math.min(sorted.value.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)))].code
  document.getElementById('board-' + selected.value)?.scrollIntoView({ block: 'nearest' })
}
onMounted(() => document.addEventListener('keydown', keys))
onUnmounted(() => document.removeEventListener('keydown', keys))
watch(
  candle,
  async (row, _, onCleanup) => {
    const ac = new AbortController()
    onCleanup(() => ac.abort())
    bars.value = undefined
    issue.value = ''
    if (!row) return
    pending.value = true
    try {
      const answer = await api.indexChart(market.value, row.code, ac.signal)
      if (ac.signal.aborted) return
      if (
        answer.id !== version.value ||
        answer.items[0]?.code !== row.code ||
        !answer.chart?.length ||
        answer.chart.at(-1)?.[0] !== row.date
      )
        throw new Error('指数资料已变化，请重新读取')
      bars.value = answer.chart
    } catch (exc) {
      if (!ac.signal.aborted) issue.value = message(exc)
    } finally {
      if (!ac.signal.aborted) pending.value = false
    }
  },
  { immediate: true },
)
const aligned = computed(() =>
  rebase(
    chosen.value.flatMap((code) => items.value.filter((x) => x.code === code)),
    benchmark.value,
    period.value,
    active.value.asOf,
  ),
)
const palette = computed(() => {
  const c = colors()
  return [c.brand, c.gold, c.blue, c.violet, c.red, '#488fa2']
})
const options = computed(() => {
  const theme = themeChart()
  const lines = aligned.value
  return {
    ...theme,
    grid: { top: 24, left: 70, right: 29, bottom: 37 },
    tooltip: { ...theme.tooltip, valueFormatter: (v: number) => pct(v, 2) },
    xAxis: { ...axis(), type: 'category', data: lines.dates, splitLine: { show: false }, boundaryGap: false },
    yAxis: {
      ...axis(),
      type: 'value',
      axisLabel: { color: colors().sub, formatter: (v: number) => pct(v, 1, false, false) },
    },
    series: lines.series.map((line, i) => ({
      type: 'line',
      name: line.item.name,
      data: line.values,
      itemStyle: { color: palette.value[i] },
      lineStyle: { width: 2 },
      showSymbol: false,
      connectNulls: false,
    })),
  }
})
function download() {
  if (compare.value) {
    const x = aligned.value
    csv(
      labels[market.value] + '-指数涨跌对照-' + period.value + '日',
      ['交易日', ...x.series.map((r) => r.item.name + '涨跌')],
      x.dates.map((d, i) => [d, ...x.series.map((r) => r.values[i])]),
    )
  } else if (activeIndex.value && bars.value)
    csv(
      activeIndex.value.name + '-指数日线',
      ['日期', '开盘', '最高', '最低', '收盘', '来源'],
      bars.value.map((b) => [b[0], b[1], b[2], b[3], b[4], activeIndex.value.source]),
    )
}
</script>
<template>
  <div class="card empty" v-if="loading">
    <LoaderCircle class="spin" />
    正在读取指数
  </div>
  <div class="card empty" v-else-if="error || !activeIndex">
    {{ error || '尚未读取指数日线，请先更新行情' }}
    <button class="btn" @click="retry">重新读取</button>
  </div>
  <section v-else class="card indices-board">
    <aside>
      <header class="between">
        <h3 class="title-icon">
          <TrendingUp class="brand" />
          {{ labels[market] }}指数
        </h3>
        <select v-model="field" aria-label="指数区间" @change="sortByField">
          <option v-for="(name, k) in fields" :key="k" :value="k">{{ k === 'r1' ? '当日' : name }}</option>
        </select>
      </header>
      <div class="index-grid headings">
        <button @click="ordered = false">名称 / 代码</button>
        <span>近 40 日</span>
        <span>收盘点位</span>
        <button @click="sort" aria-label="指数按涨幅排序">
          {{ fields[field] }}
          <component v-if="ordered" :is="direction ? ArrowDown : ArrowUp" />
        </button>
      </div>
      <div class="index-scroll">
        <button
          v-for="r in sorted"
          :key="r.code"
          class="index-grid index-line"
          :id="'board-' + r.code"
          :aria-pressed="compare ? chosen.includes(r.code) : selected === r.code"
          :disabled="compare && chosen.length >= 6 && !chosen.includes(r.code)"
          :title="r.name + ' · ' + r.date + ' · ' + r.source"
          @click="choose(r.code)"
        >
          <span>
            <b class="ellipsis">{{ r.name }}</b>
            <small :class="{ warn: r.date !== active.asOf }">
              {{ r.date !== active.asOf ? r.date + ' 旧' : r.code.replace('^', '') }}
            </small>
          </span>
          <Sparkline :class="tone(r.r1)" :values="r.series.slice(-40).map((x) => x[1])" />
          <strong :class="tone(r.r1)">{{ num(r.point) }}</strong>
          <strong :class="tone(r[field])">{{ pct(r[field]) }}</strong>
        </button>
      </div>
      <footer>
        {{
          compare ? '点选 1 至 6 条指数 · 已选 ' + chosen.length : '共 ' + items.length + ' 条 · ↑ ↓ 切换指数'
        }}
        <span v-if="data?.missing.length" class="warn">待补 {{ data.missing.join('、') }}</span>
      </footer>
    </aside>
    <article>
      <header class="between wrap">
        <div class="index-value" v-if="!compare">
          <h3>{{ activeIndex.name }}</h3>
          <strong :class="tone(activeIndex.r1)">{{ num(activeIndex.point) }}</strong>
          <b :class="tone(activeIndex.r1)">{{ pct(activeIndex.r1) }}</b>
          <small :class="{ warn: activeIndex.date !== active.asOf }">{{ activeIndex.date }} 收盘</small>
        </div>
        <h3 v-else>区间相对涨跌</h3>
        <div class="rows">
          <div class="segment compact" role="group" aria-label="指数图表">
            <button :class="{ on: !compare }" @click="compare = false">
              <ChartCandlestick />
              K 线
            </button>
            <button :class="{ on: compare }" @click="startCompare">
              <ChartNoAxesCombined />
              涨跌对照
            </button>
          </div>
          <button
            class="icon"
            :title="compare ? '导出对照' : '导出日线'"
            @click="download"
            :disabled="compare ? !aligned.series.length : !bars"
          >
            <Download />
          </button>
        </div>
      </header>
      <template v-if="!compare">
        <div class="index-metrics">
          <div v-for="k in ['open', 'high', 'low', 'prev'] as const" :key="k">
            {{ { open: '开盘', high: '最高', low: '最低', prev: '昨收' }[k] }}
            <b>{{ num(activeIndex[k]) }}</b>
          </div>
          <div v-for="k in ['r5', 'r20', 'r63', 'ytd'] as const" :key="k">
            {{ fields[k] }}
            <b :class="tone(activeIndex[k])">{{ pct(activeIndex[k]) }}</b>
          </div>
        </div>
        <div class="empty" v-if="issue">
          {{ issue }}
          <button class="link" @click="retry">重新读取</button>
        </div>
        <div class="empty" v-else-if="pending || !bars">
          <LoaderCircle class="spin" />
          正在读取历史点位
        </div>
        <QuoteChart v-else :bars="bars" index-only :name="activeIndex.name" :source="activeIndex.source" />
        <footer>
          <span v-if="activeIndex.code === '^VIX'" class="warn">
            波动率指数反映隐含波动，不能视作股票收益。
          </span>
          收录 {{ activeIndex.start }} – {{ activeIndex.date }} ·
          {{ num(activeIndex.count, 0) }} 条日线。早期点位可能为回溯值或仅有收盘资料。
        </footer>
      </template>
      <template v-else>
        <div class="between wrap compare-head">
          <div class="segment compact">
            <button v-for="n in spans" :key="n" :class="{ on: period === n }" @click="period = n">
              {{ n }} 日
            </button>
          </div>
          <small v-if="aligned.dates.length">{{ aligned.dates[0] }} 至 {{ aligned.dates.at(-1) }}</small>
        </div>
        <template v-if="aligned.series.length">
          <ChartFrame class="relative-chart" label="指数相对涨跌曲线" :options="options" />
          <div class="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>指数</th>
                  <th>区间涨跌</th>
                  <th>最大回撤</th>
                  <th>缺少点位</th>
                  <th>来源</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(s, i) in aligned.series" :key="s.item.code">
                  <td>
                    <i :style="{ background: palette[i] }" />
                    {{ s.item.name }}
                  </td>
                  <td :class="tone(s.net)">{{ pct(s.net) }}</td>
                  <td class="down">{{ pct(s.drawdown) }}</td>
                  <td>{{ s.missing }}</td>
                  <td>{{ s.item.source }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
        <div v-else class="empty">请选择有完整起止点位的指数，或缩短对照区间。</div>
        <footer>
          以{{
            benchmark?.name || '市场基准'
          }}的交易日对齐，首日收盘归零。缺失处断开，区间内缺价不计算回撤。指数涨跌不含持有产品的成本。
          <span v-if="chosen.includes('^VIX')" class="warn">VIX 衡量隐含波动，其变化不能视作股票收益。</span>
          <span v-if="aligned.gaps.length" class="warn">端点缺价，未绘制{{ aligned.gaps.join('、') }}。</span>
        </footer>
      </template>
    </article>
  </section>
</template>
<style src="./index-board.css" scoped></style>
