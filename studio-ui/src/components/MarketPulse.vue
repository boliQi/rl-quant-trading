<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, ref, watch } from 'vue'
import {
  ArrowUpRight,
  ArrowDown,
  ArrowUp,
  ChartCandlestick,
  ChartColumn,
  LayoutGrid,
  LoaderCircle,
  SlidersHorizontal,
  X,
  Download,
} from '@lucide/vue'
import { api } from '../api'
import { axis, colors, themeChart } from '../charts'
import { resource, sortValue, csv } from '../data'
import { amount, num, pct, price, tone, benchmarks, code } from '../format'
import { active, market, viewQuote, openStock, openSector, version, openRotation } from '../state'
import { periods, universe, groups, distribution, binOf, tiles, type WindowKey } from '../pulse'
import type { Stock, Num } from '../types'
import WatchButton from './WatchButton.vue'
const Frame = defineAsyncComponent(() => import('./ChartFrame.vue'))
const { value: book, error, retry, loading } = resource(api.stocks)
const stocks = computed(() =>
  book.value?.id === version.value && book.value.market === market.value
    ? universe(book.value.items, active.value.asOf)
    : [],
)
const period = ref<WindowKey>('change'),
  sector = ref(''),
  bucket = ref<number>()
const list = ref<HTMLElement>(),
  heat = ref<HTMLElement>()
const box = ref([690, 320]),
  hover = ref(''),
  view = ref<'bars' | 'index'>('bars'),
  span = ref(120)
const field = ref<'amount' | 'change' | 'r5' | 'r20' | 'r63' | 'short' | 'long'>('amount')
const desc = ref(true),
  page = ref(1)
const palette = computed(colors)
const groupList = computed(() => groups(stocks.value, period.value))
const current = computed(() => groupList.value.find((v) => v.name === sector.value))
const subset = computed(() =>
  sector.value ? stocks.value.filter((v) => v.sector === sector.value) : stocks.value,
)
const bins = computed(() => distribution(subset.value))
const highest = computed(() => Math.max(1, ...bins.value.map((x) => x.count)))
const filtered = computed(() =>
  subset.value.filter((v) => bucket.value == null || binOf(v.change!) === bucket.value),
)
const rankKeys = {
  amount: '成交额',
  change: '涨跌幅',
  r5: '5 日涨跌',
  r20: '20 日涨跌',
  r63: '63 日涨跌',
  short: '短期分',
  long: '长期分',
}
const ranked = computed(() =>
  filtered.value
    .filter((v) => v[field.value] != null)
    .sort(
      (a, b) =>
        sortValue(a[field.value], b[field.value], desc.value) ||
        sortValue(a.amount, b.amount) ||
        a.symbol.localeCompare(b.symbol),
    ),
)
const pages = computed(() => Math.max(1, Math.ceil(ranked.value.length / 50)))
const shown = computed(() => ranked.value.slice((page.value - 1) * 50, page.value * 50))
const rects = computed(() => {
  const [w, h] = box.value
  const leaders = groupList.value.slice(0, w < 490 ? 16 : 28)
  for (let n = leaders.length; n >= 1; n--) {
    const layout = tiles(leaders.slice(0, n), w, h)
    if (n <= 5 || layout.every((v) => v.w >= Math.min(w / 6, 62) && v.h >= 40)) return layout
  }
  return []
})
const peek = computed(() => groupList.value.find((v) => v.name === hover.value) || current.value)
function color(change: Num) {
  const c = palette.value,
    periodMax = { change: 0.06, r5: 0.09, r20: 0.16, r63: 0.28 }[period.value]
  if (change == null) return { background: c.soft, color: c.sub }
  const heat = Math.min(1, Math.abs(change) / periodMax)
  const paint = change > 0 ? c.up : change < 0 ? c.down : c.index
  const fraction = 0.2 + heat * 0.78
  const rgb = [1, 3, 5].map((n) => {
    const channel = (v: string) => parseInt(v.slice(n, n + 2), 16)
    return Math.round(channel(paint) * fraction + channel(c.surface) * (1 - fraction))
  })
  const luminance = rgb
    .map((x) => x / 255)
    .reduce(
      (s, c, i) =>
        s + [0.2126, 0.7152, 0.0722][i] * (c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4)),
      0,
    )
  return { background: 'rgb(' + rgb.join(',') + ')', color: luminance < 0.18 ? '#fff' : '#071620' }
}
function boxStyle(r: (typeof rects.value)[number]) {
  return {
    ...color(r.median),
    top: r.y + 'px',
    left: r.x + 'px',
    width: r.w + 'px',
    height: r.h + 'px',
    fontSize: (r.w < 105 || r.h < 65 ? 11 : r.w > 180 && r.h > 92 ? 15 : 12) + 'px',
  }
}
function chooseSector(name: string) {
  sector.value = sector.value === name ? '' : name
  bucket.value = undefined
}
function selectBin(i: number) {
  bucket.value = bucket.value === i ? undefined : i
  if (bucket.value != null) {
    field.value = 'change'
    desc.value = i >= 6
  }
}
function reset() {
  sector.value = ''
  bucket.value = undefined
  hover.value = ''
}
function resetList() {
  reset()
  selectRank('amount')
}
function selectRank(k: typeof field.value, down = true) {
  field.value = k
  desc.value = down
}
function asRank(stock: Stock) {
  const v = stock[field.value]
  if (field.value === 'amount') return amount(v, 2)
  if (['short', 'long'].includes(field.value)) return num(v, 1)
  return pct(v, 2, field.value === 'change')
}
function exportBook() {
  csv(
    active.value.name + '-' + (sector.value || '成交股') + '-' + active.value.asOf,
    [
      '日期',
      '股票代码',
      '名称',
      '行业',
      '收盘',
      '当日涨跌幅（%）',
      '成交额',
      '币种',
      '5 日收益率',
      '20 日收益率',
      '63 日收益率',
      '短期分',
      '长期分',
    ],
    ranked.value.map((v) => [
      v.date,
      v.symbol,
      v.name,
      v.sector,
      v.price,
      v.change,
      v.amount,
      active.value.currency,
      v.r5,
      v.r20,
      v.r63,
      v.short,
      v.long,
    ]),
  )
}
let resize: ResizeObserver | undefined
watch(
  heat,
  (node) => {
    resize?.disconnect()
    if (!node) return
    resize = new ResizeObserver((entries) => {
      const r = entries[0].contentRect
      if (r.width > 0 && r.height > 0) box.value = [r.width, r.height]
    })
    resize.observe(node)
  },
  { flush: 'post' },
)
onBeforeUnmount(() => resize?.disconnect())
watch([market, version], () => {
  reset()
  field.value = 'amount'
  desc.value = true
})
watch([sector, bucket, field, desc], () => {
  page.value = 1
  list.value?.scrollTo(0, 0)
})
watch(page, () => list.value?.scrollTo(0, 0))
const trend = computed(() => {
  const c = palette.value,
    idx = active.value.index,
    values = idx.series.slice(-span.value)
  const theme = themeChart()
  return {
    ...theme,
    grid: { left: 65, right: 20, top: 10, bottom: 26 },
    xAxis: {
      ...axis(),
      type: 'category',
      data: values.map((v) => v[0]),
      boundaryGap: false,
      splitLine: { show: false },
      axisLabel: { ...axis().axisLabel, formatter: (d: string) => d.slice(5) },
    },
    yAxis: { ...axis(), type: 'value', scale: true, splitNumber: 3 },
    series: [
      {
        name: idx.name,
        type: 'line',
        data: values.map((v) => v[1]),
        showSymbol: false,
        lineStyle: { width: 1.8, color: c.brand },
        itemStyle: { color: c.brand },
        areaStyle: { color: c.brand, opacity: 0.09 },
      },
    ],
  }
})
</script>
<template>
  <div v-if="loading" class="empty">
    <LoaderCircle class="spin" />
    载入市场全景
  </div>
  <div v-else-if="error" class="empty">
    {{ error }}
    <button class="btn" @click="retry">重试</button>
  </div>
  <div v-else class="market-pulse" aria-label="市场全景">
    <div class="panes">
      <section class="pulse-card overview">
        <header>
          <h3>
            <ChartColumn />
            市场概况
          </h3>
          <div class="segment compact">
            <button :class="{ on: view === 'bars' }" @click="view = 'bars'">涨跌分布</button>
            <button :class="{ on: view === 'index' }" @click="view = 'index'">指数走势</button>
          </div>
        </header>
        <template v-if="view === 'bars'">
          <div class="summary">
            <b>{{ sector || '全部成交股' }} · {{ num(subset.length, 0) }} 只</b>
            <span class="up">涨 {{ num(subset.filter((v) => v.change! > 0).length, 0) }}</span>
            <span class="muted">平 {{ num(bins[6].count, 0) }}</span>
            <span class="down">跌 {{ num(subset.filter((v) => v.change! < 0).length, 0) }}</span>
            <small>涨跌幅 %</small>
          </div>
          <div class="distribution" aria-label="按当日涨跌幅筛选">
            <button
              v-for="b in bins"
              :key="b.id"
              :disabled="!b.count"
              :title="b.caption + ' · ' + b.count + ' 只'"
              :aria-label="b.caption + ' ' + b.count + ' 只'"
              :aria-pressed="bucket === b.id"
              :class="tone(b.id - 6)"
              @click="selectBin(b.id)"
            >
              <b>{{ num(b.count, 0) }}</b>
              <i :style="{ height: Math.max(b.count ? 3 : 1, (b.count / highest) * 72) + '%' }"></i>
              <span>{{ b.label }}</span>
            </button>
          </div>
          <footer>
            <span>点击柱形筛选榜单</span>
            <span>
              成交额 {{ amount(current?.weight ?? active.breadth.amount, 2) }} {{ active.currency }}
            </span>
          </footer>
        </template>
        <template v-else>
          <div class="summary">
            <b>{{ benchmarks[market] }}</b>
            <span v-for="k in ['r5', 'r20', 'r63'] as const" :key="k">
              {{ periods[k] }}
              <strong :class="tone(active.index[k])">{{ pct(active.index[k]) }}</strong>
            </span>
            <select v-model="span" aria-label="指数时间范围">
              <option v-for="n in [20, 60, 120, 250]" :key="n" :value="n">近 {{ n }} 日</option>
            </select>
          </div>
          <Frame :options="trend" :label="benchmarks[market] + '收盘走势'" />
          <footer>
            <span>20 日均线 {{ num(active.index.ma20) }} · 60 日均线 {{ num(active.index.ma60) }}</span>
            <span>截至 {{ active.asOf }}</span>
          </footer>
        </template>
      </section>
      <section class="pulse-card sectors">
        <header>
          <h3>
            <LayoutGrid />
            行业热力图
            <button class="link to-rotation" title="查看板块轮动 (F9)" @click="openRotation">轮动 ↗</button>
          </h3>
          <div class="segment compact">
            <button
              v-for="(v, k) in periods"
              :key="k"
              :class="{ on: k === period }"
              @click="period = k"
              :aria-label="'热力图' + v"
            >
              {{ v }}
            </button>
          </div>
        </header>
        <div class="heat" ref="heat" @mouseleave="hover = ''">
          <button
            v-for="r in rects"
            :key="r.name"
            :style="boxStyle(r)"
            :title="r.name + ' · ' + r.n + ' 只有数据 · ' + pct(r.median) + ' · 成交 ' + amount(r.weight)"
            :aria-label="'筛选行业 ' + r.name"
            :aria-pressed="r.name === sector"
            @click="chooseSector(r.name)"
            @mouseenter="hover = r.name"
            @focus="hover = r.name"
            @blur="hover = ''"
          >
            <b>{{ r.name }}</b>
            <span v-if="r.h >= 39 && r.w >= 43">{{ pct(r.median, r.w < 62 ? 1 : 2) }}</span>
            <small v-if="r.h > 90 && r.w > 100">{{ amount(r.weight, 1) }}</small>
          </button>
          <div v-if="!rects.length" class="empty">暂无有效行业样本</div>
        </div>
        <footer v-if="peek">
          <span>
            {{ peek.name }} · {{ periods[period] }}涨跌中位数
            <b :class="tone(peek.median)">{{ pct(peek.median) }}</b>
          </span>
          <span>可用 {{ peek.n }} / {{ peek.count }} 只 · 成交 {{ amount(peek.weight, 2) }}</span>
        </footer>
        <footer v-else>
          <span>按行业成交额取前 {{ rects.length }} 位 · 面积为当日成交额</span>
          <span>颜色为{{ periods[period] }}涨跌中位数</span>
        </footer>
      </section>
    </div>
    <section class="pulse-card ranking">
      <header>
        <h3>
          <SlidersHorizontal />
          行情排行
        </h3>
        <select v-model="sector" @change="bucket = undefined" aria-label="排行行业">
          <option value="">全部行业</option>
          <option v-for="v in groupList" :key="v.name" :value="v.name">{{ v.name }} ({{ v.count }})</option>
        </select>
        <button
          class="icon sm"
          title="导出当前榜单"
          aria-label="导出当前榜单"
          @click="exportBook"
          :disabled="!ranked.length"
        >
          <Download />
        </button>
      </header>
      <div class="rank-bar">
        <button :class="{ on: field === 'amount' && desc }" @click="selectRank('amount')">成交榜</button>
        <button :class="{ on: field === 'change' && desc }" @click="selectRank('change')">涨幅榜</button>
        <button :class="{ on: field === 'change' && !desc }" @click="selectRank('change', false)">
          跌幅榜
        </button>
        <select v-model="field" @change="desc = true" aria-label="自选排行指标">
          <option v-for="(v, k) in rankKeys" :key="k" :value="k">{{ v }}</option>
        </select>
      </div>
      <div class="filter-info" v-if="sector || bucket != null">
        <span class="ellipsis">{{ sector }}{{ bucket != null ? ' ' + bins[bucket].caption : '' }}</span>
        <button v-if="sector" class="link" @click="openSector(sector)">
          同行
          <ArrowUpRight />
        </button>
        <button @click="reset" aria-label="清空排行筛选">
          <X />
          重置
        </button>
      </div>
      <div class="rank-head">
        <span>股票 / 行业</span>
        <span>收盘</span>
        <span v-if="field !== 'change'">涨幅</span>
        <span v-else>成交额</span>
        <button @click="desc = !desc" aria-label="反转排行顺序">
          {{ rankKeys[field] }}
          <ArrowDown v-if="desc" />
          <ArrowUp v-else />
        </button>
        <span>自选</span>
      </div>
      <div class="scroll-rank" ref="list">
        <div class="rank-item" v-for="v in shown" :key="v.symbol">
          <button
            @click="viewQuote(market, v.symbol)"
            :aria-label="'查看行情 ' + v.symbol"
            :title="'进入 ' + v.name + ' 个股行情'"
          >
            <div>
              <b class="ellipsis">{{ v.name }}</b>
              <small class="ellipsis">{{ code(v.symbol) }} · {{ v.sector }}</small>
            </div>
            <span :class="tone(v.change)">{{ price(v.price, market) }}</span>
            <span v-if="field !== 'change'" :class="tone(v.change)">{{ pct(v.change, 2, true) }}</span>
            <span v-else>{{ amount(v.amount) }}</span>
            <b :class="['change', 'r5', 'r20', 'r63'].includes(field) ? tone(v[field]) : ''">
              {{ asRank(v) }}
            </b>
          </button>
          <WatchButton :m="market" :symbol="v.symbol" />
        </div>
        <div class="empty" v-if="!shown.length">
          此范围没有可用数据
          <button class="link" @click="resetList">查看全部成交股</button>
        </div>
      </div>
      <div class="rank-pager">
        <span>共 {{ num(ranked.length, 0) }} 只</span>
        <button @click="page--" :disabled="page === 1">上一页</button>
        <span>{{ page }} / {{ pages }}</span>
        <button @click="page++" :disabled="page >= pages">下一页</button>
      </div>
      <footer>
        <span>仅收盘有成交且涨幅有效的股票</span>
        <button v-if="shown.length" class="link" @click="openStock(market, shown[0].symbol, 'facts')">
          <ChartCandlestick />
          首位资料
        </button>
      </footer>
    </section>
  </div>
</template>
<style scoped src="./pulse.css"></style>
