<script setup lang="ts">
import { computed, ref, watch, onMounted, onUnmounted, defineAsyncComponent } from 'vue'
import { RotateCcw, ZoomIn, ZoomOut, PencilRuler, CalendarDays, Ruler } from '@lucide/vue'
import { amount, num, pct, price, tone } from '../format'
import { colors, themeChart, axis } from '../charts'
import { market, dark } from '../state'
import {
  aggregate,
  indicator,
  overlays,
  type Period,
  type Overlay,
  type Study,
  type Curve,
} from '../technical'
import type { Bar, SessionCount, Stock } from '../types'
import ChartFrame from './ChartFrame.vue'
import ChartNotes from './ChartNotes.vue'
import BarInterval from './BarInterval.vue'
import type { TapeNote, Bounds } from '../tape'

const props = defineProps<{
  bars: Bar[]
  name: string
  symbol?: string
  listing?: Stock[]
  indexOnly?: boolean
  basis?: string
  limitHistory?: boolean
  detached?: boolean
  focusDay?: string
  notes?: TapeNote[]
  highlight?: string
  source?: string
  full?: boolean
  loading?: boolean
}>()
const SessionChart = defineAsyncComponent(() => import('./SessionChart.vue'))
const OverlayChart = defineAsyncComponent(() => import('./OverlayChart.vue'))
const comparing = ref(false)
const session = ref<SessionCount>()
const sessions: SessionCount[] = [1, 5]
function switchMode(n?: SessionCount) {
  session.value = n
  comparing.value = n == null && !comparing.value
}
function toggle(e: KeyboardEvent) {
  if (
    !props.symbol ||
    e.ctrlKey ||
    e.metaKey ||
    e.altKey ||
    e.shiftKey ||
    e.key !== 'F5' ||
    e.repeat ||
    document.querySelector('[role=dialog],dialog[open],.drawer') ||
    (e.target instanceof HTMLElement && e.target.closest('input,textarea,select,[contenteditable=true]'))
  )
    return
  e.preventDefault()
  comparing.value = false
  session.value = session.value ? undefined : 1
}
onMounted(() => window.addEventListener('keydown', toggle))
onUnmounted(() => window.removeEventListener('keydown', toggle))
watch(
  () => props.symbol,
  () => {
    session.value = undefined
    comparing.value = false
  },
)
defineEmits<{ history: [] }>()
const periods: Period[] = ['日K', '周K', '月K']
function switchPeriod(value: Period) {
  comparing.value = false
  session.value = undefined
  period.value = value
}
const lines: Overlay[] = ['MA', 'BOLL', '裸K']
const studies: Study[] = props.indexOnly ? ['MACD', 'KDJ', 'RSI'] : ['VOL', 'MACD', 'KDJ', 'RSI']
const period = ref<Period>(
    props.detached
      ? props.focusDay
        ? '日K'
        : props.bars.length > 1800
          ? '月K'
          : props.bars.length > 500
            ? '周K'
            : '日K'
      : props.highlight
        ? '日K'
        : periods.find((p) => p === sessionStorage.getItem('chart-period')) || '日K',
  ),
  overlay = ref<Overlay>(lines.find((p) => p === sessionStorage.getItem('chart-overlay')) || 'MA'),
  study = ref<Study>(
    studies.find((p) => p === sessionStorage.getItem(props.indexOnly ? 'index-study' : 'chart-study')) ||
      studies[0],
  )
if (!props.detached) {
  watch(period, (p) => sessionStorage.setItem('chart-period', p))
  watch(overlay, (p) => sessionStorage.setItem('chart-overlay', p))
  watch(study, (p) => sessionStorage.setItem(props.indexOnly ? 'index-study' : 'chart-study', p))
}
const bars = computed(() => aggregate(props.bars, period.value))
const primary = computed(() => overlays(bars.value, overlay.value))
const sub = computed(() => indicator(bars.value, study.value))
const cursor = ref<number>(),
  span = ref(props.detached && !props.focusDay ? bars.value.length : 100)
const focus = computed(() =>
  props.detached && props.focusDay && period.value === '日K'
    ? bars.value.findIndex((b) => b[0] === props.focusDay)
    : -1,
)
const shown = computed(() => {
  const b = bounds.value,
    i = focus.value
  return i >= 0 && (!b || (i >= b.from && i <= b.to)) ? i : undefined
})
const marker = computed(() => {
  const b = bounds.value
  if (shown.value == null || !b) return
  return {
    left: 13 + ((shown.value - b.from + 0.5) * b.width) / (b.to - b.from + 1) + 'px',
    height: b.height + 'px',
  }
})
const index = computed(() => {
  const at = cursor.value ?? shown.value ?? bounds.value?.to
  return at != null && bars.value[at] ? at : bars.value.length - 1
})
const selected = computed(() => bars.value[index.value])
const layers = computed(() => !!props.symbol && period.value === '日K')
const panel = ref<'chart' | 'events' | 'draw'>('chart')
const bounds = ref<Bounds>()
const frame = ref<InstanceType<typeof ChartFrame>>()
const interval = ref<InstanceType<typeof BarInterval>>()
function statistics() {
  panel.value = 'chart'
  interval.value?.open()
}
const fraction = computed(() => (layers.value ? 0.53 : 0.57))
function syncBounds() {
  bounds.value = frame.value?.priceBounds(8, 67, 9, fraction.value)
  if (
    bounds.value &&
    cursor.value != null &&
    (cursor.value < bounds.value.from || cursor.value > bounds.value.to)
  )
    cursor.value = undefined
}
function locate(i: number) {
  frame.value?.focusBar(i, bars.value.length)
  cursor.value = i
}
watch([period, session, comparing, () => props.symbol], () => {
  panel.value = 'chart'
  cursor.value = undefined
})
const change = computed(() => {
  const prev = bars.value[index.value - 1]?.[4]
  return prev ? selected.value[4] / prev - 1 : null
})
const inks = computed(() => [colors().gold, colors().blue, colors().violet, colors().brand])
const label = computed(
  () =>
    ({ MACD: 'MACD (12,26,9)', VOL: '成交量 · 股', KDJ: 'KDJ (9,3,3)', RSI: 'RSI (6,12,24)' })[study.value],
)
const titles: Record<Study, string> = {
  VOL: '每根 K 线的成交股数和 5、10 期均量',
  MACD: '12、26 期指数均线之差，信号线 9 期，柱长为两者差的两倍',
  RSI: '6、12、24 期相对强弱指标',
  KDJ: '9 期最高最低价区间的随机指标，K、D 平滑参数均为 3',
}
watch([period, () => props.bars], () => {
  span.value = props.detached && period.value !== '日K' ? bars.value.length : 100
  cursor.value = undefined
})
const reset = ref(0)
function zoom(factor: number) {
  span.value = factor
    ? Math.max(10, Math.min(bars.value.length, Math.round(Math.min(span.value, bars.value.length) * factor)))
    : props.detached
      ? bars.value.length
      : 100
  reset.value++
}
const options = computed(() => {
  void reset.value
  const c = colors()
  const data = bars.value
  const last = data.length - span.value
  const start = Math.max(
    0,
    focus.value >= 0 ? Math.min(last, focus.value - Math.floor(span.value / 2)) : last,
  )
  const dates = data.map((b) => b[0])
  const theme = themeChart()
  const line = (curve: Curve, i: number, row = 0) => ({
    type: 'line',
    name: curve.name,
    yAxisIndex: row,
    xAxisIndex: row,
    data: curve.points,
    smooth: false,
    showSymbol: false,
    silent: true,
    lineStyle: { width: 1.25, color: inks.value[i] },
    itemStyle: { color: inks.value[i] },
    connectNulls: false,
    emphasis: { disabled: true },
  })
  const priceLine = {
    type: 'candlestick',
    name: 'K线',
    data: data.map((b) => [b[1], b[4], b[3], b[2]]),
    itemStyle: {
      color: dark.value ? '#152332' : '#ffffff',
      color0: c.down,
      borderColor: c.up,
      borderColor0: c.down,
      borderWidth: 1.35,
    },
    barMaxWidth: 26,
    emphasis: { disabled: true },
  }
  const hist = sub.value.histogram
  const histogram = hist
    ? [
        {
          type: 'bar',
          xAxisIndex: 1,
          yAxisIndex: 1,
          name: study.value,
          data: hist.map((x, i) => ({
            value: x,
            itemStyle: { color: (study.value === 'VOL' ? data[i][4] >= data[i][1] : x >= 0) ? c.up : c.down },
          })),
          barWidth: study.value === 'MACD' ? '32%' : '70%',
          barMaxWidth: 24,
          emphasis: { disabled: true },
        },
      ]
    : []
  const zoomBase = {
    xAxisIndex: [0, 1],
    startValue: start,
    endValue: Math.min(data.length - 1, start + span.value - 1),
    filterMode: 'filter',
    minValueSpan: Math.min(8, data.length - 1),
  }
  const labelStyle = { backgroundColor: c.ink, color: c.surface, padding: [4, 5], fontSize: 10 }
  return {
    ...theme,
    tooltip: {
      ...theme.tooltip,
      showContent: false,
      axisPointer: {
        type: 'cross',
        crossStyle: { color: c.sub },
        lineStyle: { color: c.sub, type: 'dashed' },
        label: labelStyle,
      },
    },
    axisPointer: { link: [{ xAxisIndex: [0, 1] }], snap: true },
    grid: [
      { top: 9, height: fraction.value * 100 + '%', left: 8, right: 67, outerBoundsMode: 'none' },
      { top: '68%', bottom: 46, left: 8, right: 67, outerBoundsMode: 'none' },
    ],
    xAxis: [0, 1].map((i) => ({
      ...axis(),
      type: 'category',
      gridIndex: i,
      boundaryGap: true,
      data: dates,
      axisLabel: {
        ...axis().axisLabel,
        show: i === 1,
        showMinLabel: false,
        margin: 6,
        formatter: (v: string) => (period.value === '日K' ? v.slice(5) : v.slice(0, 7)),
      },
      axisPointer: { show: true, label: { ...labelStyle, show: i === 1 } },
      splitNumber: 6,
    })),
    yAxis: [0, 1].map((i) => ({
      ...axis(),
      gridIndex: i,
      type: 'value',
      scale: true,
      position: 'right',
      splitNumber: i === 0 ? 4 : 2,
      axisLabel: {
        ...axis().axisLabel,
        margin: 6,
        formatter: (v: number) =>
          i === 0
            ? price(v, market.value)
            : study.value === 'VOL'
              ? amount(v)
              : num(v, Math.abs(v) < 1 ? 3 : 1),
      },
      axisPointer: {
        label: {
          ...labelStyle,
          formatter: ({ value }: { value: number }) =>
            i === 0 ? price(value, market.value) : study.value === 'VOL' ? amount(value) : num(value, 3),
        },
      },
    })),
    dataZoom: [
      { ...zoomBase, type: 'inside', zoomOnMouseWheel: true, moveOnMouseMove: true },
      {
        ...zoomBase,
        type: 'slider',
        height: 16,
        bottom: 2,
        left: 8,
        right: 67,
        showDetail: false,
        showDataShadow: true,
        borderColor: c.soft,
        backgroundColor: c.soft + '55',
        fillerColor: c.brand + '24',
        handleStyle: { color: c.brand, borderColor: c.brand },
        brushSelect: false,
      },
    ],
    series: [
      priceLine,
      ...primary.value.map((v, i) => line(v, i)),
      ...histogram,
      ...sub.value.curves.map((v, i) => line(v, i, 1)),
    ],
  }
})
</script>
<template>
  <div class="k-panel" :class="{ detached }">
    <div class="k-nav">
      <div class="k-pills" role="group" aria-label="K 线周期">
        <template v-if="symbol">
          <button
            v-for="n in sessions"
            :key="n"
            :aria-pressed="session === n"
            :title="n === 1 ? '按需读取最近收盘日的分钟记录 (F5)' : '按需读取最近五个交易日的 5 分钟记录'"
            @click="switchMode(n)"
          >
            {{ n === 1 ? '分时' : '五日' }}
          </button>
        </template>
        <button
          v-for="p in periods"
          :key="p"
          :aria-pressed="!session && !comparing && period === p"
          @click="switchPeriod(p)"
        >
          {{ p }}
        </button>
        <button
          v-if="symbol && listing"
          :aria-pressed="comparing"
          title="与大盘、同行或自选股比较同一段时间的涨跌与回撤"
          @click="switchMode()"
        >
          叠加
        </button>
      </div>
      <span class="session-title" v-if="session">
        收盘回看 · {{ session === 1 ? '1 分钟' : '5 分钟' }}采样
      </span>
      <span v-else-if="comparing" class="session-title">收盘比较 · 个股复权 / 大盘点位</span>
      <template v-else>
        <i class="split-line"></i>
        <div class="k-pills" role="group" aria-label="主图指标">
          <button
            v-for="line in lines"
            :key="line"
            :title="
              line === 'MA'
                ? '5、10、20、60 期简单移动平均线'
                : line === 'BOLL'
                  ? '20 期均线加减 2 倍总体标准差'
                  : '仅显示 K 线'
            "
            :aria-pressed="overlay === line"
            @click="overlay = line"
          >
            {{ line }}
          </button>
        </div>
        <button
          v-if="!indexOnly && !detached"
          class="history link"
          :aria-pressed="full"
          :disabled="loading || limitHistory"
          @click="$emit('history')"
        >
          {{ loading ? '读取中…' : full ? (basis ? '最近 760 根' : '近三年') : '更多历史' }}
        </button>
        <div class="buttons" :class="{ push: indexOnly || detached }">
          <button aria-label="放大近期 K 线" @click="zoom(0.6)"><ZoomIn /></button>
          <button aria-label="缩小近期 K 线" @click="zoom(1.6)"><ZoomOut /></button>
          <button aria-label="重置图表范围" @click="zoom(0)"><RotateCcw /></button>
        </div>
      </template>
    </div>
    <OverlayChart v-if="comparing && symbol && listing" :symbol="symbol" :listing="listing" />
    <SessionChart
      v-else-if="session && symbol"
      :symbol="symbol"
      :name="name"
      :count="session"
      @back="session = undefined"
    />
    <template v-else>
      <div class="k-bar" v-if="selected">
        <b>{{ selected[0] }}</b>
        <span v-for="(label, i) in ['开', '高', '低', '收']" :key="label">
          {{ label }}
          <b :class="tone(change)">{{ price(selected[i + 1] as number, market) }}</b>
        </span>
        <strong :class="tone(change)">{{ pct(change) }}</strong>
        <span v-if="!indexOnly">量 {{ amount(selected[5]) }}</span>
      </div>
      <div class="k-legend">
        <span v-for="(curve, i) in primary" :key="curve.name" :style="{ color: inks[i] }">
          {{ curve.name }} {{ price(curve.points[index], market) }}
        </span>
        <span class="k-source" :title="source">
          {{ source || '日线' }} · {{ indexOnly ? '指数点位' : basis || '复权' }} ·
          {{ num(bars.length, 0) }} 根
        </span>
      </div>
      <div class="k-frame">
        <ChartFrame
          ref="frame"
          class="k-chart"
          :options="options"
          :label="name + ' ' + period + '与' + study"
          @cursor="cursor = $event"
          @viewport="syncBounds"
        />
        <i v-if="marker" class="day-pin" :style="marker" aria-hidden="true"></i>
        <ChartNotes
          v-if="layers && symbol"
          :bounds="bounds"
          :bars="bars"
          :symbol="symbol"
          :notes="notes || []"
          :highlight="highlight"
          :panel="panel"
          @panel="panel = $event"
          @focus="locate"
        />
        <BarInterval
          v-if="period === '日K'"
          ref="interval"
          :bars="bars"
          :bounds="bounds"
          :name="name"
          :symbol="symbol"
          :index-only="indexOnly"
          :basis="basis"
        />
        <div v-if="panel !== 'draw'" class="k-sub">
          <b>{{ label }}</b>
          <span v-if="study === 'MACD'" :class="tone(sub.histogram?.[index])">
            {{ num(sub.histogram?.[index], 3) }}
          </span>
          <span v-for="(curve, i) in sub.curves" :key="curve.name" :style="{ color: inks[i] }">
            {{ curve.name }}
            {{
              study === 'VOL'
                ? amount(curve.points[index])
                : num(curve.points[index], study === 'MACD' ? 3 : 2)
            }}
          </span>
        </div>
      </div>
      <div class="k-bottom">
        <div class="k-pills" role="group" aria-label="副图指标">
          <button
            v-for="s in studies"
            :key="s"
            :title="titles[s]"
            :aria-pressed="study === s"
            @click="study = s"
          >
            {{ s === 'VOL' ? '成交量' : s }}
          </button>
        </div>
        <div v-if="period === '日K'" class="k-pills extras">
          <button aria-label="区间统计" title="按日期或图上框选统计涨跌与回撤" @click="statistics">
            <Ruler />
            区间统计
          </button>
          <template v-if="layers">
            <button
              :aria-pressed="panel === 'events'"
              title="按披露日期查看公告、财报和资讯"
              @click="panel = panel === 'events' ? 'chart' : 'events'"
            >
              <CalendarDays />
              事件 {{ notes?.length || 0 }}
            </button>
            <button
              :aria-pressed="panel === 'draw'"
              title="在复权日线图上标记价位和趋势，保存在本机"
              @click="panel = panel === 'draw' ? 'chart' : 'draw'"
            >
              <PencilRuler />
              画线
            </button>
          </template>
        </div>
        <small :class="{ hide: period === '日K' }">
          {{ period === '日K' ? '滚轮缩放 · 拖动平移' : '首尾可能不满一' + (period === '周K' ? '周' : '月') }}
          · 截至 {{ bars.at(-1)?.[0] }}
        </small>
      </div>
    </template>
  </div>
</template>
<style scoped>
.buttons.push {
  margin-left: auto;
}
.k-panel {
  container-type: inline-size;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  flex: 1;
  font-size: 12px;
}
.k-nav,
.k-bar,
.k-bottom,
.buttons,
.k-pills,
.k-legend,
.k-sub {
  display: flex;
  align-items: center;
}
.k-nav,
.k-bottom {
  background: var(--flat);
  min-height: 37px;
  padding: 4px 12px;
  gap: 10px;
  border-block: 1px solid var(--edge);
}
.k-nav {
  flex-wrap: wrap;
}
.session-title {
  margin-left: auto;
  color: var(--sub);
  font-size: 11px;
}
.k-bottom {
  justify-content: space-between;
}
.k-pills {
  gap: 3px;
}
.k-pills button,
.buttons button {
  min-height: 25px;
  color: var(--sub);
  border-radius: 4px;
  padding: 3px 11px;
  font-weight: 550;
}
.k-pills button:hover,
.buttons button:hover {
  background: var(--hover);
  color: var(--brand);
}
.k-pills button[aria-pressed='true'] {
  background: var(--brand-bg);
  color: var(--brand-strong);
  font-weight: 700;
}
.history {
  margin-left: auto;
  font-size: 12px;
}
.buttons button {
  padding: 3px 5px;
  display: grid;
  place-items: center;
}
.buttons svg {
  width: 15px;
  height: 15px;
}
.k-bar,
.k-legend,
.k-sub {
  gap: 12px;
  line-height: 1.3;
  flex-wrap: wrap;
  font-size: 11.5px;
}
.k-bar,
.k-legend {
  padding: 8px 15px 0;
  color: var(--sub);
}
.k-bar > b {
  color: var(--ink);
}
.k-bar b {
  font-weight: 600;
}
.k-legend {
  padding-top: 5px;
  font-weight: 600;
  min-height: 20px;
}
.k-source {
  margin-left: auto;
  max-width: 40%;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  color: var(--sub);
  font-weight: 400;
}
.k-frame {
  position: relative;
  min-width: 0;
  flex: 1;
  min-height: 315px;
  padding: 0 5px;
}
.detached .k-frame {
  min-height: 185px;
}
.day-pin {
  position: absolute;
  top: 9px;
  border-left: 1px dashed var(--brand);
  pointer-events: none;
}
.day-pin::before {
  content: '';
  display: block;
  margin: 0 0 0 -4px;
  border: 4px solid transparent;
  border-top: 6px solid var(--brand);
}
.k-chart {
  position: absolute;
  inset: 0 5px;
  width: calc(100% - 10px);
  height: 100%;
}
.k-sub {
  position: absolute;
  left: 15px;
  top: 62%;
  color: var(--sub);
  pointer-events: none;
  font-weight: 550;
}
.k-bottom small {
  font-size: 11px;
}
.extras {
  margin-left: auto;
}
.extras button {
  display: flex;
  gap: 4px;
  align-items: center;
  padding-inline: 7px;
  white-space: nowrap;
}
.extras svg {
  width: 14px;
  height: 14px;
}
@container (max-width:790px) {
  .k-bottom small.hide {
    display: none;
  }
}
@container (max-width:530px) {
  .k-bottom {
    flex-wrap: wrap;
  }
  .extras button,
  .k-bottom .k-pills button {
    padding-inline: 5px;
  }
}
@media (max-width: 1260px) {
  .k-nav,
  .k-bottom {
    gap: 5px;
    padding-inline: 8px;
  }
  .k-bar,
  .k-legend,
  .k-sub {
    gap: 8px;
    font-size: 11px;
  }
  .k-pills button {
    padding-inline: 8px;
  }
  .k-source {
    max-width: 30%;
  }
}
@media (max-width: 600px) {
  .session-title {
    display: none;
  }
  .k-nav,
  .k-bottom {
    flex-wrap: wrap;
  }
  .k-pills button {
    padding-inline: 6px;
  }
  .buttons {
    display: none;
  }
  .k-bar,
  .k-legend,
  .k-sub {
    gap: 5px;
    padding-inline: 8px;
  }
  .k-sub {
    left: 0;
    font-size: 10px;
  }
  .k-source {
    display: none;
  }
}
</style>
