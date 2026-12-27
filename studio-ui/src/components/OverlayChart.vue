<script setup lang="ts">
import { computed, shallowRef, ref, watch, nextTick } from 'vue'
import { Plus, X, Download, Star, Search } from '@lucide/vue'
import { market, version, message, isWatched } from '../state'
import { code, num, pct, tone } from '../format'
import { csv } from '../data'
import { colors, themeChart, axis } from '../charts'
import { api } from '../api'
import {
  frame,
  align,
  lengths,
  periods,
  values,
  type Mode,
  type Period,
  type OverlayReport,
} from '../overlay'
import type { Stock, Num } from '../types'
import ChartFrame from './ChartFrame.vue'

const props = defineProps<{ symbol: string; listing: Stock[] }>()
const peers = ref<string[]>([])
const modes: Mode[] = ['涨跌幅', '相对大盘', '回撤']
const mode = ref<Mode>('涨跌幅')
const period = ref<Period>('63日')
const query = ref(''),
  group = ref<'同行' | '自选' | '全部'>('同行')
const from = ref(''),
  to = ref('')
const picker = ref(false),
  field = ref<HTMLInputElement>(),
  focus = ref(0)
const report = shallowRef<OverlayReport>(),
  retry = ref(0),
  error = ref('')
const cursor = ref<number>()
const instruments = computed(() => new Map(props.listing.map((s) => [s.symbol, s])))
const sector = computed(() => instruments.value.get(props.symbol)?.sector)
const symbols = computed(() => [props.symbol, ...peers.value])
const palette = computed(() => {
  const c = colors()
  return [c.brand, c.gold, c.blue, c.violet, c.red]
})
const key = (s: string) => s.toLowerCase().replace(/[\s.\-_]/g, '')
const suggestions = computed(() => {
  const q = key(query.value)
  const score = (s: Stock) => (q && (key(s.symbol).startsWith(q) || key(s.name).startsWith(q)) ? 1 : 0)
  return props.listing
    .filter((s) => {
      if (symbols.value.includes(s.symbol)) return false
      if (q) return [s.name, s.symbol, s.search || ''].some((v) => key(v).includes(q))
      if (group.value === '同行') return !!sector.value && sector.value === s.sector
      if (group.value === '自选') return isWatched(market.value, s.symbol)
      return true
    })
    .sort(
      (a, b) => score(b) - score(a) || (b.amount || 0) - (a.amount || 0) || a.symbol.localeCompare(b.symbol),
    )
    .slice(0, 10)
})
function openPicker() {
  picker.value = !picker.value
  if (!picker.value) return
  query.value = ''
  group.value = sector.value ? '同行' : '全部'
  if (!suggestions.value.length) group.value = '全部'
  focus.value = 0
  void nextTick(() => field.value?.focus())
}
function showGroup(g: '同行' | '自选' | '全部') {
  query.value = ''
  group.value = g
}
function select(item?: Stock) {
  if (!item || peers.value.length >= 3 || symbols.value.includes(item.symbol)) return
  peers.value = [...peers.value, item.symbol]
  picker.value = false
}
const menu = ref<HTMLDivElement>()
function leave(e: FocusEvent) {
  if (!menu.value?.contains(e.relatedTarget as Node | null)) picker.value = false
}
function step(direction: number) {
  const size = suggestions.value.length
  focus.value = size ? (focus.value + size + direction) % size : 0
  void nextTick(() => menu.value?.querySelector('.highlighted')?.scrollIntoView({ block: 'nearest' }))
}
watch([query, group], () => {
  focus.value = 0
})
watch(
  [market, version, symbols, retry],
  async ([m, id, tickers], _, clean) => {
    report.value = undefined
    error.value = ''
    if (!id) return
    const controller = new AbortController()
    clean(() => controller.abort())
    try {
      const data = await api.overlay(m, tickers, controller.signal)
      if (controller.signal.aborted) return
      if (
        data.id !== id ||
        data.market !== m ||
        data.stocks.map((s) => s.symbol).join(',') !== tickers.join(',')
      )
        throw Error('行情版本变化，请重新读取')
      report.value = data
    } catch (e) {
      if (!controller.signal.aborted) error.value = message(e)
    }
  },
  { immediate: true },
)

const base = computed(() => report.value && frame(report.value))
const result = computed(() => base.value && align(base.value, period.value, from.value, to.value))
watch([result, mode], () => {
  cursor.value = undefined
})
function span(p: Period) {
  if (p === '自定' && period.value !== '自定') {
    from.value = result.value?.first || base.value?.dates[0] || ''
    to.value = result.value?.last || base.value?.dates.at(-1) || ''
  }
  period.value = p
}
const idx = computed(() => cursor.value ?? (result.value?.days.length || 0) - 1)
const stamp = computed(() => result.value?.days[idx.value])
const missing = computed(() =>
  report.value?.stocks
    .filter((s) => !s.points.length)
    .map((s) => s.name)
    .join('、'),
)
const stale = computed(
  () => !!report.value && report.value.stocks[0].points.at(-1)?.[0] !== report.value.asOf,
)
const points = (v: Num | undefined) => (v == null ? '—' : num(v * 100, 2, true))
const diff = (v: Num | undefined) => (v == null ? '—' : num(v * 100, 2, true) + ' 个百分点')
const format = (v: Num | undefined) => (mode.value === '相对大盘' ? diff(v) : pct(v))
const notes: Record<Mode, string> = {
  涨跌幅: '共同起点收盘归零，按收盘价累计涨跌。',
  相对大盘: '个股累计涨跌幅减去同期大盘涨跌幅，单位为百分点。',
  回撤: '相对区间内各自此前最高收盘价的跌幅。',
}
const note = computed(() => notes[mode.value] + ' 缺价断开，缺失日不估算。')
const options = computed(() => {
  const v = result.value
  if (!v) return {}
  const theme = themeChart(),
    c = colors()
  const suffix = mode.value === '相对大盘' ? '' : '%'
  return {
    ...theme,
    tooltip: {
      ...theme.tooltip,
      showContent: false,
      axisPointer: { type: 'line', lineStyle: { color: c.sub, type: 'dashed' } },
    },
    grid: { left: 10, right: 72, top: 12, bottom: 34, outerBoundsMode: 'none' },
    xAxis: {
      ...axis(),
      type: 'category',
      data: v.days,
      boundaryGap: false,
      axisLabel: {
        ...axis().axisLabel,
        alignMinLabel: 'left',
        alignMaxLabel: 'right',
        showMinLabel: true,
        showMaxLabel: true,
        formatter: (s: string) => (v.days.length < 240 ? s.slice(5) : s.slice(0, 7)),
      },
    },
    yAxis: {
      ...axis(),
      type: 'value',
      position: 'right',
      splitNumber: 5,
      axisLabel: {
        ...axis().axisLabel,
        formatter: (v: number) => num(v * 100, Math.abs(v) < 0.01 ? 2 : 1) + suffix,
      },
    },
    series: v.lines.map((line, i) => ({
      type: 'line',
      name: line.strip.symbol,
      data: values(line, mode.value),
      showSymbol: v.days.length <= 10,
      symbolSize: 5,
      connectNulls: false,
      lineStyle: { color: palette.value[i], type: i === 1 ? 'dashed' : 'solid', width: i ? 1.6 : 2.25 },
      itemStyle: { color: palette.value[i] },
      smooth: false,
      emphasis: { disabled: true },
      ...(i === 0 && mode.value !== '相对大盘'
        ? {
            markLine: {
              symbol: 'none',
              label: { show: false },
              silent: true,
              lineStyle: { color: c.index, width: 1 },
              data: [{ yAxis: 0 }],
            },
          }
        : {}),
    })),
  }
})
function download() {
  const item = result.value
  if (!item) return
  const columns = item.lines.map((l) => l.strip.name + ' ' + l.strip.symbol)
  csv(
    props.symbol + '-叠加-' + item.days[0] + '-' + item.days.at(-1),
    ['收盘日期', ...columns.flatMap((n) => [n + ' 累计涨跌 (%)', n + ' 相对大盘 (百分点)', n + ' 回撤 (%)'])],
    item.days.map((day, i) => [
      day,
      ...item.lines.flatMap((l) =>
        [l.changes[i], l.spreads[i], l.losses[i]].map((x) => (x == null ? null : +(100 * x).toFixed(6))),
      ),
    ]),
  )
}
</script>
<template>
  <section class="overlay-pane" aria-label="叠加对比">
    <div class="overlay-actions">
      <div role="group" aria-label="比较指标" class="seg">
        <button v-for="item in modes" :key="item" :aria-pressed="mode === item" @click="mode = item">
          {{ item }}
        </button>
      </div>
      <div role="group" aria-label="比较窗口" class="seg periods">
        <button
          v-for="p in periods"
          :key="p"
          :aria-pressed="period === p"
          :title="
            lengths[p]
              ? '近 ' + lengths[p] + ' 个交易日的涨跌，含前一日收盘'
              : p === '年初'
                ? '自上年最后收盘日起'
                : '按共同可核验日计算'
          "
          @click="span(p)"
        >
          {{ p }}
        </button>
      </div>
      <button
        class="icon"
        aria-label="导出叠加对比"
        title="导出当前区间全部指标 CSV"
        :disabled="!result"
        @click="download"
      >
        <Download />
      </button>
    </div>
    <div v-if="period === '自定'" class="dates">
      <input
        v-model="from"
        type="date"
        aria-label="叠加起始日"
        :min="base?.dates[0]"
        :max="to || base?.dates.at(-1)"
      />
      至
      <input
        v-model="to"
        type="date"
        aria-label="叠加结束日"
        :min="from || base?.dates[0]"
        :max="base?.dates.at(-1)"
      />
      <span>按所选区间内的共同交易日计算</span>
    </div>
    <div class="overlay-legend">
      <div
        v-if="peers.length < 3"
        ref="menu"
        class="instrument-menu"
        @keydown.esc.stop.prevent="picker = false"
        @focusout="leave"
      >
        <button class="add-peer" :aria-expanded="picker" @click="openPicker" title="可加三只同市场股票">
          <Plus />
          添加对比
        </button>
        <div class="menu" v-if="picker" @mousedown.prevent>
          <div class="field">
            <Search />
            <input
              ref="field"
              type="search"
              maxlength="60"
              v-model="query"
              aria-label="搜索对比股票"
              placeholder="搜索本市场代码 / 名称 / 拼音"
              @keydown.up.stop.prevent="step(-1)"
              @keydown.down.stop.prevent="step(1)"
              @keydown.enter.stop.prevent="!$event.isComposing && select(suggestions[focus])"
            />
          </div>
          <div class="seg">
            <button
              v-for="g of ['同行', '自选', '全部'] as const"
              :key="g"
              :aria-pressed="!query && group === g"
              @click="showGroup(g)"
            >
              {{ g }}
            </button>
            <small>{{ query ? '匹配结果' : group === '同行' ? sector : '按成交额排序' }}</small>
          </div>
          <div class="choices">
            <button
              v-for="(s, i) in suggestions"
              :class="{ highlighted: focus === i }"
              :key="s.symbol"
              @click="select(s)"
              :aria-label="'加入对比 ' + s.symbol"
            >
              <b>{{ code(s.symbol) }}</b>
              <span>{{ s.name }}</span>
              <Star v-if="isWatched(market, s.symbol)" />
              <Plus v-else />
            </button>
            <p v-if="!suggestions.length">没有可选股票，试试直接搜索代码。</p>
          </div>
        </div>
      </div>
      <div v-if="!result && peers.length" class="chips">
        <button
          v-for="s in peers"
          :key="s"
          :aria-label="'移除对比 ' + s"
          @click="peers = peers.filter((v) => v !== s)"
        >
          {{ instruments.get(s)?.name || s }}
          <X />
        </button>
      </div>
      <template v-if="result">
        <div
          class="value"
          v-for="(l, i) in result.lines"
          :key="l.strip.symbol"
          :title="
            [
              l.strip.name,
              l.strip.symbol,
              l.strip.source || '基准指数',
              '缺 ' + l.missing + ' 日',
              '区间最大回撤 ' + pct(l.worst),
            ].join(' · ')
          "
        >
          <i :class="{ dashed: i === 1 }" :style="{ borderColor: palette[i] }"></i>
          <span>{{ l.strip.name }}</span>
          <b :class="tone(values(l, mode)[idx])">
            {{ mode === '相对大盘' ? points(values(l, mode)[idx]) : pct(values(l, mode)[idx]) }}
          </b>
          <button
            v-if="i > 1"
            :aria-label="'移除对比 ' + l.strip.symbol"
            @click="peers = peers.filter((v) => v !== l.strip.symbol)"
          >
            <X />
          </button>
        </div>
      </template>
    </div>
    <div v-if="error" class="hold">
      {{ error }}
      <button class="link" @click="retry++">重试</button>
    </div>
    <div v-else-if="!report" class="hold" role="status">正在核对收盘日期…</div>
    <div v-else-if="!result" class="hold">
      <b>{{ missing ? missing + ' 暂无可比行情' : '这个区间不足两个共同收盘日' }}</b>
      <span>可扩大日期范围或移除部分股票。缺少的价格不会用前一日填补。</span>
    </div>
    <template v-else>
      <div class="range" :class="{ warning: result.clipped || result.partial || stale }">
        <b>{{ stamp }}</b>
        <span v-if="mode === '相对大盘'">百分点</span>
        <span v-if="stale">主股无当日成交</span>
        <span v-if="result.partial">历史不足整段</span>
        <span v-if="result.clipped" :title="result.first + ' 至 ' + result.last">起止已收窄</span>
        <span class="aligned">
          {{ result.days[0] }} 至 {{ result.days.at(-1) }} · 共同 {{ num(result.matched, 0) }} /
          {{ num(result.days.length, 0) }} 日
        </span>
      </div>
      <div class="overlay-canvas">
        <ChartFrame
          :key="mode"
          class="overlay-chart"
          :options="options"
          :label="'同日叠加 · ' + mode"
          @cursor="cursor = $event"
        />
      </div>
      <div class="overlay-bottom">
        <span>
          主股{{ mode }}
          <b :class="tone(values(result.lines[0], mode)[idx])">
            {{ format(values(result.lines[0], mode)[idx]) }}
          </b>
        </span>
        <span v-if="mode !== '相对大盘'">
          涨幅差
          <b :class="tone(result.lines[0].spreads[idx])">{{ diff(result.lines[0].spreads[idx]) }}</b>
        </span>
        <span v-if="mode !== '回撤'">
          区间最大回撤
          <b :class="tone(result.lines[0].worst)">{{ pct(result.lines[0].worst) }}</b>
        </span>
        <span v-if="result.matched < result.days.length" class="warning">存在缺价</span>
        <small>{{ note }}</small>
      </div>
    </template>
  </section>
</template>
<style scoped src="./overlay-chart.css"></style>
