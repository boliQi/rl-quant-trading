<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import type { Market } from '../types'
import type { Close } from '../trends'
import { pct, price, shortDate } from '../format'

const props = defineProps<{
  values: Close[]
  benchmark: Close[]
  indexName: string
  m: Market
  days: number
  primaryName?: string
}>()
const gradient = 'stock' + useId().replace(/[^a-z0-9]/gi, '')
const cursor = ref<number | null>(null)
const area = ref<SVGSVGElement>()
const compare = ref(!!props.primaryName)
const calendar = computed(() => props.benchmark.slice(-props.days - 1))
const bars = computed(() => {
  const prices = props.values.slice(-props.days - 1)
  if (!calendar.value.length || props.primaryName) return prices
  const first = calendar.value[0][0]
  const aligned = prices.filter(([day]) => day >= first)
  return aligned.length >= 2 ? aligned : prices.slice(-2)
})
const partial = computed(
  () =>
    !props.primaryName &&
    (bars.value.length !== props.days + 1 ||
      (calendar.value.length > 0 && bars.value.some((row, i) => row[0] !== calendar.value[i]?.[0]))),
)
const index = computed(() => {
  const byDate = new Map(props.benchmark)
  const pairs = bars.value.map(([day]) => byDate.get(day))
  // Do not borrow an index observation from a different trading day.
  return pairs.every((v): v is number => v != null && v > 0 && Number.isFinite(v)) ? pairs : []
})
const dual = computed(() => compare.value && index.value.length > 1)
function relative(a: number[]) {
  return a.length > 1 && a[0] > 0 ? a.map((v) => v / a[0] - 1) : []
}
const moves = computed(() => relative(bars.value.map((v) => v[1])))
const base = computed(() => relative(index.value))
const path = computed(() => {
  const prices = dual.value ? moves.value : bars.value.map((r) => r[1])
  const second = dual.value ? base.value : []
  const min = Math.min(...prices, ...second),
    max = Math.max(...prices, ...second)
  const y = (value: number) => (max === min ? 53 : 93 - (80 * (value - min)) / (max - min))
  const points = bars.value.map((r, i) => ({
    x: (i / Math.max(1, prices.length - 1)) * 300,
    y: y(prices[i]),
    base: second.length ? y(second[i]) : null,
    r,
  }))
  const line = (values: number[]) =>
    values.map((v, i) => points[i].x.toFixed(2) + ',' + y(v).toFixed(2)).join(' ')
  return { min, max, points, series: line(prices), benchmark: line(second), zero: y(0) }
})
const point = computed(() => path.value.points[cursor.value ?? -1])
const focus = computed(() => cursor.value ?? bars.value.length - 1)
const axis = (x: number) => (dual.value ? pct(x, 1) : price(x, props.m))
watch(bars, () => (cursor.value = null))
function move(e: PointerEvent) {
  const rect = area.value!.getBoundingClientRect()
  const pos = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
  cursor.value = Math.round((bars.value.length - 1) * pos)
}
function step(delta: number) {
  cursor.value = Math.max(0, Math.min(bars.value.length - 1, focus.value + delta))
}
</script>
<template>
  <div
    class="candidate-chart"
    :style="{
      '--price-ink':
        (moves.at(-1) ?? 0) > 0 ? 'var(--up)' : (moves.at(-1) ?? 0) < 0 ? 'var(--down)' : 'var(--brand)',
    }"
  >
    <div class="legend between wrap">
      <span>
        <i />
        {{ primaryName || '个股' }}
        <small v-if="partial" title="区间有缺口或上市较晚，按图中实际首末收盘价比较">首尾</small>
        <b>{{ pct(moves[focus]) }}</b>
      </span>
      <button
        :aria-pressed="dual"
        v-if="index.length > 1"
        @click="compare = !compare"
        :title="
          dual
            ? '恢复前复权价格轴'
            : primaryName
              ? '叠加另一只股票的同期涨跌幅'
              : '叠加同期指数，与个股对比区间涨跌幅'
        "
      >
        <i />
        {{ indexName }}
        <b>{{ pct(base[focus]) }}</b>
        <em>{{ dual ? '取消对比' : '对比' }}</em>
      </button>
    </div>
    <div class="mini-chart">
      <div class="mini-labels">
        <span>{{ axis(path.max) }}</span>
        <span>{{ axis(path.min) }}</span>
      </div>
      <div class="line-area">
        <svg
          ref="area"
          viewBox="0 0 300 106"
          fill="none"
          preserveAspectRatio="none"
          @pointerdown="move"
          @pointermove="move"
          @pointerleave="$event.pointerType !== 'touch' && (cursor = null)"
          @pointercancel="cursor = null"
          @blur="cursor = null"
          @focus="cursor ??= bars.length - 1"
          @keydown.left.prevent="step(-1)"
          @keydown.right.prevent="step(1)"
          @keydown.home.prevent="cursor = 0"
          @keydown.end.prevent="cursor = bars.length - 1"
          tabindex="0"
          role="slider"
          :aria-valuemax="bars.length - 1"
          aria-valuemin="0"
          :aria-valuenow="focus"
          :aria-valuetext="
            bars[focus]?.[0] + ' 收盘 ' + price(bars[focus]?.[1], m) + ' 区间变化 ' + pct(moves[focus])
          "
          :aria-label="dual ? '区间涨跌幅对比' : '前复权收盘走势图'"
        >
          <defs>
            <linearGradient :id="gradient" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stop-color="currentColor" stop-opacity=".21" />
              <stop offset="100%" stop-color="currentColor" stop-opacity=".01" />
            </linearGradient>
          </defs>
          <line
            v-for="y in [13, 53, 93]"
            :key="y"
            :y1="y"
            :y2="y"
            x1="0"
            x2="300"
            stroke="var(--edge)"
            stroke-dasharray="3,4"
            vector-effect="non-scaling-stroke"
          />
          <line
            v-if="dual"
            :y1="path.zero"
            :y2="path.zero"
            x1="0"
            x2="300"
            stroke="var(--muted)"
            opacity=".48"
            vector-effect="non-scaling-stroke"
          />
          <polygon :points="'0,106 ' + path.series + ' 300,106'" :fill="'url(#' + gradient + ')'" />
          <polyline
            v-if="dual"
            class="comparison-line"
            :points="path.benchmark"
            stroke="var(--index-ink)"
            stroke-width="1.6"
            stroke-dasharray="4 3"
            stroke-linejoin="round"
            vector-effect="non-scaling-stroke"
          />
          <polyline
            :points="path.series"
            stroke="currentColor"
            stroke-width="2"
            stroke-linejoin="round"
            stroke-linecap="round"
            vector-effect="non-scaling-stroke"
          />
          <line
            v-if="point"
            :x1="point.x"
            :x2="point.x"
            y1="0"
            y2="106"
            stroke="var(--sub)"
            stroke-dasharray="3,3"
            vector-effect="non-scaling-stroke"
          />
        </svg>
        <i v-if="point" class="locator" :style="{ left: point.x / 3 + '%', top: point.y / 1.06 + '%' }"></i>
        <i
          v-if="point && point.base != null"
          class="locator index"
          :style="{ left: point.x / 3 + '%', top: point.base / 1.06 + '%' }"
        ></i>
        <div
          v-if="point"
          class="chart-tip"
          :style="{ left: 'clamp(0px, calc(' + point.x / 3 + '% - 50px), calc(100% - 108px))' }"
        >
          {{ shortDate(point.r[0]) }} · {{ price(point.r[1], m) }}
        </div>
        <div class="mini-dates">
          <span v-for="i in [0, 0.5, 1]" :key="i">
            {{ shortDate(bars[Math.round((bars.length - 1) * i)][0]) }}
          </span>
        </div>
      </div>
    </div>
  </div>
</template>
<style scoped>
.candidate-chart {
  display: flex;
  flex-direction: column;
  gap: 8px;
  --index-ink: var(--blue);
}
.legend {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  font-size: 11.5px;
  color: var(--sub);
  gap: 4px;
}
.legend b {
  font-weight: 600;
  color: var(--text);
}
.legend small {
  font-size: 10.5px;
  color: var(--gold);
}
.legend span,
.legend button {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  line-height: 20px;
  white-space: nowrap;
}
.legend button {
  padding: 0;
  border: none;
  color: inherit;
  background: none;
  font: inherit;
  cursor: pointer;
}
.legend i {
  display: inline-block;
  width: 12px;
  border-top: 2px solid var(--price-ink);
}
.legend button i {
  border-top: 2px dashed var(--index-ink);
}
.legend button em {
  font-size: 10.5px;
  font-style: normal;
  line-height: 20px;
  padding: 0 5px;
  border-radius: 4px;
  color: var(--brand);
  background: var(--brand-bg);
}
.legend button:hover em,
.legend button[aria-pressed='true'] em {
  background: var(--brand);
  color: var(--surface);
}
.locator.index {
  background: var(--index-ink);
}
@media (max-width: 1200px) {
  .legend {
    font-size: 11px;
  }
  .legend span,
  .legend button {
    gap: 3px;
  }
}
.mini-chart {
  position: relative;
  display: flex;
  gap: 10px;
  color: var(--price-ink);
  align-items: stretch;
  flex: 1;
  min-height: 109px;
  padding: 3px 0 20px;
}
.mini-labels,
.mini-dates {
  font-size: 10.5px;
  color: var(--muted);
  display: flex;
  justify-content: space-between;
  user-select: none;
}
.mini-labels {
  flex-direction: column;
  line-height: 16px;
  padding-block: 5px;
  text-align: right;
  min-width: 32px;
}
.line-area {
  flex: 1;
  position: relative;
}
svg {
  width: 100%;
  height: 100%;
  position: absolute;
  inset: 0;
  cursor: crosshair;
  touch-action: pan-y pinch-zoom;
  overflow: visible;
}
.mini-dates {
  position: absolute;
  bottom: -20px;
  left: 0;
  right: 0;
}
.locator {
  position: absolute;
  width: 9px;
  height: 9px;
  border: 2px solid var(--surface);
  background: var(--price-ink);
  transform: translate(-50%, -50%);
  border-radius: 100%;
  pointer-events: none;
  box-shadow: 0 0 0 3px var(--brand-edge);
}
.chart-tip {
  position: absolute;
  pointer-events: none;
  padding: 4px 7px;
  border-radius: 5px;
  background: #172e3e;
  color: white;
  font-size: 11px;
  line-height: 17px;
  top: -17px;
  white-space: nowrap;
}
</style>
