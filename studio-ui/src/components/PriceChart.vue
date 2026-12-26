<script setup lang="ts">
import { computed, ref, defineAsyncComponent } from 'vue'
import { colors, themeChart, axis } from '../charts'
import { num, shortDate, price, amount, pct } from '../format'
import type { Detail, Plan } from '../types'

const Frame = defineAsyncComponent(() => import('./ChartFrame.vue'))
const props = defineProps<{ detail: Detail; plan?: Plan }>()
const n = ref(120)
const mode = ref<'candle' | 'relative'>('candle')
const lines = ref(true)
const showMA = ref(true)
const c = computed(colors)
const bars = computed(() => props.detail.chart.slice(-n.value))
const windows = [
  { n: 20, t: '1 月' },
  { n: 60, t: '3 月' },
  { n: 120, t: '6 月' },
  { n: 250, t: '1 年' },
  { n: 750, t: '3 年' },
]
function mean(k: number) {
  const all = props.detail.chart
  return bars.value.map((_, i) => {
    const end = all.length - bars.value.length + i + 1
    return end < k ? null : +(all.slice(end - k, end).reduce((a, b) => a + b[4], 0) / k).toFixed(4)
  })
}
const options = computed(() => {
  const a = bars.value,
    palette = c.value
  const short = a.length < 45
  const days = a.map((v) => v[0])
  const vol = a.map((v) => ({
    value: v[5],
    itemStyle: { color: v[4] >= v[1] ? palette.up : palette.down, opacity: 0.62 },
  }))
  const axes = { ...axis(), type: 'category', boundaryGap: true, data: days, splitLine: { show: false } }
  const yAxis = { ...axis(), type: 'value', scale: true, position: 'right', splitNumber: 4 }
  const setup = {
    ...themeChart(),
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    grid: [
      { left: 5, top: 12, right: 66, height: '60%' },
      { left: 5, top: '69%', right: 66, height: '15%' },
    ],
    dataZoom: [
      {
        type: 'inside',
        xAxisIndex: [0, 1],
        minValueSpan: 9,
        zoomOnMouseWheel: 'ctrl',
        moveOnMouseMove: true,
        preventDefaultMouseMove: false,
      },
    ],
    xAxis: [
      { ...axes, gridIndex: 0, axisLabel: { show: false } },
      {
        ...axes,
        gridIndex: 1,
        axisLabel: {
          ...axis().axisLabel,
          margin: 10,
          formatter: (s: string) => (n.value > 250 ? s.slice(2, 7) : shortDate(s)),
        },
      },
    ],
    yAxis: [
      { ...yAxis, gridIndex: 0 },
      {
        ...yAxis,
        gridIndex: 1,
        splitNumber: 1,
        axisLabel: { ...axis().axisLabel, formatter: (v: number) => amount(v, 0) },
      },
    ],
  }
  const volume = {
    type: 'bar',
    name: '成交量',
    data: vol,
    xAxisIndex: 1,
    yAxisIndex: 1,
    barMaxWidth: short ? 11 : 6,
  }
  if (mode.value === 'relative') {
    const base = a.find((v) => v[6] != null)
    const relative = (v: number | undefined | null, d?: number | null) =>
      d && v ? +((v / d - 1) * 100).toFixed(2) : null
    return {
      ...setup,
      yAxis: [
        { ...yAxis, axisLabel: { ...axis().axisLabel, formatter: (v: number) => num(v, 1) + '%' } },
        setup.yAxis[1],
      ],
      series: [
        {
          type: 'line',
          name: '个股涨跌幅 %',
          data: a.map((v) => relative(v[4], base?.[4])),
          symbol: 'none',
          lineStyle: { width: 2 },
          color: palette.brand,
        },
        {
          type: 'line',
          name: '基准涨跌幅 %',
          data: a.map((v) => relative(v[6], base?.[6])),
          symbol: 'none',
          lineStyle: { width: 1.6, type: 'dashed' },
          color: palette.index,
        },
        volume,
      ],
    }
  }
  const band = props.plan?.levels
  const overlay =
    band && lines.value
      ? {
          markArea: {
            silent: true,
            itemStyle: { color: palette.brand, opacity: 0.065 },
            data: [[{ yAxis: band.low }, { yAxis: band.high }]],
          },
          markLine: {
            symbol: ['none', 'none'],
            silent: true,
            lineStyle: { type: 'dashed', width: 1 },
            label: { show: false },
            data: [
              { yAxis: band.invalid, lineStyle: { color: palette.red } },
              { yAxis: band.review, lineStyle: { color: palette.brand } },
            ],
          },
        }
      : {}
  const averages = showMA.value
    ? [5, 20, 60].map((w, i) => ({
        name: 'MA' + w,
        type: 'line',
        symbol: 'none',
        data: mean(w),
        color: [palette.gold, palette.blue, palette.violet][i],
        lineStyle: { width: 1.3, opacity: 0.88 },
      }))
    : []
  return {
    ...setup,
    series: [
      {
        type: 'candlestick',
        name: '价格',
        data: a.map((v) => [v[1], v[4], v[3], v[2]]),
        barMaxWidth: short ? 14 : 8,
        itemStyle: {
          color: palette.up,
          color0: palette.down,
          borderColor: palette.up,
          borderColor0: palette.down,
        },
        dimensions: ['开盘', '收盘', '最低', '最高'],
        ...overlay,
      },
      ...averages,
      volume,
    ],
  }
})
</script>
<template>
  <section class="price-chart" v-if="detail.chart.length > 1">
    <div class="between wrap">
      <div class="segment compact">
        <button :class="{ on: mode === 'candle' }" @click="mode = 'candle'">日 K</button>
        <button :class="{ on: mode === 'relative' }" @click="mode = 'relative'">相对基准</button>
      </div>
      <div class="period-list rows">
        <button
          v-for="w in windows"
          :key="w.n"
          :class="{ on: n === w.n }"
          @click="n = w.n"
          :disabled="w.n > 20 && detail.chart.length < w.n / 2"
        >
          {{ w.t }}
        </button>
      </div>
    </div>
    <div class="legend rows wrap" v-if="mode === 'candle'">
      <label class="rows">
        <input type="checkbox" v-model="showMA" />
        均线
      </label>
      <span
        v-for="(w, i) in [5, 20, 60]"
        :key="w"
        v-show="showMA"
        :style="{ color: [c.gold, c.blue, c.violet][i] }"
      >
        MA{{ w }} {{ price(mean(w).at(-1), detail.market) }}
      </span>
      <label class="rows push" v-if="plan">
        <input type="checkbox" v-model="lines" />
        计划区间
      </label>
    </div>
    <div class="legend rows wrap" v-else>
      <span :style="{ color: c.brand }">━━ 个股</span>
      <span>┄┄ 市场基准</span>
      <span>同日收盘起算，区间内个股 {{ pct(bars.at(-1)![4] / bars[0][4] - 1) }}</span>
    </div>
    <Frame :options="options" label="价格与成交量走势" class="graph" />
    <small>最近 {{ bars.length }} 根日线 · 前复权 · 成交量按股显示</small>
    <small v-if="plan && mode === 'candle' && lines" class="extra">
      浅色带标示观察区间，红色虚线为失效线，青色虚线为上方复核线。超出当前纵轴的线会隐藏。
    </small>
  </section>
</template>
<style scoped>
.price-chart {
  padding: 18px 0 14px;
  border-bottom: 1px solid var(--edge);
}
.period-list {
  gap: 3px;
}
.period-list button {
  padding: 4px 9px;
  font-size: 12px;
  border-radius: 6px;
  color: var(--sub);
}
.period-list button.on {
  color: var(--brand);
  font-weight: 600;
  background: var(--brand-bg);
}
.period-list button:hover {
  color: var(--brand);
}
.graph {
  height: 299px !important;
}
.legend {
  font-size: 11.5px;
  line-height: 20px;
  gap: 14px;
  margin-top: 12px;
  color: var(--sub);
}
.legend label {
  cursor: pointer;
  gap: 5px;
}
input {
  accent-color: var(--brand);
  margin: 0;
}
small {
  display: block;
  font-size: 11.5px;
  line-height: 1.75;
}
@media (max-width: 640px) {
  .graph {
    height: 247px !important;
  }
  .legend {
    gap: 8px;
  }
  .period-list button {
    padding-inline: 7px;
  }
}
</style>
