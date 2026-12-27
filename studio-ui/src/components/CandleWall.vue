<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowUpRight, ChevronLeft, ChevronRight, Pin, RotateCcw } from '@lucide/vue'
import type { IndexData, Market } from '../types'
import { alignCandles, plotLeft, plotRight, slot, type WallItem } from '../wall'
import { viewQuote } from '../state'
import { amount, num, price, pct, tone } from '../format'
import { axis, colors, themeChart } from '../charts'
import ChartFrame from './ChartFrame.vue'

const props = defineProps<{
  market: Market
  items: WallItem[]
  sessions: IndexData['series']
  benchmark: string
}>()
const hover = ref<number>()
const pin = ref<number>()
const average = ref(true)
const bench = ref(true)
const limit = computed(() => props.sessions.length - 1)
const cursor = computed(() => pin.value ?? hover.value ?? limit.value)
const date = computed(() => props.sessions[cursor.value]?.[0] || '—')
const guide = computed(() => ((cursor.value + 0.5) / props.sessions.length) * 100 + '%')
const first = computed(() => props.sessions[0]?.[0])
function release() {
  pin.value = undefined
  hover.value = undefined
}
watch([() => props.market, first, limit], release)
function step(n: number) {
  pin.value = Math.min(limit.value, Math.max(0, cursor.value + n))
}
function position(e: MouseEvent) {
  const rect = (e.currentTarget as HTMLElement).getBoundingClientRect()
  return slot(e.clientX - rect.left, rect.width, props.sessions.length)
}
function over(e: PointerEvent) {
  if (e.pointerType !== 'touch') hover.value = position(e)
}
function select(e: MouseEvent) {
  const i = position(e)
  if (i == null) return
  if (i === pin.value) release()
  else pin.value = i
}
function slide(e: Event) {
  pin.value = Number((e.target as HTMLInputElement).value)
}
const frames = computed(() =>
  props.items.map((item) => {
    const points = alignCandles(item, props.sessions)
    const colorset = colors()
    const labels = props.sessions.map((x) => x[0])
    const line = (values: (number | null)[], color: string, dashed = false) => ({
      type: 'line',
      data: values,
      showSymbol: false,
      connectNulls: false,
      silent: true,
      z: 4,
      lineStyle: { width: dashed ? 1.4 : 1.25, color, type: dashed ? 'dashed' : 'solid' },
    })
    const x = { ...axis(), type: 'category', data: labels, boundaryGap: true, splitLine: { show: false } }
    const options = {
      ...themeChart(),
      tooltip: { show: false },
      grid: [
        { left: plotLeft, right: plotRight, top: 8, bottom: '30%' },
        { left: plotLeft, right: plotRight, top: '75%', bottom: 21 },
      ],
      xAxis: [
        { ...x, axisLabel: { show: false } },
        {
          ...x,
          gridIndex: 1,
          axisLabel: {
            ...axis().axisLabel,
            margin: 7,
            formatter: (s: string) => s.slice(5),
            hideOverlap: true,
          },
        },
      ],
      yAxis: [
        {
          ...axis(),
          type: 'value',
          position: 'right',
          scale: true,
          splitNumber: 4,
          axisLabel: { ...axis().axisLabel, formatter: (v: number) => num(v, Math.abs(v) < 5 ? 3 : 2) },
        },
        {
          ...axis(),
          type: 'value',
          position: 'right',
          gridIndex: 1,
          splitNumber: 1,
          axisLabel: { show: false },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          type: 'candlestick',
          name: item.symbol,
          silent: true,
          barMaxWidth: 26,
          data: points.map(({ bar: b }) => (b ? [b[1], b[4], b[3], b[2]] : ['-', '-', '-', '-'])),
          itemStyle: {
            color: colorset.up,
            color0: colorset.down,
            borderColor: colorset.up,
            borderColor0: colorset.down,
          },
        },
        {
          type: 'bar',
          xAxisIndex: 1,
          yAxisIndex: 1,
          silent: true,
          barMaxWidth: 26,
          data: points.map(({ bar: b }) =>
            b
              ? {
                  value: b[5],
                  itemStyle: { color: b[4] >= b[1] ? colorset.up : colorset.down, opacity: 0.66 },
                }
              : null,
          ),
        },
        ...(average.value
          ? [
              line(
                points.map((r) => r.ma5),
                colorset.gold,
              ),
              line(
                points.map((r) => r.ma20),
                colorset.violet,
              ),
            ]
          : []),
        ...(bench.value
          ? [
              line(
                points.map((r) => r.line),
                colorset.blue,
                true,
              ),
            ]
          : []),
      ],
    }
    return {
      item,
      points,
      options,
      available: points.some((r) => r.bar),
      missing: points.filter((r) => !r.bar).length,
    }
  }),
)
const cells = computed(() => frames.value.map((f) => ({ ...f, current: f.points[cursor.value] })))
</script>
<template>
  <div
    class="candle-wall"
    v-if="sessions.length"
    :style="{ '--ma-short': colors().gold, '--ma-long': colors().violet, '--baseline': colors().blue }"
  >
    <div class="wall-legend between wrap">
      <div class="rows wrap">
        <button class="chip-toggle" :aria-pressed="average" @click="average = !average">
          <i class="fast" />
          MA5
          <i class="slow" />
          MA20
        </button>
        <button class="chip-toggle" :aria-pressed="bench" @click="bench = !bench">
          <i class="base" />
          {{ benchmark }}
        </button>
      </div>
      <span>日 K · 复权价 · 成交股数</span>
    </div>
    <div class="wall-grid" :class="{ single: items.length === 1 }">
      <article v-for="f in cells" :key="f.item.symbol" :data-symbol="f.item.symbol">
        <header class="between">
          <button
            class="ticker"
            :title="'在行情中心打开 ' + f.item.name"
            @click="viewQuote(market, f.item.symbol)"
          >
            <i :style="{ background: f.item.color }" />
            <b class="ellipsis">{{ f.item.name }}</b>
            <small>{{ f.item.symbol }}</small>
            <ArrowUpRight />
          </button>
          <div class="price" v-if="f.current?.bar" :class="tone(f.current.change)">
            <b>{{ price(f.current.bar[4], market) }}</b>
            <span>{{ pct(f.current.change) }}</span>
          </div>
          <span v-else class="warn">当日缺价</span>
        </header>
        <div class="wall-stats">
          <template v-if="f.current?.bar">
            <span>
              开
              <b>{{ price(f.current.bar[1], market) }}</b>
            </span>
            <span>
              高
              <b>{{ price(f.current.bar[2], market) }}</b>
            </span>
            <span>
              低
              <b>{{ price(f.current.bar[3], market) }}</b>
            </span>
            <span>
              量
              <b>{{ amount(f.current.bar[5]) }}</b>
            </span>
          </template>
          <span v-else>该交易日没有可核对的日线</span>
        </div>
        <div
          class="canvas"
          v-if="f.available"
          @pointermove="over"
          @pointerleave="hover = undefined"
          @click="select"
        >
          <ChartFrame :options="f.options" :label="f.item.name + ' · 同屏日 K 线'" />
          <div class="track" :style="{ left: plotLeft + 'px', right: plotRight + 'px' }" aria-hidden="true">
            <div class="guide" :style="{ left: guide }" :class="{ fixed: pin != null }" />
          </div>
        </div>
        <div class="canvas missing" v-else>区间内暂无可用日线</div>
        <footer>
          <time>{{ date }}</time>
          <span>
            累计
            <b :class="tone(f.current?.rate)">{{ pct(f.current?.rate) }}</b>
          </span>
          <span>
            较指数
            <b :class="tone(f.current?.excess)">{{ pct(f.current?.excess) }}</b>
          </span>
          <span v-if="f.missing" class="warn">缺 {{ f.missing }} 日</span>
        </footer>
      </article>
    </div>
    <div class="wall-slider">
      <span class="rows">
        <Pin v-if="pin != null" />
        {{ date }}
      </span>
      <button class="icon sm" aria-label="上一个交易日" @click="step(-1)" :disabled="cursor <= 0">
        <ChevronLeft />
      </button>
      <input
        type="range"
        min="0"
        :max="limit"
        :value="cursor"
        :aria-valuetext="date"
        aria-label="联动交易日"
        @input="slide"
      />
      <button class="icon sm" aria-label="下一个交易日" @click="step(1)" :disabled="cursor >= limit">
        <ChevronRight />
      </button>
      <button class="link" aria-label="回到最近交易日" @click="release">
        <RotateCcw />
        最新
      </button>
    </div>
    <p>
      移动指针可同步查看，点选锁定日期，也可用滑块逐日回看。虚线按各股起始收盘价折算指数，累计涨跌从
      {{ first }} 起算，较指数为涨跌幅之差。缺价留空，均线按个股有效交易日计算。
    </p>
  </div>
</template>
<style scoped src="./candle-wall.css"></style>
